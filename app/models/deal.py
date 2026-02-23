from sqlalchemy import Boolean, Float, ForeignKey, JSON, String
from sqlalchemy.orm import Mapped, mapped_column, relationship

from app.models.base import Base, TimestampMixin, UUIDPrimaryKeyMixin


class Deal(Base, UUIDPrimaryKeyMixin, TimestampMixin):
    """A vehicle transaction being analyzed for tax exemptions."""

    __tablename__ = "deals"

    buyer_id: Mapped[str] = mapped_column(String(36), ForeignKey("buyers.id"))
    vehicle_id: Mapped[str] = mapped_column(String(36), ForeignKey("vehicles.id"))
    state_code: Mapped[str] = mapped_column(String(2), ForeignKey("state_rates.state_code"))
    purchase_type: Mapped[str] = mapped_column(String(20), default="purchase")
    purchase_price: Mapped[float] = mapped_column(Float)
    trade_in_value: Mapped[float] = mapped_column(Float, default=0.0)
    transfer_type: Mapped[str | None] = mapped_column(String(30), nullable=True)
    out_of_state_tax_paid: Mapped[float | None] = mapped_column(Float, nullable=True)
    status: Mapped[str] = mapped_column(String(20), default="pending")
    compliance_mode: Mapped[str] = mapped_column(String(20), default="standard")

    # Computed tax results
    taxable_amount: Mapped[float | None] = mapped_column(Float, nullable=True)
    base_tax: Mapped[float | None] = mapped_column(Float, nullable=True)
    final_tax: Mapped[float | None] = mapped_column(Float, nullable=True)
    total_savings: Mapped[float | None] = mapped_column(Float, nullable=True)

    # Confidence
    overall_confidence: Mapped[float | None] = mapped_column(Float, nullable=True)
    needs_clarification: Mapped[bool] = mapped_column(Boolean, default=False)
    clarification_question: Mapped[str | None] = mapped_column(String(500), nullable=True)

    # Compliance data (JSON for flexibility)
    traceability_graph: Mapped[dict | None] = mapped_column(JSON, nullable=True)
    litigation_risks: Mapped[list | None] = mapped_column(JSON, nullable=True)
    conflicts: Mapped[list | None] = mapped_column(JSON, nullable=True)
    safe_harbor: Mapped[dict | None] = mapped_column(JSON, nullable=True)
    position_memo: Mapped[dict | None] = mapped_column(JSON, nullable=True)
    ledger_hash: Mapped[str | None] = mapped_column(String(64), nullable=True)

    buyer: Mapped["BuyerProfile"] = relationship()  # noqa: F821
    vehicle: Mapped["Vehicle"] = relationship()  # noqa: F821


class DealExemption(Base, UUIDPrimaryKeyMixin, TimestampMixin):
    """An exemption applied (or evaluated) for a specific deal."""

    __tablename__ = "deal_exemptions"

    deal_id: Mapped[str] = mapped_column(String(36), ForeignKey("deals.id"), index=True)
    rule_id: Mapped[str] = mapped_column(String(36), ForeignKey("exemption_rules.id"))
    applied: Mapped[bool] = mapped_column(Boolean, default=False)
    savings_amount: Mapped[float] = mapped_column(Float, default=0.0)
    confidence: Mapped[float] = mapped_column(Float, default=0.0)
    match_details: Mapped[dict] = mapped_column(JSON, default=dict)
    rejection_reason: Mapped[str | None] = mapped_column(String(500), nullable=True)
