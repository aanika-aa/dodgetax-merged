"""Buyer input and identity schemas.

Merges Mahmoud's modular BuyerInput with aanika's extended fields
(name, disability_type, compliance_mode, registration_state, etc.).
"""

from pydantic import BaseModel, Field


class BuyerInput(BaseModel):
    """Full buyer input for tax analysis — all fields from both repos."""

    # Identity
    name: str = "Customer"
    state: str
    entity_type: str = "individual"

    # Veteran / disability (aanika's fields take priority)
    veteran: bool | None = None
    veteran_status: bool | None = None  # alias used by aanika's engine
    disability_rating: str | None = None
    va_disability_rating: int | None = None
    disability_type: str | None = None
    orthopedic_documentation: bool | None = None

    # Entity details
    is_nonprofit: bool = False
    is_government: bool = False
    is_tribal_member: bool = False
    business_type: str | None = None
    is_natural_person: bool | None = True
    relationship_to_seller: str | None = None

    # Agriculture / special use
    has_ag_certificate: bool = False
    ag_timber_registration_number: str | None = None

    # Financial / residency
    income_below_threshold: bool | None = None
    is_dealer: bool = False
    is_new_resident: bool | None = None
    is_new_state_resident: bool | None = None  # aanika alias

    # Vehicle context (duplicated from transaction for convenience)
    vehicle_type: str | None = None
    vehicle_use: str | None = None
    requires_adaptive_equipment: bool | None = None

    # Transaction context
    vehicle_price: float = 0.0
    trade_in_value: float = 0.0
    transaction_type: str | None = "retail"
    monetary_consideration: float | None = None
    primary_state_of_use: str | None = None

    # Documents
    verified_docs: list[str] = Field(default_factory=list)
    documents_present: list[str] = Field(default_factory=list)

    # Compliance (aanika's Features 4 & 13)
    compliance_mode: str = "standard"
    registration_state: str | None = None


class BuyerIdentityResponse(BaseModel):
    id: str
    state: str
    entity_type: str
    verified_documents: list[str]
    prior_exemptions: list[str]
