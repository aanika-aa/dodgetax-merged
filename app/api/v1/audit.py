"""GET /audit/{transaction_id} — Retrieve audit trail."""

from fastapi import APIRouter, Depends, HTTPException
from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from app.db.deps import get_db
from app.models.audit import AuditTrail

router = APIRouter(tags=["audit"])


@router.get("/audit/{transaction_id}")
async def get_audit_trail(transaction_id: str, db: AsyncSession = Depends(get_db)):
    """Retrieve the full audit trail with traceability and risk data."""
    result = await db.execute(
        select(AuditTrail)
        .where(AuditTrail.deal_id == transaction_id)
        .order_by(AuditTrail.created_at)
    )
    trails = result.scalars().all()
    if not trails:
        raise HTTPException(status_code=404, detail="Audit trail not found")
    return [
        {
            "id": t.id,
            "event_type": t.event_type,
            "rules_version": t.rules_version,
            "compliance_mode": t.compliance_mode,
            "input_snapshot": t.input_snapshot,
            "result_snapshot": t.result_snapshot,
            "ledger_hash": t.ledger_hash,
            "traceability_graph": t.traceability_graph,
            "litigation_risks": t.litigation_risks,
            "created_at": str(t.created_at),
        }
        for t in trails
    ]
