"""Compliance-specific schemas for aanika's 17 enterprise features.

Covers: overrides, simulation sandbox, reciprocity, drift, self-audit,
audit export, and position memo responses.
"""

from typing import Any

from pydantic import BaseModel, Field


# Feature 12: Human Override
class OverrideInput(BaseModel):
    transaction_id: str
    user_id: str
    override_type: str
    original_value: Any
    new_value: Any
    justification: str
    reason_code: str


class OverrideResponse(BaseModel):
    override_id: str
    transaction_id: str
    user_id: str
    override_type: str
    override_hash: str
    timestamp: str
    status: str = "recorded"


# Feature 8: Legislative Simulation Sandbox
class SimulationRequest(BaseModel):
    rule_id: str
    change_type: str = "disable"  # disable | modify | add
    multiplier: float = 1.0
    params: dict = Field(default_factory=dict)


class SimulationResponse(BaseModel):
    rule_id: str
    change_type: str
    transactions_affected: int
    original_total_savings: float
    simulated_total_savings: float
    delta: float
    affected_transactions: list[dict] = []


# Feature 13: Cross-State Reciprocity
class ReciprocityResponse(BaseModel):
    purchase_state: str
    registration_state: str
    reciprocity_exists: bool
    credit_amount: float
    net_tax_owed: float
    explanation: str


# Feature 11: Drift Monitoring
class DriftReport(BaseModel):
    window_days: int
    total_transactions: int
    anomalies: list[dict] = []
    drift_score: float = 0.0
    recommendations: list[str] = []


# Feature 17: Self-Audit
class SelfAuditResponse(BaseModel):
    sample_size: int
    issues_found: int
    compliance_score: float
    findings: list[dict] = []
    recommendations: list[str] = []


# Feature 10: Audit Export
class AuditExportResponse(BaseModel):
    dealer_id: str
    export_timestamp: str
    total_transactions: int
    total_exemptions_claimed: int
    total_tax_savings: float
    transactions: list[dict] = []
    integrity_hash: str | None = None
