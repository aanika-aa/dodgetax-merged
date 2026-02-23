"""Compliance Engine — aanika's 17 enterprise features.

Features 1-5, 7, 9, 13, 16: Traceability, Hierarchy, Conflict Resolution,
Compliance Modes, Litigation Risk, Sunset Enforcement, Doc Sufficiency,
Cross-State Reciprocity, Safe Harbor.
"""

import json
import logging
from datetime import datetime, timezone
from typing import Any

logger = logging.getLogger(__name__)

# ── Feature 2: Regulatory Hierarchy ──────────────────────────────────────────

SOURCE_TYPE_PRIORITY = {
    "statute": 1,
    "regulation": 2,
    "revenue_ruling": 3,
    "court_case": 4,
    "administrative_guidance": 5,
}


def classify_source_type(citation: str) -> str:
    """Classify a statutory citation into a regulatory hierarchy tier."""
    c = citation.lower()
    if any(k in c for k in ("u.s.c.", "tax code", "rev. & tax", "§", "pub. l.")):
        return "statute"
    if any(k in c for k in ("tac", "c.f.r.", "reg.")):
        return "regulation"
    if any(k in c for k in ("rev. rul.", "revenue ruling", "rul.")):
        return "revenue_ruling"
    if any(k in c for k in ("v.", "ct.", "court", "no.")):
        return "court_case"
    return "administrative_guidance"


def get_source_priority(source_type: str) -> int:
    return SOURCE_TYPE_PRIORITY.get(source_type, 5)


# ── Feature 1: Statute-to-Logic Traceability Graph ──────────────────────────

def build_traceability_node(
    rule: dict, evaluation_result: str, applied_amount: float = 0.0
) -> dict:
    """Build a full traceability chain for one rule."""
    citations_raw = rule.get("statutory_citations", "[]")
    if isinstance(citations_raw, str):
        citations = json.loads(citations_raw) if citations_raw else []
    else:
        citations = citations_raw

    docs_raw = rule.get("documentation_required", "[]")
    if isinstance(docs_raw, str):
        docs = json.loads(docs_raw) if docs_raw else []
    else:
        docs = docs_raw

    calc_raw = rule.get("calculation", "{}")
    if isinstance(calc_raw, str):
        calc = json.loads(calc_raw) if calc_raw else {}
    else:
        calc = calc_raw

    conditions_raw = rule.get("eligibility_conditions", "{}")
    if isinstance(conditions_raw, str):
        conditions = json.loads(conditions_raw) if conditions_raw else {}
    else:
        conditions = conditions_raw

    classified_citations = []
    for cit in citations:
        source_type = classify_source_type(cit)
        classified_citations.append({
            "citation": cit,
            "source_type": source_type,
            "priority": get_source_priority(source_type),
        })

    metadata = {}
    if isinstance(rule.get("metadata"), str):
        try:
            metadata = json.loads(rule["metadata"])
        except (json.JSONDecodeError, TypeError):
            pass
    elif isinstance(rule.get("metadata"), dict):
        metadata = rule["metadata"]

    return {
        "rule_id": rule["id"],
        "rule_name": rule["name"],
        "statutory_citations": classified_citations,
        "effective_date": metadata.get("effective_date"),
        "sunset_date": metadata.get("sunset_date"),
        "condition_logic": conditions,
        "calculation_type": rule.get("calculation_type", ""),
        "calculation_detail": calc,
        "evaluation_result": evaluation_result,
        "applied_amount": applied_amount,
        "documentation_required": docs,
        "cross_references": [
            c["citation"] for c in classified_citations if c["source_type"] != "statute"
        ],
    }


def build_traceability_graph(
    rules_evaluated: list[dict],
    evaluation_map: dict[str, str],
    savings_map: dict[str, float],
) -> list[dict]:
    """Build the full traceability graph for all evaluated rules."""
    graph = []
    for rule in rules_evaluated:
        rid = rule["id"]
        result = evaluation_map.get(rid, "ineligible")
        amount = savings_map.get(rid, 0.0)
        graph.append(build_traceability_node(rule, result, amount))
    return graph


# ── Feature 3: Legal Conflict Resolution ─────────────────────────────────────

