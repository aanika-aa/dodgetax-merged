"""Extract structured exemption rules from fetched content using Claude API."""

import logging

import anthropic

from app.config import settings

from .prompts import EXTRACTION_TOOL, SYSTEM_PROMPT, build_user_prompt
from .schemas import ExtractionResult, ExtractedRule, FetchedContent

logger = logging.getLogger(__name__)


async def extract_rules(
    state_code: str,
    state_name: str,
    base_rate: float,
    tax_type: str,
    existing_rules_compact: list[dict],
    fetched_contents: list[FetchedContent],
) -> ExtractionResult:
    """Call Claude API to extract exemption rules from fetched source content.

    Uses tool_use with forced tool_choice to get structured JSON output.
    """
    content_dicts = [
        {"url": c.url, "text": c.text}
        for c in fetched_contents
        if c.success and c.text
    ]

    if not content_dicts:
        logger.warning(f"[{state_code}] No successful content to extract from")
        return ExtractionResult(
            state_code=state_code,
            rules=[],
            notes="No source content available for extraction.",
        )

    user_prompt = build_user_prompt(
        state_code=state_code,
        state_name=state_name,
        base_rate=base_rate,
        tax_type=tax_type,
        existing_rules_compact=existing_rules_compact,
        fetched_contents=content_dicts,
    )

    try:
        client = anthropic.AsyncAnthropic(api_key=settings.anthropic_api_key)

        response = await client.messages.create(
            model=settings.claude_model,
            max_tokens=4096,
            system=SYSTEM_PROMPT,
            messages=[{"role": "user", "content": user_prompt}],
            tools=[EXTRACTION_TOOL],
            tool_choice={"type": "tool", "name": "extract_exemption_rules"},
        )

        for block in response.content:
            if block.type == "tool_use" and block.name == "extract_exemption_rules":
                return _parse_tool_result(block.input, state_code)

        logger.warning(f"[{state_code}] No tool_use block in Claude response")
        return ExtractionResult(
            state_code=state_code,
            rules=[],
            notes="Claude did not return a tool call.",
        )

    except anthropic.APIError as e:
        logger.error(f"[{state_code}] Claude API error: {e}")
        return ExtractionResult(
            state_code=state_code,
            rules=[],
            notes=f"Claude API error: {e}",
        )
    except Exception as e:
        logger.error(f"[{state_code}] Extraction error: {e}")
        return ExtractionResult(
            state_code=state_code,
            rules=[],
            notes=f"Extraction error: {e}",
        )


def _parse_tool_result(tool_input: dict, state_code: str) -> ExtractionResult:
    """Parse and validate the tool call output from Claude."""
    validated_rules: list[ExtractedRule] = []
    notes = tool_input.get("notes", "")

    raw_rules = tool_input.get("rules", [])
    for i, raw_rule in enumerate(raw_rules):
        try:
            rule = ExtractedRule.model_validate(raw_rule)
            validated_rules.append(rule)
        except Exception as e:
            rule_name = raw_rule.get("name", f"rule_{i}")
            logger.warning(
                f"[{state_code}] Skipping invalid rule '{rule_name}': {e}"
            )

    logger.info(
        f"[{state_code}] Extracted {len(validated_rules)}/{len(raw_rules)} valid rules"
    )

    return ExtractionResult(
        state_code=state_code,
        rules=validated_rules,
        notes=notes,
    )
