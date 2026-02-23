"""Immutable audit ledger with cryptographic hashing (Feature 6)."""

from sqlalchemy import Boolean, ForeignKey, String
from sqlalchemy.orm import Mapped, mapped_column

from app.models.base import Base, TimestampMixin, UUIDPrimaryKeyMixin


class ImmutableLedger(Base, UUIDPrimaryKeyMixin, TimestampMixin):
    """Append-only ledger entry with SHA-256 cryptographic hash chain."""

    __tablename__ = "immutable_ledger"

    transaction_id: Mapped[str] = mapped_column(
        String(36), ForeignKey("deals.id"), index=True
    )
    audit_id: Mapped[str | None] = mapped_column(String(36), nullable=True)
    transaction_hash: Mapped[str] = mapped_column(String(64))
    chain_hash: Mapped[str | None] = mapped_column(String(64), nullable=True)
    rule_version: Mapped[str | None] = mapped_column(String(50), nullable=True)
    compliance_mode: Mapped[str] = mapped_column(String(20), default="standard")
    buyer_snapshot_hash: Mapped[str | None] = mapped_column(String(64), nullable=True)
    result_hash: Mapped[str | None] = mapped_column(String(64), nullable=True)
    immutable: Mapped[bool] = mapped_column(Boolean, default=True)
