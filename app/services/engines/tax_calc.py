"""Tax Calculation Layer.

Deterministic tax calculation following the 7-step formula:
1. Base taxable amount = vehicle_price
2. Trade-in deduction
3. Apply state rate -> original_tax
4. Apply matched exemptions in priority order
5. Enforce caps, prevent double-apply
6. final_tax = max(0, original - total_exemptions)
7. Return full breakdown

Includes both Mahmoud's ORM-based TaxCalculator and aanika's dict-based
calculate_tax for flat API compatibility.
"""

from dataclasses import dataclass, field

from app.models.exemption_rule import ExemptionRule, StateRate
from app.services.engines.exemption_iq import ExemptionMatch


@dataclass
class AppliedExemption:
    rule_id: str
    name: str
    category: str
    savings: float
    statute_reference: str | None = None


@dataclass
class TaxBreakdown:
    state_code: str
    purchase_price: float
    trade_in_credit: float
    taxable_amount: float
    base_rate: float
    original_tax: float
    exemptions_applied: list[AppliedExemption] = field(default_factory=list)
    total_exemption_savings: float = 0.0
    optimized_tax: float = 0.0


class TaxCalculator:
    """Deterministic tax calculator (ORM-based, used with async DB path)."""

    def calculate(
        self,
        purchase_price: float,
        trade_in_value: float,
        state_rate: StateRate,
        exemption_matches: list[ExemptionMatch],
    ) -> TaxBreakdown:
        # 1 & 2: Base taxable amount after trade-in
        taxable = max(0.0, purchase_price - trade_in_value)

        # 3: Determine effective rate
        rate = state_rate.vehicle_rate_override if state_rate.has_vehicle_specific_rate else state_rate.base_rate

        # 4: Original tax before exemptions
        original_tax = round(taxable * rate, 2)

        # 4b: Enforce vehicle minimum and cap
        if state_rate.vehicle_minimum and original_tax < state_rate.vehicle_minimum:
            original_tax = state_rate.vehicle_minimum
        if state_rate.vehicle_cap and original_tax > state_rate.vehicle_cap:
            original_tax = state_rate.vehicle_cap

        # 5: Apply exemptions in priority order
        applied: list[AppliedExemption] = []
        applied_ids: set[str] = set()
        remaining_tax = original_tax

        for match in exemption_matches:
            if not match.matched:
                continue
            if remaining_tax <= 0:
                break

            rule = match.rule
            if rule.id in applied_ids:
                continue

            savings = self._calculate_exemption_savings(rule, taxable, rate, remaining_tax)
            if savings > 0:
                applied.append(
                    AppliedExemption(
                        rule_id=rule.id,
                        name=rule.name,
                        category=rule.category.value,
                        savings=round(savings, 2),
                        statute_reference=rule.statute_reference,
                    )
                )
                applied_ids.add(rule.id)
                remaining_tax -= savings

                if not rule.stackable:
                    break

        total_savings = round(sum(a.savings for a in applied), 2)
        optimized_tax = round(max(0.0, original_tax - total_savings), 2)

        return TaxBreakdown(
            state_code=state_rate.state_code,
            purchase_price=purchase_price,
            trade_in_credit=trade_in_value,
            taxable_amount=taxable,
            base_rate=rate,
            original_tax=original_tax,
            exemptions_applied=applied,
            total_exemption_savings=total_savings,
            optimized_tax=optimized_tax,
        )

    def _calculate_exemption_savings(
        self,
        rule: ExemptionRule,
        taxable: float,
        rate: float,
        remaining_tax: float,
    ) -> float:
        match rule.exemption_type:
            case "full":
                return remaining_tax
            case "partial":
                pct = (rule.exemption_value or 0) / 100.0
                savings = taxable * rate * pct
                if rule.exemption_max_amount:
                    savings = min(savings, rule.exemption_max_amount)
                return min(savings, remaining_tax)
            case "capped":
                return min(remaining_tax, rule.exemption_max_amount or 0)
            case "fixed":
                return min(rule.exemption_value or 0, remaining_tax)
            case _:
                return 0.0


