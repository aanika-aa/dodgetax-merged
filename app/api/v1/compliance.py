"""Compliance endpoints — Features 8, 10, 11, 12, 13, 17.

These endpoints provide standalone access to aanika's compliance features:
- POST /override (Feature 12: Human override logging)
- GET  /audit-export (Feature 10: Regulatory audit export)
- GET  /drift-report (Feature 11: Drift monitoring)
- GET  /simulate (Feature 8: Legislative simulation sandbox)
- GET  /self-audit (Feature 17: Self-audit)
- GET  /reciprocity (Feature 13: Cross-state reciprocity check)
- GET  /traceability/{transaction_id} (Feature 1: Traceability graph)
"""

from fastapi import APIRouter, Depends, HTTPException
from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from app.db.deps import get_db
from app.models.deal import Deal
from app.schemas.compliance import OverrideInput
from app.services.engines.audit_ledger import (
    detect_drift,
    generate_audit_export,
    log_override,
    run_self_audit,
    simulate_rule_change,
)
from app.services.engines.compliance import calculate_reciprocity

router = APIRouter(tags=["compliance"])


@router.post("/override")
async def create_override(body: OverrideInput):
    """Log a human override with justification (Feature 12).

    Override cannot delete audit trail — it only appends an immutable record.
    """
    try:
        override = log_override(
            body.transaction_id, body.user_id, body.override_type,
            body.original_value, body.new_value,
            body.justification, body.reason_code,
        )
    except ValueError as e:
        raise HTTPException(400, str(e))

    return override


@router.get("/audit-export")
async def audit_export(dealer_id: str = "DEFAULT", state: str | None = None):
    """Generate a regulator-ready audit export package (Feature 10)."""
    # In the full DB path, load transactions from DB. Stub returns empty list.
    transactions: list[dict] = []
    return generate_audit_export(transactions, dealer_id)


@router.get("/drift-report")
async def drift_report(window_days: int = 90):
    """Analyze transaction history for tax law drift patterns (Feature 11)."""
    transactions: list[dict] = []
    return detect_drift(transactions, window_days)


@router.get("/simulate")
async def simulate(
    rule_id: str,
    change_type: str = "disable",
    multiplier: float = 1.0,
):
    """Simulate the impact of a rule change across historical transactions (Feature 8)."""
    transactions: list[dict] = []
    return simulate_rule_change(
        transactions, rule_id, change_type, {"multiplier": multiplier}
    )


@router.get("/self-audit")
async def self_audit(sample_size: int = 10):
    """Run periodic internal compliance self-audit (Feature 17)."""
    transactions: list[dict] = []
    return run_self_audit(transactions, {}, sample_size)


@router.get("/reciprocity")
async def reciprocity_check(
    purchase_state: str,
    registration_state: str,
    tax_paid: float,
    vehicle_price: float,
):
    """Calculate cross-state reciprocity credit (Feature 13)."""
    return calculate_reciprocity(purchase_state, registration_state, tax_paid, vehicle_price)


@router.get("/traceability/{transaction_id}")
async def get_traceability(transaction_id: str, db: AsyncSession = Depends(get_db)):
    """Get the full statute-to-logic traceability graph for a transaction (Feature 1)."""
    result = await db.execute(
        select(Deal).where(Deal.id == transaction_id)
    )
    deal = result.scalar_one_or_none()
    if not deal:
        raise HTTPException(404, "Transaction not found")

    return {
        "transaction_id": transaction_id,
        "traceability_graph": deal.traceability_graph or [],
        "conflicts": deal.conflicts or [],
        "position_memo": deal.position_memo or {},
    }
