"""Pydantic models for validating Claude API extraction output."""

from dataclasses import dataclass, field

from pydantic import BaseModel, Field


class ExtractedRule(BaseModel):
    """A single exemption rule extracted by Claude from source text."""

    category: str = Field(
        ...,
        description="Exemption category. Must be one of: military, disabled, ev_clean_fuel, "
        "trade_in, nonprofit, agricultural, commercial, government, diplomatic, "
        "family_transfer, interstate, tribal, dealer_trade, repossession, "
        "insurance_salvage, out_of_state_credit, mobility_adaptive, inheritance, "
        "divorce_transfer",
    )
    name: str = Field(..., description="Short descriptive name for the exemption")
    description: str = Field(..., description="What this exemption does and who qualifies")
    statute_reference: str | None = Field(
        None, description="Legal statute or code reference (e.g. 'TX Tax Code 152.101')"
    )
    conditions: dict = Field(
        ...,
        description="Condition tree. Leaf: {field, op, value}. "
        "Group: {operator: 'AND'|'OR', conditions: [...]}",
    )
    exemption_type: str = Field(
        ..., description="One of: full, partial, capped, fixed"
    )
    exemption_value: float | None = Field(
        None, description="Percentage (for partial) or dollar amount (for fixed)"
    )
    exemption_max_amount: float | None = Field(
        None, description="Maximum dollar amount of exemption (for capped/partial)"
    )
    required_documents: list[str] = Field(
        default_factory=list, description="Documents needed to claim the exemption"
    )
    priority: int = Field(5, description="Priority (1=low, 10=high)")
    stackable: bool = Field(False, description="Whether this can stack with other exemptions")
    confidence_base_score: float = Field(0.75, description="Base confidence score")
    auto_apply_threshold: float = Field(0.85, description="Auto-apply confidence threshold")
    source_urls: list[str] = Field(
        default_factory=list, description="Source URLs that substantiate this rule"
    )


class ExtractionResult(BaseModel):
    """Result from Claude's extraction of exemption rules for a state."""

    state_code: str
    rules: list[ExtractedRule]
    notes: str = ""


@dataclass
class FetchedContent:
    """Content fetched from a single URL."""

    url: str
    text: str = ""
    content_hash: str = ""
    success: bool = False
    error: str | None = None


@dataclass
class UpdateSummary:
    """Summary of database updates for a single state."""

    state_code: str
    added: int = 0
    updated: int = 0
    unchanged: int = 0
    errors: int = 0
    details: list[str] = field(default_factory=list)


@dataclass
class PipelineReport:
    """Overall report from a full pipeline run."""

    states_processed: int = 0
    states_skipped: int = 0
    states_failed: int = 0
    total_added: int = 0
    total_updated: int = 0
    total_unchanged: int = 0
    state_summaries: list[UpdateSummary] = field(default_factory=list)

    def __str__(self) -> str:
        lines = [
            f"Pipeline Report: {self.states_processed} processed, "
            f"{self.states_skipped} skipped, {self.states_failed} failed",
            f"  Rules: +{self.total_added} added, ~{self.total_updated} updated, "
            f"={self.total_unchanged} unchanged",
        ]
        for s in self.state_summaries:
            if s.added or s.updated or s.errors:
                lines.append(
                    f"  {s.state_code}: +{s.added} added, ~{s.updated} updated, "
                    f"={s.unchanged} unchanged, !{s.errors} errors"
                )
        return "\n".join(lines)