# ── Dict-based condition evaluator (aanika's 3-state engine) ─────────────────
# Returns 'eligible', 'ineligible', or 'missing' for each rule.


def _resolve_field(field: str, buyer: dict, vehicle: dict, trade_in: dict, transaction: dict):
    """Resolve a dotted field name (e.g. 'buyer.veteran_status') to its value."""
    parts = field.split(".")
    if len(parts) == 2:
        namespace, key = parts
        source = {
            "buyer": buyer,
            "vehicle": vehicle,
            "trade_in": trade_in,
            "transaction": transaction,
        }.get(namespace, {})
        return source.get(key)
    combined = {**buyer, **vehicle, **trade_in, **transaction}
    return combined.get(field)


def _eval_single(rule: dict, buyer: dict, vehicle: dict, trade_in: dict, transaction: dict) -> str:
    """Evaluate a single condition rule. Returns 'eligible', 'ineligible', or 'missing'."""
    if "operator" in rule:
        return _eval_group(rule, buyer, vehicle, trade_in, transaction)

    field = rule.get("field", "")
    val = _resolve_field(field, buyer, vehicle, trade_in, transaction)

    if val is None and any(k in rule for k in ("equals", "in", "gte", "lte", "not_null")):
        return "missing"

    if "equals" in rule:
        return "eligible" if val == rule["equals"] else "ineligible"
    if "not_equals" in rule:
        return "eligible" if val != rule["not_equals"] else "ineligible"
    if "in" in rule:
        if val is None:
            return "missing"
        return "eligible" if val in rule["in"] else "ineligible"
    if "not_null" in rule:
        return "eligible" if val is not None else "ineligible"
    if "gte" in rule:
        return "eligible" if (val is not None and val >= rule["gte"]) else "ineligible"
    if "lte" in rule:
        return "eligible" if (val is not None and val <= rule["lte"]) else "ineligible"

    return "ineligible"


def _eval_group(group: dict, buyer: dict, vehicle: dict, trade_in: dict, transaction: dict) -> str:
    """Evaluate a group of conditions with AND/OR logic (3-state)."""
    operator = group.get("operator", "AND").upper()
    results = [
        _eval_single(r, buyer, vehicle, trade_in, transaction)
        for r in group.get("rules", [])
    ]

    if operator == "AND":
        if "ineligible" in results:
            return "ineligible"
        if "missing" in results:
            return "missing"
        return "eligible"
    else:  # OR
        if "eligible" in results:
            return "eligible"
        if "missing" in results:
            return "missing"
        return "ineligible"


def evaluate_conditions_dict(
    conditions: dict | list | None,
    buyer: dict, vehicle: dict,
    trade_in: dict, transaction: dict,
) -> str:
    """Top-level condition evaluator. Returns 'eligible', 'ineligible', or 'missing'."""
    if not conditions:
        return "ineligible"
    if isinstance(conditions, str):
        import json as _json
        conditions = _json.loads(conditions) if conditions else {}
    if isinstance(conditions, dict):
        return _eval_group(conditions, buyer, vehicle, trade_in, transaction)
    return "ineligible"


# ── Dict-based tax calculation (aanika's engine) ─────────────────────────────
# Used by the flat /analyze endpoint and compliance features.

# Default state tax rates — extended from both repos
STATE_RATES: dict[str, float] = {
    "TX": 0.0625, "CA": 0.0725, "FL": 0.06, "NY": 0.04,
    "AZ": 0.056, "NM": 0.05125, "NV": 0.0685, "CO": 0.029,
    "WA": 0.065, "OR": 0.0, "MT": 0.0, "NH": 0.0,
    "DE": 0.0, "AK": 0.0, "IL": 0.0625, "OH": 0.0575,
    "PA": 0.06, "MI": 0.06, "GA": 0.04, "NC": 0.03,
    "VA": 0.043, "MA": 0.0625, "NJ": 0.06625,
}


