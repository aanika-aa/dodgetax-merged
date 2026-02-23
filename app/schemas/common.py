"""Shared enums and base schemas."""

import enum

from pydantic import BaseModel


class PurchaseType(str, enum.Enum):
    PURCHASE = "purchase"
    LEASE = "lease"
    FINANCE = "finance"


class VehicleType(str, enum.Enum):
    EV = "EV"
    GAS = "gas"
    HYBRID = "hybrid"
    DIESEL = "diesel"


class EntityType(str, enum.Enum):
    INDIVIDUAL = "individual"
    BUSINESS = "business"
    NONPROFIT = "nonprofit"
    GOVERNMENT = "government"


class ConfidenceLabel(str, enum.Enum):
    VERIFIED = "verified"
    LIKELY = "likely"
    POTENTIAL = "potential"
    NEEDS_REVIEW = "needs_review"


class ErrorResponse(BaseModel):
    detail: str
    error_code: str | None = None
