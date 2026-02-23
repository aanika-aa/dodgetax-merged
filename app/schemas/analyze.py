"""Analyze and clarify request/response schemas.

AnalyzeResponse extends Mahmoud's schema with aanika's 17 compliance fields.
"""

from typing import Any

from pydantic import BaseModel

from app.schemas.buyer import BuyerInput
from app.schemas.deal import TaxBreakdownResponse, TransactionInput
from app.schemas.exemption import AppliedExemptionResponse, ClarificationResponse


class AnalyzeRequest(BaseModel):
    """Analyze request — supports both flat BuyerInput and nested transaction form."""

    transaction: TransactionInput | None = None
    buyer: BuyerInput | None = None
    documents_present: list[str] = []
    mode: str = "full"


class AnalyzeResponse(BaseModel):
    """Full analysis response with all 17 compliance features."""

    transaction_id: str
    audit_id: str
    state: str

    # Tax results
    tax_result: TaxBreakdownResponse
    exemptions: list[AppliedExemptionResponse]
    overall_confidence: float
    clarification: ClarificationResponse
    documents_available: bool = False
    deal_opener: str | None = None

    # Compliance features (aanika)
    compliance_mode: str = "standard"
    traceability_graph: list[dict] = []
    conflicts: list[dict] = []
    litigation_risks: list[dict] = []
    safe_harbor: dict | None = None
    reciprocity: dict | None = None
    position_memo: dict | None = None
    ledger_entry: dict | None = None

    # Metadata
    expired_rules: list[dict] = []
    rules_db_version: str = "2.0"
    generated_at: str | None = None
    documents: dict | None = None


class ClarifyRequest(BaseModel):
    transaction_id: str
    field: str
    value: str | bool | float | Any
    documents_present: list[str] = []
