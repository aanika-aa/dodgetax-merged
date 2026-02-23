"""GET /rules/{state} — List exemption rules for a state."""

from fastapi import APIRouter, Depends
from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from app.db.deps import get_db
from app.models.exemption_rule import ExemptionRule

router = APIRouter(tags=["rules"])


@router.get("/rules/{state}")
async def get_rules(state: str, db: AsyncSession = Depends(get_db)):
    """List all active exemption rules for a given state."""
    result = await db.execute(
        select(ExemptionRule)
        .where(ExemptionRule.state_code == state.upper(), ExemptionRule.is_active.is_(True))
        .order_by(ExemptionRule.priority.desc())
    )
    rules = result.scalars().all()
    return {
        "state": state.upper(),
        "count": len(rules),
        "rules": [
            {
                "exemption_id": r.id,
                "name": r.name,
                "category": r.category.value if hasattr(r.category, "value") else r.category,
                "description": r.description,
                "statute_reference": r.statute_reference,
                "exemption_type": r.exemption_type,
                "stackable": r.stackable,
                "priority": r.priority,
            }
            for r in rules
        ],
    }
