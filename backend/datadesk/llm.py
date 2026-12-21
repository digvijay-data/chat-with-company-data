"""Thin wrapper around the Anthropic SDK: JSON-schema structured outputs with prompt caching."""

from __future__ import annotations

import json
import logging

from datadesk.config import get_settings

log = logging.getLogger(__name__)


class LLMError(Exception):
    pass


class Claude:
    def __init__(self, model: str | None = None, effort: str | None = None):
        import anthropic

        s = get_settings()
        self.model = model or s.model
        self.effort = effort or s.effort
        self.client = anthropic.Anthropic(max_retries=2, timeout=60)

    def json(self, system: str, user: str, schema: dict, max_tokens: int = 8000) -> dict:
        """One structured-output call. The system prompt is cached (it holds the stable schema)."""
        import anthropic

        try:
            resp = self.client.beta.messages.create(
                model=self.model,
                max_tokens=max_tokens,
                betas=["server-side-fallback-2026-07-01"],
                fallbacks="default",
                system=[{"type": "text", "text": system, "cache_control": {"type": "ephemeral"}}],
                messages=[{"role": "user", "content": user}],
                output_config={"effort": self.effort, "format": {"type": "json_schema", "schema": schema}},
            )
        except anthropic.APIConnectionError as e:
            raise LLMError(f"could not reach the Claude API: {e}") from e
        except anthropic.RateLimitError as e:
            raise LLMError("Claude API rate limit reached") from e
        except anthropic.APIStatusError as e:
            raise LLMError(f"Claude API error {e.status_code}") from e
        if resp.stop_reason == "refusal":
            raise LLMError("the model declined this request")
        if resp.stop_reason == "max_tokens":
            raise LLMError("the model ran out of output tokens")
        text = next((b.text for b in resp.content if b.type == "text"), "")
        try:
            return json.loads(text)
        except json.JSONDecodeError as e:
            raise LLMError("model returned invalid JSON") from e


_client: Claude | None = None


def get_llm() -> Claude | None:
    """Claude client in live mode, None in demo mode (callers fall back to the offline path)."""
    global _client
    if not get_settings().live():
        return None
    if _client is None:
        try:
            _client = Claude()
        except Exception as e:  # missing SDK credentials etc.
            log.warning("Claude unavailable, using demo mode: %s", e)
            return None
    return _client
