import enum

from sqlalchemy import (
    Boolean,
    Column,
    DateTime,
    Enum as SAEnum,
    Float,
    ForeignKey,
    Integer,
    JSON,
    String,
    Table,
    func,
)
from sqlalchemy.orm import Mapped, mapped_column, relationship

from app.models.base import Base, TimestampMixin, UUIDPrimaryKeyMixin


class ExemptionCategory(str, enum.Enum):
    MILITARY = "military"
    DISABLED = "disabled"
    EV_CLEAN_FUEL = "ev_clean_fuel"
    TRADE_IN = "trade_in"
    NONPROFIT = "nonprofit"
    AGRICULTURAL = "agricultural"
    COMMERCIAL = "commercial"
    GOVERNMENT = "government"
    DIPLOMATIC = "diplomatic"
    FAMILY_TRANSFER = "family_transfer"
    INTERSTATE = "interstate"
    TRIBAL = "tribal"
    DEALER_TRADE = "dealer_trade"
    REPOSSESSION = "repossession"
    INSURANCE_SALVAGE = "insurance_salvage"
    OUT_OF_STATE_CREDIT = "out_of_state_credit"
    MOBILITY_ADAPTIVE = "mobility_adaptive"
    INHERITANCE = "inheritance"
    DIVORCE_TRANSFER = "divorce_transfer"


# Many-to-many junction table: exemption_rules <-> sources
exemption_rule_sources = Table(
    "exemption_rule_sources",
    Base.metadata,
    Column("id", String(36), primary_key=True),
    Column("exemption_rule_id", String(36), ForeignKey("exemption_rules.id"), nullable=False),
    Column("source_id", String(36), ForeignKey("sources.id"), nullable=False),
    Column("created_at", DateTime(timezone=True), server_default=func.now()),
)


class StateRate(Base, UUIDPrimaryKeyMixin, TimestampMixin):
    """Base sales tax rate per state."""

    __tablename__ = "state_rates"

    state_code: Mapped[str] = mapped_column(String(2), unique=True, index=True)
    state_name: Mapped[str] = mapped_column(String(50))
    tax_type: Mapped[str] = mapped_column(String(100))
    base_rate: Mapped[float] = mapped_column(Float)
    max_local_rate: Mapped[float] = mapped_column(Float, default=0.0)
    has_vehicle_specific_rate: Mapped[bool] = mapped_column(Boolean, default=False)
    vehicle_rate_override: Mapped[float | None] = mapped_column(Float, nullable=True)
    effective_date: Mapped[str] = mapped_column(String(10))
    notes: Mapped[str | None] = mapped_column(String(500), nullable=True)

    # V2 dataset fields
    general_sales_tax_rate: Mapped[float | None] = mapped_column(Float, nullable=True)
    local_rate_range: Mapped[str | None] = mapped_column(String(100), nullable=True)
    avg_combined_rate: Mapped[float | None] = mapped_column(Float, nullable=True)
    vehicle_minimum: Mapped[float | None] = mapped_column(Float, nullable=True)
    vehicle_cap: Mapped[float | None] = mapped_column(Float, nullable=True)
    trade_in_deduction_allowed: Mapped[bool] = mapped_column(Boolean, default=False)
    trade_in_notes: Mapped[str | None] = mapped_column(String(500), nullable=True)
    source_url: Mapped[str | None] = mapped_column(String(500), nullable=True)
    fallback_source_url: Mapped[str | None] = mapped_column(String(500), nullable=True)


class ExemptionRule(Base, UUIDPrimaryKeyMixin, TimestampMixin):
    """A tax exemption rule for a specific state and category."""

    __tablename__ = "exemption_rules"

    state_code: Mapped[str] = mapped_column(
        String(2), ForeignKey("state_rates.state_code"), index=True
    )
    category: Mapped[ExemptionCategory] = mapped_column(SAEnum(ExemptionCategory))
    name: Mapped[str] = mapped_column(String(200))
    description: Mapped[str] = mapped_column(String(1000))
    statute_reference: Mapped[str | None] = mapped_column(String(200), nullable=True)

    # Condition tree (JSON)
    conditions: Mapped[dict] = mapped_column(JSON, default=dict)

    # Exemption effect
    exemption_type: Mapped[str] = mapped_column(String(20))  # full, partial, capped, fixed
    exemption_value: Mapped[float | None] = mapped_column(Float, nullable=True)
    exemption_max_amount: Mapped[float | None] = mapped_column(Float, nullable=True)

    # Documentation
    required_documents: Mapped[list] = mapped_column(JSON, default=list)

    # Ordering and stacking
    priority: Mapped[int] = mapped_column(Integer, default=0)
    stackable: Mapped[bool] = mapped_column(Boolean, default=False)
    is_active: Mapped[bool] = mapped_column(Boolean, default=True)

    # Confidence
    confidence_base_score: Mapped[float] = mapped_column(Float, default=0.8)
    auto_apply_threshold: Mapped[float] = mapped_column(Float, default=0.85)

    # Metadata (sunset dates, effective dates, etc.)
    metadata_json: Mapped[dict | None] = mapped_column("metadata", JSON, nullable=True)

    state: Mapped["StateRate"] = relationship()
    sources: Mapped[list["Source"]] = relationship(  # noqa: F821
        secondary=exemption_rule_sources, lazy="selectin"
    )
