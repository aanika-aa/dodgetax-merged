"""State-by-state orchestration of the rule refresh pipeline."""

import logging

from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from app.db.session import AsyncSessionLocal
from app.models.exemption_rule import ExemptionRule, StateRate

from . import extractor
from .fetcher import fetch_state_sources
from .schemas import PipelineReport
from .updater import upsert_rules

logger = logging.getLogger(__name__)


async def run_pipeline(
    state_codes: list[str] | None = None,
) -> PipelineReport:
    """Run the fetch -> extract -> update pipeline for each state.

    Args:
        state_codes: Specific states to process (e.g. ["TX", "CA"]).
                     If None, processes all states that have source URLs.
    """
    report = PipelineReport()

    async with AsyncSessionLocal() as db:
        states = await _load_states(db, state_codes)

        if not states:
            logger.warning("No states found to process")
            return report

        logger.info(f"Processing {len(states)} states")

        for state_rate in states:
            state_code = state_rate.state_code
            try:
                logger.info(f"[{state_code}] Starting pipeline")

                contents = await fetch_state_sources(state_code, db)
                if not any(c.success for c in contents):
                    logger.info(f"[{state_code}] No successful fetches, skipping")
                    report.states_skipped += 1
                    continue

                existing_compact = await _load_existing_rules_compact(db, state_code)

                extraction = await extractor.extract_rules(
                    state_code=state_code,
                    state_name=state_rate.state_name,
                    base_rate=state_rate.base_rate,
                    tax_type=state_rate.tax_type,
                    existing_rules_compact=existing_compact,
                    fetched_contents=contents,
                )

                if not extraction.rules:
                    logger.info(
                        f"[{state_code}] No rules extracted. Notes: {extraction.notes}"
                    )
                    report.states_skipped += 1
                    continue

                summary = await upsert_rules(db, extraction, contents)
                await db.commit()

                report.states_processed += 1
                report.total_added += summary.added
                report.total_updated += summary.updated
                report.total_unchanged += summary.unchanged
                report.state_summaries.append(summary)

                logger.info(
                    f"[{state_code}] Done: +{summary.added} added, "
                    f"~{summary.updated} updated, ={summary.unchanged} unchanged"
                )

            except Exception:
                logger.exception(f"[{state_code}] Pipeline failed")
                await db.rollback()
                report.states_failed += 1

    logger.info(str(report))
    return report


async def _load_states(
    db: AsyncSession,
    state_codes: list[str] | None,
) -> list[StateRate]:
    query = select(StateRate)
    if state_codes:
        query = query.where(StateRate.state_code.in_(state_codes))
    query = query.order_by(StateRate.state_code)

    result = await db.execute(query)
    return list(result.scalars().all())


async def _load_existing_rules_compact(
    db: AsyncSession,
    state_code: str,
) -> list[dict]:
    """Load existing rules for a state in compact form for the Claude prompt."""
    result = await db.execute(
        select(ExemptionRule)
        .where(ExemptionRule.state_code == state_code, ExemptionRule.is_active.is_(True))
        .order_by(ExemptionRule.priority.desc())
    )
    rules = result.scalars().all()

    return [
        {
            "name": r.name,
            "category": r.category.value if hasattr(r.category, "value") else r.category,
            "conditions": r.conditions,
            "exemption_type": r.exemption_type,
            "exemption_value": r.exemption_value,
            "exemption_max_amount": r.exemption_max_amount,
            "statute_reference": r.statute_reference,
        }
        for r in rules
    ]
