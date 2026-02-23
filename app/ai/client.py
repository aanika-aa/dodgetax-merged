"""Anthropic Claude API client wrapper.

Used for: document scanning, rule extraction, recovery email generation.
Never used for: tax calculations or rule evaluation (those are deterministic).
"""

from app.config import settings


class ClaudeClient:
    def __init__(self) -> None:
        self.api_key = settings.anthropic_api_key
        self.model = settings.claude_model

    async def extract_document_fields(self, document_base64: str) -> dict:
        raise NotImplementedError("Claude document extraction not yet implemented")

    async def generate_recovery_email(self, context: dict) -> str:
        raise NotImplementedError("Claude recovery email generation not yet implemented")

    async def generate_deal_opener(self, context: dict) -> str:
        raise NotImplementedError("Claude deal opener generation not yet implemented")