KNOWN_CONFLICTS: dict[str, list[dict]] = {
    "TX": [
        {
            "rules": ["TX-009", "TX-007"],
            "conflict_type": "interpretation_overlap",
            "description": (
                "Veteran orthopedic exemption vs. disability equipment exemption "
                "— overlapping eligibility when veteran has orthopedic disability"
            ),
            "interpretation_basis": "conservative",
            "internal_position": (
                "Apply TX-009 (veteran orthopedic) as primary; TX-007 is stackable "
                "per §152.086 cross-reference"
            ),
        },
    ],
    "CA": [
        {
            "rules": ["CA-EV-001", "CA-EV-002"],
            "conflict_type": "mutual_exclusion",
            "description": (
                "Federal new EV credit vs. used EV credit — same vehicle cannot "
                "qualify for both"
            ),
            "interpretation_basis": "statutory",
            "internal_position": (
                "Mutually exclusive per 26 U.S.C. §30D and §25E definitions"
            ),
        },
    ],
}


def detect_conflicts(state: str, eligible_rule_ids: list[str]) -> list[dict]:
    """Detect known legal conflicts among applied exemptions."""
    conflicts = []
    state_conflicts = KNOWN_CONFLICTS.get(state.upper(), [])
    for conflict in state_conflicts:
        overlap = set(conflict["rules"]) & set(eligible_rule_ids)
        if len(overlap) >= 2:
            conflicts.append({
                "conflict_flag": True,
                "conflicting_rules": list(overlap),
                "conflict_type": conflict["conflict_type"],
                "description": conflict["description"],
                "interpretation_basis": conflict["interpretation_basis"],
                "internal_position_memo": conflict["internal_position"],
                "resolution": "Applied under " + conflict["interpretation_basis"] + " approach",
            })
    return conflicts


# ── Feature 4: Conservative vs Standard Mode ─────────────────────────────────

COMPLIANCE_MODES: dict[str, dict] = {
    "conservative": {
        "description": "Only exemptions with verified documentation, higher confidence threshold",
        "min_confidence": 0.85,
        "allow_ambiguous_stacking": False,
        "require_all_docs": True,
    },
    "standard": {
        "description": "Allows mid-tier eligibility, standard confidence thresholds",
        "min_confidence": 0.60,
        "allow_ambiguous_stacking": True,
        "require_all_docs": False,
    },
}


def filter_by_compliance_mode(
    exemptions: list[dict],
    mode: str = "standard",
    verified_docs: list[str] | None = None,
) -> tuple[list[dict], list[dict]]:
    """Filter exemptions based on compliance mode. Returns (approved, filtered_out)."""
    config = COMPLIANCE_MODES.get(mode, COMPLIANCE_MODES["standard"])
    approved = []
    filtered_out = []

    for ex in exemptions:
        score = ex.get("confidence_score", 0.0)
        reasons = []

        if score < config["min_confidence"]:
            reasons.append(
                f"confidence {score:.0%} below {config['min_confidence']:.0%} threshold"
            )

        if config["require_all_docs"] and not verified_docs:
            docs = ex.get("documentation_required", [])
            mandatory = [d for d in docs if isinstance(d, dict) and d.get("mandatory")]
            if mandatory:
                reasons.append("mandatory documentation not verified")

        if reasons:
            filtered_out.append({
                **ex,
                "filtered_reason": "; ".join(reasons),
                "compliance_mode": mode,
            })
        else:
            approved.append(ex)

    return approved, filtered_out


# ── Feature 5: Litigation Risk Flagging ──────────────────────────────────────

def compute_litigation_risk(
    rule: dict, applied_savings: float, confidence_score: float
) -> dict:
    """Compute litigation risk for an exemption."""
    ambiguity = round(1.0 - confidence_score, 2)

    if applied_savings >= 5000:
        materiality = "high"
        materiality_score = 0.9
    elif applied_savings >= 1000:
        materiality = "medium"
        materiality_score = 0.5
    else:
        materiality = "low"
        materiality_score = 0.2

    metadata = rule.get("metadata", {})
    if isinstance(metadata, str):
        try:
            metadata = json.loads(metadata)
        except (json.JSONDecodeError, TypeError):
            metadata = {}

    sunset = metadata.get("sunset_date")
    volatility = 0.1
    if sunset:
        try:
            sunset_dt = datetime.strptime(sunset, "%Y-%m-%d")
            days_to_sunset = (sunset_dt - datetime.now()).days
            if days_to_sunset < 365:
                volatility = 0.8
            elif days_to_sunset < 730:
                volatility = 0.4
        except (ValueError, TypeError):
            pass

    risk_score = round(
        ambiguity * 0.35
        + materiality_score * 0.30
        + volatility * 0.20
        + (0.15 if not rule.get("confidence_base_score", 0) >= 0.85 else 0),
        2,
    )

    if risk_score >= 0.6:
        risk_level = "high"
    elif risk_score >= 0.35:
        risk_level = "medium"
    else:
        risk_level = "low"

    return {
        "risk_level": risk_level,
        "risk_score": risk_score,
        "ambiguity_score": ambiguity,
        "dollar_materiality": materiality,
        "applied_savings": applied_savings,
        "legislative_volatility": round(volatility, 2),
        "sunset_date": sunset,
    }


