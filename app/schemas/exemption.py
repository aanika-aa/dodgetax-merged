"""Exemption result and clarification schemas."""

from pydantic import BaseModel


class AppliedExemptionResponse(BaseModel):
    rule_id: str
    name: str
    category: str
    amount: float
    confidence: float
    confidence_label: str
    statute_reference: str | None = None
    documentation_required: list[str] = []
    litigation_risk: dict | None = None
    doc_sufficiency: dict | None = None
    sunset_info: dict | None = None


class ClarificationResponse(BaseModel):
    required: bool
    field: str | None = None
    question: str | None = None
    potential_savings: float | None = None
    display: str | None = None
