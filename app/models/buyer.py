from sqlalchemy import Boolean, Float, JSON, String
from sqlalchemy.orm import Mapped, mapped_column

from app.models.base import Base, TimestampMixin, UUIDPrimaryKeyMixin


class BuyerProfile(Base, UUIDPrimaryKeyMixin, TimestampMixin):
    """A buyer's profile with tax-relevant attributes."""

    __tablename__ = "buyers"

    state: Mapped[str] = mapped_column(String(2), index=True)
    entity_type: Mapped[str] = mapped_column(String(20), default="individual")
    name: Mapped[str | None] = mapped_column(String(200), nullable=True)

    # Identity attributes
    veteran: Mapped[bool | None] = mapped_column(Boolean, nullable=True)
    disability_rating: Mapped[str | None] = mapped_column(String(10), nullable=True)
    disability_type: Mapped[str | None] = mapped_column(String(50), nullable=True)
    is_nonprofit: Mapped[bool] = mapped_column(Boolean, default=False)
    is_government: Mapped[bool] = mapped_column(Boolean, default=False)
    is_tribal_member: Mapped[bool] = mapped_column(Boolean, default=False)
    business_type: Mapped[str | None] = mapped_column(String(50), nullable=True)
    has_ag_certificate: Mapped[bool] = mapped_column(Boolean, default=False)
    income_below_threshold: Mapped[bool | None] = mapped_column(Boolean, nullable=True)
    is_dealer: Mapped[bool] = mapped_column(Boolean, default=False)
    is_new_resident: Mapped[bool | None] = mapped_column(Boolean, nullable=True)

    # Document verification
    verified_documents: Mapped[list] = mapped_column(JSON, default=list)

    # Prior exemptions
    prior_exemptions: Mapped[list] = mapped_column(JSON, default=list)
    lifetime_limits_used: Mapped[dict] = mapped_column(JSON, default=dict)