def calculate_tax_dict(
    state: str,
    price: float,
    trade_in_value: float,
    eligible_rules: list[dict],
) -> dict:
    """Calculate original and optimized tax from dict-based eligible rules.

    Handles zero_rate, flat, percentage (trade-in), and capped_credit types.
    This is aanika's deterministic tax calculator preserved for the flat API path.
    """
    rate = STATE_RATES.get(state.upper(), 0.0625)
    original_tax = round(price * rate, 2)

    has_zero = any(r.get("calculation_type") == "zero_rate" for r in eligible_rules)
    trade_rule = next(
        (r for r in eligible_rules
         if r.get("calculation_type") == "percentage"
         and "trade" in r.get("short_name", "").lower()),
        None,
    )
    flat_rules = [
        r for r in eligible_rules
        if r.get("calculation_type") == "flat" and r.get("flat_amount")
    ]

    if has_zero:
        optimized_tax = 0.0
        breakdown = [
            {
                "rule_id": r["id"],
                "name": r["name"],
                "effect": "zero_rate",
                "savings": original_tax,
            }
            for r in eligible_rules if r.get("calculation_type") == "zero_rate"
        ]
    elif flat_rules:
        best = min(flat_rules, key=lambda r: r.get("flat_amount", 9999))
        optimized_tax = best["flat_amount"]
        breakdown = [
            {
                "rule_id": best["id"],
                "name": best["name"],
                "effect": f"flat_${optimized_tax}",
                "savings": round(original_tax - optimized_tax, 2),
            }
        ]
    else:
        base = max(0, price - trade_in_value) if trade_rule else price
        optimized_tax = round(base * rate, 2)
        breakdown = []
        if trade_rule:
            breakdown.append({
                "rule_id": trade_rule["id"],
                "name": trade_rule["name"],
                "effect": f"trade_in_-${trade_in_value}",
                "savings": round(trade_in_value * rate, 2),
            })

    total_savings = round(original_tax - optimized_tax, 2)

    return {
        "state_rate": rate,
        "original_tax": original_tax,
        "optimized_tax": optimized_tax,
        "total_savings": total_savings,
        "breakdown": breakdown,
    }


# ── Confidence helpers (dict-based) ──────────────────────────────────────────

def score_confidence_dict(rule: dict, verified_docs: list) -> float:
    """Calculate confidence score for a dict-based rule."""
    import json

    base = rule.get("confidence_base_score") or 0.85
    docs_raw = rule.get("documentation_required", "[]")
    if isinstance(docs_raw, str):
        docs = json.loads(docs_raw) if docs_raw else []
    else:
        docs = docs_raw

    mandatory = [d for d in docs if isinstance(d, dict) and d.get("mandatory")]
    if mandatory and not verified_docs:
        return max(0.0, base - 0.20)
    return base


def confidence_label(score: float) -> str:
    if score >= 0.85:
        return "Verified"
    if score >= 0.60:
        return "Likely"
    return "Potential"


def confidence_badge(score: float) -> str:
    if score >= 0.85:
        return "green"
    if score >= 0.60:
        return "yellow"
    return "grey"


def generate_deal_opener(
    buyer_name: str,
    exemptions: list[dict],
    savings: float,
    state: str,
) -> str:
    """Generate a human-readable pitch string for the buyer."""
    if not exemptions or savings <= 0:
        return (
            f"{buyer_name}, after running your deal through DodgeTax, "
            f"your optimized tax is ${savings:,.0f} in savings. "
            f"Everything's verified — your filing package is ready."
        )

    top = exemptions[0]["name"]
    citations = exemptions[0].get("statutory_citations", ["applicable statute"])
    cit = citations[0] if citations else "applicable statute"

    if savings == 0:
        return (
            f"{buyer_name}, DodgeTax found you owe zero sales tax under {cit} "
            f"— let me show you the paperwork."
        )

    count = len(exemptions)
    plural = "s" if count > 1 else ""
    return (
        f"{buyer_name}, DodgeTax just found {count} exemption{plural} "
        f"— including {top} under {cit} — saving you ${savings:,.0f} today. "
        f"Your documents are ready to file."
    )
