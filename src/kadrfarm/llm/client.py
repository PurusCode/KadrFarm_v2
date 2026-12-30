import json
import logging
from typing import Any
from openai import OpenAI
from ..config import Settings, get_settings

log = logging.getLogger(__name__)


class LLMError(RuntimeError):
    pass


class LLMClient:
    """OpenAI-compatible client with explicit primary/secondary routing.

    creative_call  -> never falls back to secondary
    technical_call -> may fall back to secondary
    """

    def __init__(self, settings: Settings | None = None):
        self.s = settings or get_settings()
        self._primary = OpenAI(
            base_url=self.s.llm_primary_base_url,
            api_key=self.s.llm_primary_api_key or "not-set",
            timeout=self.s.llm_primary_timeout_seconds,
        )
        self._secondary = OpenAI(
            base_url=self.s.llm_secondary_base_url,
            api_key=self.s.llm_secondary_api_key or "ollama",
            timeout=self.s.llm_secondary_timeout_seconds,
        )

    def _chat(self, client: OpenAI, model: str, messages: list[dict], json_mode: bool) -> str:
        kwargs: dict[str, Any] = dict(model=model, messages=messages)
        if json_mode:
            kwargs["response_format"] = {"type": "json_object"}
        resp = client.chat.completions.create(**kwargs)
        if not resp.choices:
            raise LLMError("empty choices in LLM response")
        return resp.choices[0].message.content or ""

    def creative_json(self, messages, provider=None, model=None, json_mode=True):
        provider = provider or self.s.semantic_visual_planner_provider
        if provider != "primary":
            log.warning("forcing primary")
        raw = self._chat(self._primary, model or self.s.llm_primary_model, messages, json_mode)
        return json.loads(raw)

    def claude_json(self, messages: list[dict]) -> dict:
        """Claude через Anthropic-нативный протокол TeamoRouter."""
        from anthropic import Anthropic
        client = Anthropic(
            base_url=self.s.anthropic_base_url,
            api_key=self.s.anthropic_api_key,
        )
        r = client.messages.create(
            model=self.s.llm_script_model,
            max_tokens=4096,
            messages=messages,
        )
        return json.loads(r.content[0].text)

    def technical_json(self, messages: list[dict]) -> dict:
        """Technical call: primary first, secondary fallback."""
        try:
            raw = self._chat(self._primary, self.s.llm_primary_model, messages, True)
            return json.loads(raw)
        except Exception as primary_exc:
            log.warning("primary failed (%s), falling back to secondary", primary_exc)
            try:
                raw = self._chat(self._secondary, self.s.llm_secondary_model, messages, True)
                return json.loads(raw)
            except Exception as secondary_exc:
                raise LLMError(
                    f"both providers failed; primary={primary_exc}; secondary={secondary_exc}"
                ) from secondary_exc