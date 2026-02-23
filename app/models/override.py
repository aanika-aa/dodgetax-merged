"""Human override logging (Feature 12)."""

from sqlalchemy import Boolean, ForeignKey, String, Text
from sqlalchemy.orm import Mapped, mapped_column

from app.models.base import Base, TimestampMixin, UUIDPrimaryKeyMixin


class HumanOverride(Base, UUIDPrimaryKeyMixin, TimestampMixin):
    """Record of a human override of a system determination."""

    __tablename__ = "human_overrides"

    transaction_id: Mapped[str] = mapped_column(
        String(36), ForeignKey("deals.id"), index=True
    )
    user_id: Mapped[str] = mapped_column(String(100))
    override_type: Mapped[str] = mapped_column(String(50))
    reason_code: Mapped[str] = mapped_column(String(50))
    original_value: Mapped[str | None] = mapped_column(Text, nullable=True)
    new_value: Mapped[str | None] = mapped_column(Text, nullable=True)
    justification: Mapped[str] = mapped_column(Text)
    override_hash: Mapped[str | None] = mapped_column(String(64), nullable=True)
    immutable: Mapped[bool] = mapped_column(Boolean, default=True)
