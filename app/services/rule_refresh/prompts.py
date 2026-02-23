"""Prompt templates for Claude API rule extraction."""

import json

from app.models.exemption_rule import ExemptionCategory

VALID_CATEGORIES = [c.value for c in ExemptionCategory]

VALID_FIELDS = [
    "buyer.state",
    "buyer.entity_type",
    "buyer.veteran",
    "buyer.veteran_status",
    "buyer.disability_rating",
    "buyer.va_disability_rating",
    "buyer.disability_type",
    "buyer.orthopedic_documentation",
    "buyer.is_nonprofit",
    "buyer.is_government",
    "buyer.is_tribal_member",
    "buyer.business_type",
    "buyer.has_ag_certificate",
    "buyer.income_below_threshold",
    "buyer.is_dealer",
    "buyer.is_new_resident",
    "vehicle.type",
    "vehicle.fuel_type",
    "vehicle.year",
    "vehicle.price",
    "vehicle.msrp",
    "vehicle.is_new",
    "vehicle.gvwr_lbs",
    "vehicle.has_adaptive_equipment",
    "deal.state",
    "deal.purchase_type",
    "deal.purchase_price",
    "deal.trade_in_value",
    "deal.trade_in_present",
    "deal.transfer_type",
    "deal.out_of_state_tax_paid",
]

VALID_OPERATORS = ["eq", "neq", "gt", "gte", "lt", "lte", "in", "not_in", "between", "exists", "contains"]
VALID_EXEMPTION_TYPES = ["full", "partial", "capped", "fixed"]

SYSTEM_PROMPT = """\
You are a conservative, precise tax law data extractor for the DodgeTax system.
Your job is to extract vehicle sales/use tax exemption rules from official state
government sources.

CRITICAL RULES:
1. Only extract rules that are clearly substantiated by the source text provided.
2. Do NOT fabricate or infer rules not present in the source.
3. Be conservative — if unsure, skip the rule rather than make assumptions.
4. Use EXACT field names, operators, and categories from the valid lists provided.
5. Condition trees must use the specified format:
   - Leaf: {"field": "<field_name>", "op": "<operator>", "value": <value>}
   - Group: {"operator": "AND"|"OR", "conditions": [<leaf_or_group>, ...]}
6. Boolean fields should use {"op": "eq", "value": true} or {"op": "eq", "value": false}.
7. Include statute references when mentioned in the source text.
8. Set exemption_type accurately:
   - "full": 100% tax exemption
   - "partial": percentage reduction (set exemption_value to the %)
   - "capped": full exemption up to a dollar cap (set exemption_max_amount)
   - "fixed": fixed dollar amount off (set exemption_value)
9. For existing rules that appear in the source, update them if the source has
   newer/different information. Otherwise preserve them as-is.
10. Return an empty rules list if the source text doesn't contain extractable rules.
"""


def build_user_prompt(
    state_code: str,
    state_name: str,
    base_rate: float,
    tax_type: str,
    existing_rules_compact: list[dict],
    fetched_contents: list[dict],
) -> str:
    """Build the user prompt with state context and fetched content."""
    existing_json = json.dumps(existing_rules_compact, indent=2) if existing_rules_compact else "[]"

    source_sections = []
    for content in fetched_contents:
        source_sections.append(
            f"--- Source: {content['url']} ---\n{content['text']}\n--- End Source ---"
        )
    source_text = "\n\n".join(source_sections) if source_sections else "(No source content available)"

    return f"""\
Extract vehicle tax exemption rules for {state_name} ({state_code}).

STATE CONTEXT:
- State: {state_name} ({state_code})
- Base tax rate: {base_rate * 100:.2f}%
- Tax type: {tax_type}

EXISTING RULES (for reference — update if source has newer info, add new ones found):
{existing_json}

VALID FIELD NAMES (use exactly these):
{json.dumps(VALID_FIELDS)}

VALID OPERATORS: {json.dumps(VALID_OPERATORS)}

VALID CATEGORIES: {json.dumps(VALID_CATEGORIES)}

VALID EXEMPTION TYPES: {json.dumps(VALID_EXEMPTION_TYPES)}

SOURCE CONTENT:
{source_text}

Extract all vehicle sales/use tax exemption rules found in the source content above.
For each rule, provide the complete structured data including conditions, documents,
and exemption type. Only include rules clearly supported by the source text.
If a rule already exists in the existing rules list and the source confirms it without
changes, you may still include it with the same data to confirm it.
Include a brief "notes" field summarizing what you found or didn't find.
"""


EXTRACTION_TOOL = {
    "name": "extract_exemption_rules",
    "description": (
        "Submit extracted vehicle tax exemption rules from state government source text. "
        "Each rule must have a valid condition tree, category, and exemption type."
    ),
    "input_schema": {
        "type": "object",
        "properties": {
            "state_code": {
                "type": "string",
                "description": "Two-letter state code (e.g. 'TX')",
            },
            "rules": {
                "type": "array",
                "description": "List of extracted exemption rules",
                "items": {
                    "type": "object",
                    "properties": {
                        "category": {
                            "type": "string",
                            "enum": VALID_CATEGORIES,
                            "description": "Exemption category",
                        },
                        "name": {
                            "type": "string",
                            "description": "Short descriptive name",
                        },
                        "description": {
                            "type": "string",
                            "description": "What this exemption does and who qualifies",
                        },
                        "statute_reference": {
                            "type": ["string", "null"],
                            "description": "Legal statute or code reference",
                        },
                        "conditions": {
                            "type": "object",
                            "description": (
                                "Condition tree. Leaf: {field, op, value}. "
                                "Group: {operator: 'AND'|'OR', conditions: [...]}"
                            ),
                        },
                        "exemption_type": {
                            "type": "string",
                            "enum": VALID_EXEMPTION_TYPES,
                            "description": "Type of exemption effect",
                        },
                        "exemption_value": {
                            "type": ["number", "null"],
                            "description": "Percentage or fixed dollar amount",
                        },
                        "exemption_max_amount": {
                            "type": ["number", "null"],
                            "description": "Maximum dollar amount cap",
                        },
                        "required_documents": {
                            "type": "array",
                            "items": {"type": "string"},
                            "description": "Required documents to claim",
                        },
                        "priority": {
                            "type": "integer",
                            "description": "Priority (1=low, 10=high)",
                        },
                        "stackable": {
                            "type": "boolean",
                            "description": "Whether this can stack with other exemptions",
                        },
                        "source_urls": {
                            "type": "array",
                            "items": {"type": "string"},
                            "description": "Source URLs that substantiate this rule",
                        },
                    },
                    "required": [
                        "category",
                        "name",
                        "description",
                        "conditions",
                        "exemption_type",
                    ],
                },
            },
            "notes": {
                "type": "string",
                "description": "Summary of what was found or not found in the sources",
            },
        },
        "required": ["state_code", "rules", "notes"],
    },
}
