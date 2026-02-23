from sqlalchemy import ForeignKey, JSON, String
from sqlalchemy.orm import Mapped, mapped_column

from app.models.base import Base, TimestampMixin, UUIDPrimaryKeyMixin


class AuditTrail(Base, UUIDPrimaryKeyMixin, TimestampMixin):
    """Immutable audit record for every tax calculation."""

    __tablename__ = "audit_trails"

    deal_id: Mapped[str] = mapped_column(String(36), ForeignKey("deals.id"), index=True)
    event_type: Mapped[str] = mapped_column(String(50))  # analyze, clarify, finalize
    rules_version: Mapped[str] = mapped_column(String(50))
    input_snapshot: Mapped[dict] = mapped_column(JSON)
    result_snapshot: Mapped[dict] = mapped_column(JSON)
    exemptions_evaluated: Mapped[list] = mapped_column(JSON, default=list)
    compliance_mode: Mapped[str] = mapped_column(String(20), default="standard")
    ledger_hash: Mapped[str | None] = mapped_column(String(64), nullable=True)
    traceability_graph: Mapped[dict | None] = mapped_column(JSON, nullable=True)
    litigation_risks: Mapped[list | None] = mapped_column(JSON, nullable=True)