# ── Feature 7: Rule Sunset & Expiration Enforcement ─────────────────────────

def check_sunset(
    rule: dict, as_of: datetime | None = None
) -> dict:
    """Check if a rule is expired or approaching sunset."""
    now = as_of or datetime.now(timezone.utc)
    metadata = rule.get("metadata", {})
    if isinstance(metadata, str):
        try:
            metadata = json.loads(metadata)
        except (json.JSONDecodeError, TypeError):
            metadata = {}

    sunset_str = metadata.get("sunset_date")
    effective_str = metadata.get("effective_date")

    result = {
        "rule_id": rule["id"],
        "effective_date": effective_str,
        "sunset_date": sunset_str,
        "status": "active",
        "warning": None,
        "days_to_sunset": None,
    }

    if not sunset_str:
        result["status"] = "no_expiration"
        return result

    try:
        sunset_dt = datetime.strptime(sunset_str, "%Y-%m-%d").replace(tzinfo=timezone.utc)
    except (ValueError, TypeError):
        return result

    days_remaining = (sunset_dt - now).days

    if days_remaining < 0:
        result["status"] = "expired"
        result["warning"] = f"Rule expired {abs(days_remaining)} days ago on {sunset_str}"
        result["days_to_sunset"] = days_remaining
    elif days_remaining <= 30:
        result["status"] = "sunset_imminent"
        result["warning"] = f"Rule expires in {days_remaining} days on {sunset_str}"
        result["days_to_sunset"] = days_remaining
    elif days_remaining <= 90:
        result["status"] = "sunset_approaching"
        result["warning"] = f"Rule expires in {days_remaining} days on {sunset_str}"
        result["days_to_sunset"] = days_remaining
    else:
        result["days_to_sunset"] = days_remaining

    return result


def enforce_sunset(
    rules: list[dict], as_of: datetime | None = None
) -> tuple[list[dict], list[dict]]:
    """Filter out expired rules. Returns (active_rules, expired_rules)."""
    active = []
    expired = []
    for rule in rules:
        status = check_sunset(rule, as_of)
        if status["status"] == "expired":
            expired.append({**rule, "_sunset_info": status})
        else:
            rule["_sunset_info"] = status
            active.append(rule)
    return active, expired


# ── Feature 9: Documentation Sufficiency Audit Scoring ───────────────────────

def score_documentation_sufficiency(
    rule: dict, verified_docs: list[str], buyer_name: str = ""
) -> dict:
    """Score documentation completeness for an exemption."""
    docs_raw = rule.get("documentation_required", "[]")
    if isinstance(docs_raw, str):
        docs = json.loads(docs_raw) if docs_raw else []
    else:
        docs = docs_raw

    if not docs:
        return {
            "sufficiency_score": 1.0,
            "completeness": 1.0,
            "validity": 1.0,
            "identity_match": 1.0,
            "details": "No documentation required",
        }

    total_docs = len(docs)
    mandatory = [d for d in docs if isinstance(d, dict) and d.get("mandatory")]
    mandatory_count = len(mandatory)

    if mandatory_count > 0:
        verified_count = min(len(verified_docs), mandatory_count)
        completeness = verified_count / mandatory_count
    else:
        completeness = 1.0

    validity = 1.0 if verified_docs else 0.5
    identity = 1.0 if buyer_name and len(buyer_name) > 1 else 0.8
    score = round(completeness * 0.50 + validity * 0.30 + identity * 0.20, 2)

    return {
        "sufficiency_score": score,
        "completeness": round(completeness, 2),
        "validity": round(validity, 2),
        "identity_match": round(identity, 2),
        "total_docs_required": total_docs,
        "mandatory_docs": mandatory_count,
        "verified_docs_count": len(verified_docs),
        "details": "sufficient" if score >= 0.7 else "insufficient — may downgrade eligibility",
    }


