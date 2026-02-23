"""Seed the database with state rates, exemption rules, and sources from JSON files."""

import asyncio
import json
import sys
import uuid
from pathlib import Path

from sqlalchemy import delete, select
from sqlalchemy.ext.asyncio import AsyncSession

from app.db.session import AsyncSessionLocal, engine
from app.models.base import Base
from app.models.exemption_rule import ExemptionRule, StateRate, exemption_rule_sources
from app.models.source import Source

DATA_DIR = Path(__file__).parent.parent.parent / "data" / "seed"


async def seed_state_rates(db: AsyncSession, *, force: bool = False) -> None:
    existing = (await db.execute(select(StateRate))).scalars().all()
    existing_by_code = {r.state_code: r for r in existing}

    rates_path = DATA_DIR / "state_rates.json"
    if not rates_path.exists():
        print(f"No state_rates.json found at {rates_path}. Skipping.")
        return

    with open(rates_path) as f:
        rates = json.load(f)

    if existing and not force:
        print(f"State rates already seeded ({len(existing)} found). Use --force to update.")
        return

    inserted = 0
    updated = 0
    for rate_data in rates:
        code = rate_data["state_code"]
        if code in existing_by_code:
            obj = existing_by_code[code]
            for key, val in rate_data.items():
                if key != "state_code":
                    setattr(obj, key, val)
            updated += 1
        else:
            db.add(StateRate(id=str(uuid.uuid4()), **rate_data))
            inserted += 1

    await db.flush()
    print(f"State rates: {inserted} inserted, {updated} updated (total: {len(rates)})")


async def seed_sources(db: AsyncSession, *, force: bool = False) -> None:
    existing = (await db.execute(select(Source))).scalars().all()

    sources_path = DATA_DIR / "sources.json"
    if not sources_path.exists():
        print("No sources.json found. Skipping sources.")
        return

    with open(sources_path) as f:
        sources_data = json.load(f)

    if existing and not force:
        print(f"Sources already seeded ({len(existing)} found). Use --force to update.")
        return

    existing_by_url = {s.url: s for s in existing}
    inserted = 0
    updated = 0
    for source_data in sources_data:
        url = source_data["url"]
        if url in existing_by_url:
            obj = existing_by_url[url]
            obj.name = source_data["name"]
            obj.description = source_data.get("description")
            updated += 1
        else:
            db.add(Source(id=str(uuid.uuid4()), **source_data))
            inserted += 1

    await db.flush()
    print(f"Sources: {inserted} inserted, {updated} updated (total: {len(sources_data)})")


async def seed_exemption_rules(db: AsyncSession, *, force: bool = False) -> None:
    existing = (await db.execute(select(ExemptionRule))).scalars().all()

    rules_path = DATA_DIR / "exemption_rules.json"
    if not rules_path.exists():
        print(f"No exemption_rules.json found at {rules_path}. Skipping.")
        return

    with open(rules_path) as f:
        rules = json.load(f)

    if existing and not force:
        print(f"Exemption rules already seeded ({len(existing)} found). Use --force to update.")
        return

    if existing:
        await db.execute(delete(exemption_rule_sources))
        await db.execute(delete(ExemptionRule))
        await db.flush()
        print(f"  Cleared {len(existing)} existing exemption rules.")

    all_sources = (await db.execute(select(Source))).scalars().all()
    source_by_name = {s.name: s for s in all_sources}
    source_by_url = {s.url: s for s in all_sources}

    for rule_data in rules:
        source_names = rule_data.pop("source_names", [])
        rule = ExemptionRule(id=str(uuid.uuid4()), **rule_data)
        db.add(rule)
        await db.flush()

        for name in source_names:
            source = source_by_name.get(name) or source_by_url.get(name)
            if source:
                await db.execute(
                    exemption_rule_sources.insert().values(
                        id=str(uuid.uuid4()),
                        exemption_rule_id=rule.id,
                        source_id=source.id,
                    )
                )

    await db.flush()
    print(f"Seeded {len(rules)} exemption rules.")


async def seed_all(*, force: bool = False) -> None:
    async with engine.begin() as conn:
        await conn.run_sync(Base.metadata.create_all)

    async with AsyncSessionLocal() as db:
        await seed_state_rates(db, force=force)
        await seed_sources(db, force=force)
        await seed_exemption_rules(db, force=force)
        await db.commit()
        print("Seed complete.")


if __name__ == "__main__":
    force = "--force" in sys.argv
    asyncio.run(seed_all(force=force))
