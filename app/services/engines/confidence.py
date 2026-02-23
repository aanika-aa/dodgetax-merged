"""Confidence Scoring + Clarification Logic.

Scores each exemption match on a 0-1 scale and routes to:
- Verified (0.95+): auto-apply silently
- Likely (0.75-0.94): apply with documentation prompt
- Potential (0.60-0.74): trigger one clarification question
- Needs Review (<0.60): flag for human review
"""

from dataclasses import dataclass

from app.services.engines.exemption_iq import ExemptionMatch, extract_condition_fields


@dataclass
class ConfidenceResult:
    score: float
    label: str
    breakdown: dict
    needs_clarification: bool = False
    clarification_field: str | None = None
    clarification_question: str | None = None
    potential_savings: float | None = None


# Map missing fields to natural-language clarification questions
CLARIFICATION_QUESTIONS: dict[str, str] = {
    "buyer.veteran": "Are you a veteran or active military member?",
    "buyer.veteran_status": "Are you a veteran or active military member?",
    "buyer.disability_rating": "Do you have a VA disability rating? If so, what percentage?",
    "buyer.va_disability_rating": "Do you have a VA disability rating? If so, what percentage?",
    "buyer.income_below_threshold": "Is your annual household income below the state threshold?",
    "buyer.business_type": "What is your business classification?",
    "buyer.has_ag_certificate": "Do you hold a valid agricultural exemption certificate?",
    "buyer.is_nonprofit": "Are you a registered 501(c)(3) nonprofit organization?",
    "buyer.is_government": "Are you purchasing this vehicle on behalf of a government agency?",
    "buyer.is_tribal_member": "Are you an enrolled member of a federally recognized tribe?",
    "vehicle.fuel_type": "What fuel type does this vehicle use?",
    "vehicle.gvwr_lbs": "What is the vehicle's Gross Vehicle Weight Rating (GVWR)?",
    "vehicle.is_new": "Is this a new or used vehicle?",
    "vehicle.has_adaptive_equipment": "Does this vehicle have adaptive or mobility equipment installed?",
    "vehicle.requires_adaptive_equipment": "Does this vehicle have adaptive or mobility equipment installed?",
    "buyer.is_dealer": "Are you a licensed vehicle dealer purchasing for resale?",
    "buyer.is_new_resident": "Are you a new resident who recently moved to this state?",
    "buyer.is_new_state_resident": "Are you a new resident who recently moved to this state?",
    "deal.transfer_type": "How is this vehicle being acquired (purchase, gift, inheritance, etc.)?",
    "deal.out_of_state_tax_paid": "Have you already paid sales tax in another state for this vehicle?",
    "buyer.orthopedic_documentation": "Do you have orthopedic disability documentation?",
    "buyer.disability_type": "What type of disability do you have?",
    "buyer.relationship_to_seller": "What is your relationship to the seller?",
    "transaction.type": "What type of transaction is this (retail, gift, inheritance)?",
}


def _score_label(score: float) -> str:
    if score >= 0.95:
        return "verified"
    elif score >= 0.75:
        return "likely"
    elif score >= 0.60:
        return "potential"
    else:
        return "needs_review"


class ConfidenceScorer:
    """Deterministic confidence scoring for exemption matches."""

    WEIGHTS = {
        "conditions_matched": 0.40,
        "documents_available": 0.25,
        "data_completeness": 0.20,
        "rule_specificity": 0.10,
        "historical_accuracy": 0.05,
    }

    def score(
        self,
        match: ExemptionMatch,
        documents_present: list[str],
        potential_savings: float = 0.0,
    ) -> ConfidenceResult:
        documents_present = documents_present or []
        scores: dict[str, float] = {}

        # 1. Condition match completeness
        total, matched_count = self._count_conditions(match.match_details)
        scores["conditions_matched"] = matched_count / total if total > 0 else 0.0

        # 2. Document availability
        required = match.rule.required_documents or []
        if required:
            present = sum(1 for d in required if d in documents_present)
            scores["documents_available"] = present / len(required)
        else:
            scores["documents_available"] = 1.0

        # 3. Data completeness
        all_fields = extract_condition_fields(match.rule.conditions)
        missing = match.missing_fields or []
        if all_fields:
            scores["data_completeness"] = 1.0 - (len(missing) / len(all_fields))
        else:
            scores["data_completeness"] = 1.0

        # 4. Rule specificity (more conditions = more specific = more trustworthy)
        scores["rule_specificity"] = min(1.0, total / 5.0)

        # 5. Historical accuracy (stub)
        scores["historical_accuracy"] = 0.8

        # Weighted sum
        final = sum(scores[k] * self.WEIGHTS[k] for k in self.WEIGHTS)
        final = round(final, 3)

        label = _score_label(final)

        # Determine if clarification is needed
        needs_clarification = label in ("potential", "needs_review") and len(missing) > 0
        clarification_field = None
        clarification_question = None

        if needs_clarification and missing:
            clarification_field = missing[0]
            clarification_question = CLARIFICATION_QUESTIONS.get(
                clarification_field,
                f"Please provide information for: {clarification_field}",
            )

        return ConfidenceResult(
            score=final,
            label=label,
            breakdown=scores,
            needs_clarification=needs_clarification,
            clarification_field=clarification_field,
            clarification_question=clarification_question,
            potential_savings=potential_savings if needs_clarification else None,
        )

    def _count_conditions(self, details: dict) -> tuple[int, int]:
        """Count total and matched leaf conditions."""
        if "children" in details:
            total = 0
            matched = 0
            for child in details["children"]:
                t, m = self._count_conditions(child)
                total += t
                matched += m
            return total, matched
        else:
            return 1, (1 if details.get("matched") else 0)
