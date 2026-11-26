"""Provider selection with automatic fallback to the local Ollama model."""

from __future__ import annotations

import logging
from typing import Any

from forgeai.config import Settings, get_settings
from forgeai.llm.base import LLMClient, LLMError, Message
from forgeai.llm.cloud_client import CloudClient
from forgeai.llm.ollama_client import OllamaClient

logger = logging.getLogger(__name__)


def _make_ollama(s: Settings) -> OllamaClient:
    return OllamaClient(
        model=s.ollama_model,
        base_url=s.ollama_base_url,
        timeout_s=s.llm_timeout_seconds,
        max_retries=s.llm_max_retries,
    )


class FallbackClient(LLMClient):
    """Wraps a primary client; on any `LLMError` it retries the call on a fallback.

    After the first failure the fallback becomes sticky for the rest of the process,
    so a dead cloud endpoint does not cost a timeout on every call.
    """

    provider_name = "fallback"

    def __init__(self, primary: LLMClient, fallback: LLMClient) -> None:
        """Combine `primary` and `fallback`; usage is tracked on this wrapper."""
        super().__init__(
            model=primary.model, timeout_s=primary.timeout_s, max_retries=primary.max_retries
        )
        self.primary = primary
        self.fallback = fallback
        self._use_fallback = False

    @property
    def active(self) -> LLMClient:
        """The client currently serving requests."""
        return self.fallback if self._use_fallback else self.primary

    def _chat_raw(
        self,
        messages: list[Message],
        temperature: float,
        json_schema: dict[str, Any] | None,
    ) -> tuple[str, int, int]:
        if not self._use_fallback:
            try:
                return self.primary._chat_raw(messages, temperature, json_schema)
            except LLMError as exc:
                logger.warning("Primary provider failed (%s); falling back to Ollama", exc)
                self._use_fallback = True
        self.provider_name = self.fallback.provider_name
        self.model = self.fallback.model
        return self.fallback._chat_raw(messages, temperature, json_schema)


def get_llm(settings: Settings | None = None) -> LLMClient:
    """Return the configured LLM client.

    - `ollama`: a plain `OllamaClient`.
    - `cloud`: a `CloudClient`, wrapped in `FallbackClient` → Ollama when
      `llm_fallback_to_ollama` is true. If the cloud client cannot even be built
      (e.g. missing key) and fallback is enabled, Ollama is returned directly.
    """
    s = settings or get_settings()
    if s.llm_provider == "ollama":
        return _make_ollama(s)
    try:
        cloud = CloudClient(
            model=s.cloud_model,
            base_url=s.cloud_base_url,
            api_key=s.cloud_api_key,
            timeout_s=s.llm_timeout_seconds,
            max_retries=s.llm_max_retries,
        )
    except LLMError as exc:
        if not s.llm_fallback_to_ollama:
            raise
        logger.warning("Cloud client unavailable (%s); using Ollama", exc)
        return _make_ollama(s)
    if s.llm_fallback_to_ollama:
        return FallbackClient(cloud, _make_ollama(s))
    return cloud
