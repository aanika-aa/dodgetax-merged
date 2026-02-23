"""Exemption IQ: Deterministic rule evaluation engine.

Evaluates JSON condition trees against a deal context to find
applicable tax exemptions. No AI involved — purely deterministic.
"""

from dataclasses import dataclass, field

from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from app.models.buyer import BuyerProfile
from app.models.deal import Deal
from app.models.exemption_rule import ExemptionRule
from app.models.vehicle import Vehicle


@dataclass
class ExemptionMatch:
    rule: ExemptionRule
    matched: bool
    match_details: dict
    missing_fields: list[str] = field(default_factory=list)
    confidence_score: float = 0.0


def build_context(deal: Deal, buyer: BuyerProfile, vehicle: Vehicle) -> dict:
    """Flatten deal/buyer/vehicle into a dot-notation-accessible dict for rule evaluation."""
    return {
        # Buyer attributes
        "buyer.state": buyer.state,
        "buyer.entity_type": buyer.entity_type,
        "buyer.veteran": buyer.veteran,
        "buyer.disability_rating": buyer.disability_rating,
        "buyer.is_nonprofit": buyer.is_nonprofit,
        "buyer.is_government": buyer.is_government,
        "buyer.is_tribal_member": buyer.is_tribal_member,
        "buyer.business_type": buyer.business_type,
        "buyer.has_ag_certificate": buyer.has_ag_certificate,
        "buyer.income_below_threshold": buyer.income_below_threshold,
        "buyer.is_dealer": buyer.is_dealer,
        "buyer.is_new_resident": buyer.is_new_resident,
        # Vehicle attributes
        "vehicle.type": vehicle.vehicle_type,
        "vehicle.fuel_type": vehicle.fuel_type,
        "vehicle.year": vehicle.year,
        "vehicle.price": vehicle.price,
        "vehicle.msrp": vehicle.msrp,
        "vehicle.is_new": vehicle.is_new,
        "vehicle.gvwr_lbs": vehicle.gvwr_lbs,
        "vehicle.has_adaptive_equipment": vehicle.has_adaptive_equipment,
        # Deal attributes
        "deal.state": deal.state_code,
        "deal.purchase_type": deal.purchase_type,
        "deal.purchase_price": deal.purchase_price,
        "deal.trade_in_value": deal.trade_in_value,
        "deal.trade_in_present": deal.trade_in_value > 0,
        "deal.transfer_type": deal.transfer_type,
        "deal.out_of_state_tax_paid": deal.out_of_state_tax_paid,
    }


def evaluate_condition(condition: dict, context: dict) -> tuple[bool, dict]:
    """Recursively evaluate a condition node against context.

    Returns (matched, details) where details includes per-condition results.
    """
    if "operator" in condition:
        op = condition["operator"]
        results = [evaluate_condition(c, context) for c in condition.get("conditions", condition.get("rules", []))]
        matches = [r[0] for r in results]
        details = [r[1] for r in results]

        if op in ("AND", "and"):
            return (all(matches), {"operator": "AND", "children": details})
        elif op in ("OR", "or"):
            return (any(matches), {"operator": "OR", "children": details})
        else:
            return (False, {"operator": op, "error": "unknown_operator"})
    else:
        field_name = condition.get("field", "")
        op = condition.get("op", "")
        expected = condition.get("value")
        actual = context.get(field_name)

        # Support aanika's condition format (equals, in, gte, etc.)
        if not op:
            return _evaluate_aanika_condition(condition, context)

        matched = _compare(actual, op, expected)
        return (
            matched,
            {
                "field": field_name,
                "op": op,
                "expected": expected,
                "actual": actual,
                "matched": matched,
            },
        )


def _evaluate_aanika_condition(condition: dict, context: dict) -> tuple[bool, dict]:
    """Evaluate aanika-format conditions (equals, in, gte, etc.)."""
    field_name = condition.get("field", "")
    actual = context.get(field_name)

    if "equals" in condition:
        matched = actual == condition["equals"]
        return matched, {"field": field_name, "op": "equals", "expected": condition["equals"], "actual": actual, "matched": matched}
    if "not_equals" in condition:
        matched = actual != condition["not_equals"]
        return matched, {"field": field_name, "op": "not_equals", "expected": condition["not_equals"], "actual": actual, "matched": matched}
    if "in" in condition:
        matched = actual in condition["in"] if actual is not None else False
        return matched, {"field": field_name, "op": "in", "expected": condition["in"], "actual": actual, "matched": matched}
    if "not_null" in condition:
        matched = actual is not None
        return matched, {"field": field_name, "op": "not_null", "expected": True, "actual": actual, "matched": matched}
    if "gte" in condition:
        matched = actual is not None and actual >= condition["gte"]
        return matched, {"field": field_name, "op": "gte", "expected": condition["gte"], "actual": actual, "matched": matched}
    if "lte" in condition:
        matched = actual is not None and actual <= condition["lte"]
        return matched, {"field": field_name, "op": "lte", "expected": condition["lte"], "actual": actual, "matched": matched}

    return False, {"field": field_name, "op": "unknown", "actual": actual, "matched": False}


def _compare(actual, op: str, expected) -> bool:
    """Perform a single comparison operation."""
    if actual is None:
        if op == "exists":
            return not expected
        return False

    match op:
        case "eq":
            return actual == expected
        case "neq":
            return actual != expected
        case "gt":
            return actual > expected
        case "gte":
            return actual >= expected
        case "lt":
            return actual < expected
        case "lte":
            return actual <= expected
        case "in":
            return actual in expected
        case "not_in":
            return actual not in expected
        case "between":
            return expected[0] <= actual <= expected[1]
        case "exists":
            return (actual is not None) == expected
        case "contains":
            return expected in actual
        case _:
            return False


def find_missing_fields(details: dict) -> list[str]:
    """Walk match details to find fields where actual was None."""
    missing = []
    if "children" in details:
        for child in details["children"]:
            missing.extend(find_missing_fields(child))
    elif details.get("actual") is None and details.get("field"):
        missing.append(details["field"])
    return missing


def extract_condition_fields(conditions: dict) -> list[str]:
    """Extract all field names referenced in a condition tree."""
    fields = []
    if "operator" in conditions:
        for c in conditions.get("conditions", conditions.get("rules", [])):
            fields.extend(extract_condition_fields(c))
    elif "field" in conditions:
        fields.append(conditions["field"])
    return fields


class ExemptionIQ:
    """Deterministic exemption rule matching engine."""

    async def find_applicable_exemptions(
        self,
        deal: Deal,
        buyer: BuyerProfile,
        vehicle: Vehicle,
        db: AsyncSession,
    ) -> list[ExemptionMatch]:
        rules = await self._load_rules(db, deal.state_code)
        context = build_context(deal, buyer, vehicle)

        matches = []
        for rule in rules:
            matched, details = evaluate_condition(rule.conditions, context)
            missing = find_missing_fields(details)
            matches.append(
                ExemptionMatch(
                    rule=rule,
                    matched=matched,
                    match_details=details,
                    missing_fields=missing,
                )
            )

        # Sort: matched first, then by priority descending
        matches.sort(key=lambda m: (not m.matched, -m.rule.priority))
        return matches

    async def _load_rules(self, db: AsyncSession, state_code: str) -> list[ExemptionRule]:
        result = await db.execute(
            select(ExemptionRule)
            .where(ExemptionRule.state_code == state_code, ExemptionRule.is_active.is_(True))
            .order_by(ExemptionRule.priority.desc())
        )
        return list(result.scalars().all())
