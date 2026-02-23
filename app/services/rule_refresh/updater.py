"""Database upsert logic for extracted exemption rules."""

import logging
import uuid

from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from app.models.exemption_rule import ExemptionRule, exemption_rule_sources
from app.models.source import Source

from .schemas import ExtractionResult, FetchedContent, UpdateSummary

logger = logging.getLogger(__name__)


async def upsert_rules(
    db: AsyncSession,
    extraction: ExtractionResult,
    fetched_contents: list[FetchedContent],
) -> UpdateSummary:
    """Upsert extracted rules into the database.

    Match by (state_code, category, name):
    - Existing + changed: update fields
    - New: insert with new UUID
    - Existing + not in extraction: leave untouched (never delete)
    """
    summary = UpdateSummary(state_code=extraction.state_code)

    if not extraction.rules:
        return summary

    result = await db.execute(
        select(ExemptionRule).where(
            ExemptionRule.state_code == extraction.state_code
        )
    )
    existing_rules = list(result.scalars().all())
    existing_by_key = {
        (r.state_code, r.category.value if hasattr(r.category, "value") else r.category, r.name): r
        for r in existing_rules
    }

    all_sources = (await db.execute(select(Source))).scalars().all()
    source_by_url = {s.url: s for s in all_sources}

    for extracted in extraction.rules:
        try:
            key = (extraction.state_code, extracted.category, extracted.name)
            existing = existing_by_key.get(key)

            if existing:
                changed = _update_if_changed(existing, extracted)
                if changed:
                    summary.updated += 1
                    summary.details.append(f"Updated: {extracted.name}")
                else:
                    summary.unchanged += 1
            else:
                new_rule = ExemptionRule(
                    id=str(uuid.uuid4()),
                    state_code=extraction.state_code,
                    category=extracted.category,
                    name=extracted.name,
                    description=extracted.description,
                    statute_reference=extracted.statute_reference,
                    conditions=extracted.conditions,
                    exemption_type=extracted.exemption_type,
                    exemption_value=extracted.exemption_value,
                    exemption_max_amount=extracted.exemption_max_amount,
                    required_documents=extracted.required_documents,
                    priority=extracted.priority,
                    stackable=extracted.stackable,
                    confidence_base_score=extracted.confidence_base_score,
                    auto_apply_threshold=extracted.auto_apply_threshold,
                )
                db.add(new_rule)
                await db.flush()

                await _link_sources(
                    db, new_rule.id, extracted.source_urls, source_by_url
                )

                summary.added += 1
                summary.details.append(f"Added: {extracted.name}")

        except Exception as e:
            logger.warning(
                f"[{extraction.state_code}] Error upserting rule "
                f"'{extracted.name}': {e}"
            )
            summary.errors += 1

    return summary


def _update_if_changed(existing: ExemptionRule, extracted) -> bool:
    """Update an existing rule if the extracted data differs. Returns True if changed."""
    changed = False

    field_map = {
        "description": extracted.description,
        "statute_reference": extracted.statute_reference,
        "conditions": extracted.conditions,
        "exemption_type": extracted.exemption_type,
        "exemption_value": extracted.exemption_value,
        "exemption_max_amount": extracted.exemption_max_amount,
        "required_documents": extracted.required_documents,
        "priority": extracted.priority,
        "stackable": extracted.stackable,
    }

    for attr, new_val in field_map.items():
        current_val = getattr(existing, attr)

        if isinstance(current_val, list) and isinstance(new_val, list):
            if sorted(str(x) for x in current_val) != sorted(str(x) for x in new_val):
                setattr(existing, attr, new_val)
                changed = True
        elif isinstance(current_val, dict) and isinstance(new_val, dict):
            if current_val != new_val:
                setattr(existing, attr, new_val)
                changed = True
        elif current_val != new_val:
            setattr(existing, attr, new_val)
            changed = True

    return changed


async def _link_sources(
    db: AsyncSession,
    rule_id: str,
    source_urls: list[str],
    source_by_url: dict[str, Source],
) -> None:
    """Link a rule to source records via the junction table."""
    for url in source_urls:
        source = source_by_url.get(url)
        if not source:
            source = Source(
                id=str(uuid.uuid4()),
                url=url,
                name=_url_to_name(url),
            )
            db.add(source)
            await db.flush()
            source_by_url[url] = source

        result = await db.execute(
            select(exemption_rule_sources).where(
                exemption_rule_sources.c.exemption_rule_id == rule_id,
                exemption_rule_sources.c.source_id == source.id,
            )
        )
        if not result.first():
            await db.execute(
                exemption_rule_sources.insert().values(
                    id=str(uuid.uuid4()),
                    exemption_rule_id=rule_id,
                    source_id=source.id,
                )
            )


def _url_to_name(url: str) -> str:
    """Generate a short name from a URL for the Source.name field."""
    from urllib.parse import urlparse

    parsed = urlparse(url)
    domain = parsed.netloc.replace("www.", "")
    path = parsed.path.rstrip("/").split("/")[-1] if parsed.path else ""
    if path:
        return f"{domain}: {path}"
    return domain