# ── Feature 13: Cross-State Reciprocity ──────────────────────────────────────

RECIPROCITY_AGREEMENTS: dict[tuple[str, str], dict] = {
    ("TX", "CA"): {"credit_allowed": True, "max_credit_pct": 1.0, "notes": "TX allows credit for tax paid to CA"},
    ("TX", "AZ"): {"credit_allowed": True, "max_credit_pct": 1.0, "notes": "TX allows credit for tax paid to AZ"},
    ("TX", "NM"): {"credit_allowed": True, "max_credit_pct": 1.0, "notes": "TX allows credit for tax paid to NM"},
    ("CA", "TX"): {"credit_allowed": True, "max_credit_pct": 1.0, "notes": "CA allows credit for use tax paid to TX"},
    ("AZ", "TX"): {"credit_allowed": True, "max_credit_pct": 1.0, "notes": "AZ allows credit for tax paid to TX"},
    ("NM", "TX"): {"credit_allowed": True, "max_credit_pct": 1.0, "notes": "NM allows credit for GRT paid to TX"},
}


def calculate_reciprocity(
    purchase_state: str,
    registration_state: str,
    tax_paid: float,
    vehicle_price: float,
) -> dict:
    """Calculate cross-state reciprocity credit."""
    from app.services.engines.tax_calc import STATE_RATES

    if purchase_state == registration_state:
        return {"reciprocity_applies": False, "credit": 0.0, "note": "Same state — no reciprocity needed"}

    key = (purchase_state.upper(), registration_state.upper())
    agreement = RECIPROCITY_AGREEMENTS.get(key)

    if not agreement or not agreement["credit_allowed"]:
        return {
            "reciprocity_applies": False,
            "credit": 0.0,
            "note": f"No reciprocity agreement between {purchase_state} and {registration_state}",
            "warning": "Buyer may owe full tax in registration state",
        }

    reg_rate = STATE_RATES.get(registration_state.upper(), 0.0625)
    reg_tax = round(vehicle_price * reg_rate, 2)
    credit = min(tax_paid, round(reg_tax * agreement["max_credit_pct"], 2))
    remaining = max(0.0, round(reg_tax - credit, 2))

    return {
        "reciprocity_applies": True,
        "purchase_state": purchase_state,
        "registration_state": registration_state,
        "tax_paid_in_purchase_state": tax_paid,
        "tax_owed_in_registration_state": reg_tax,
        "reciprocity_credit": credit,
        "remaining_tax_owed": remaining,
        "note": agreement["notes"],
    }


# ── Feature 16: Safe Harbor Compliance ───────────────────────────────────────

SAFE_HARBOR_THRESHOLDS: dict[str, dict] = {
    "TX": {
        "max_exemption_value": 250000,
        "max_stacked_exemptions": 3,
        "require_form_filing": True,
        "notes": "TX Comptroller safe harbor: exemptions with proper form filing are presumed valid",
    },
    "CA": {
        "max_exemption_value": 100000,
        "max_stacked_exemptions": 2,
        "require_form_filing": True,
        "notes": "CA CDTFA safe harbor for properly documented exemptions",
    },
}


def check_safe_harbor(
    state: str,
    total_savings: float,
    exemption_count: int,
    forms_filed: bool = False,
) -> dict:
    """Check if a transaction qualifies for safe harbor protection."""
    thresholds = SAFE_HARBOR_THRESHOLDS.get(state.upper())
    if not thresholds:
        return {
            "safe_harbor_available": False,
            "note": f"No safe harbor thresholds defined for {state}",
        }

    within_value = total_savings <= thresholds["max_exemption_value"]
    within_count = exemption_count <= thresholds["max_stacked_exemptions"]
    forms_ok = forms_filed or not thresholds["require_form_filing"]

    qualifies = within_value and within_count and forms_ok

    return {
        "safe_harbor_available": True,
        "qualifies": qualifies,
        "state": state,
        "total_savings": total_savings,
        "max_exemption_value": thresholds["max_exemption_value"],
        "within_value_limit": within_value,
        "exemption_count": exemption_count,
        "max_stacked": thresholds["max_stacked_exemptions"],
        "within_count_limit": within_count,
        "forms_filed": forms_ok,
        "notes": thresholds["notes"],
        "recommendation": (
            "Transaction within safe harbor parameters" if qualifies
            else "Conservative fallback recommended — exceeds safe harbor limits"
        ),
    }
