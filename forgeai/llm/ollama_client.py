"""Ollama provider (local, default). Uses the native `/api/chat` endpoint."""

from __future__ import annotations

from typing import Any

import httpx

from forgeai.llm.base import LLMClient, LLMError, Message


class OllamaClient(LLMClient):
    """Chat client for a local Ollama server.

    When a JSON schema is supplied it is passed as Ollama's `format` (structured
    outputs, Ollama >= 0.5), which strongly constrains small models to valid JSON.
    """

    provider_name = "ollama"

    def __init__(
        self,
        model: str,
        base_url: str = "http://localhost:11434",
        timeout_s: float = 120.0,
        max_retries: int = 3,
    ) -> None:
        """Create an Ollama client for `model` served at `base_url`."""
        super().__init__(model=model, timeout_s=timeout_s, max_retries=max_retries)
        self.base_url = base_url.rstrip("/")

    def list_models(self) -> list[str]:
        """Return names of models pulled into the local Ollama server."""
        try:
            resp = httpx.get(f"{self.base_url}/api/tags", timeout=min(self.timeout_s, 10.0))
            resp.raise_for_status()
        except httpx.HTTPError as exc:
            raise LLMError(f"Ollama not reachable at {self.base_url}: {exc}") from exc
        return [m.get("name", "") for m in resp.json().get("models", [])]

    def has_model(self) -> bool:
        """Return True if the configured model (with or without `:latest`) is pulled."""
        names = self.list_models()
        wanted = {self.model, f"{self.model}:latest"}
        return any(n in wanted for n in names)

    def _chat_raw(
        self,
        messages: list[Message],
        temperature: float,
        json_schema: dict[str, Any] | None,
    ) -> tuple[str, int, int]:
        payload: dict[str, Any] = {
            "model": self.model,
            "messages": messages,
            "stream": False,
            "options": {"temperature": temperature},
        }
        if self.seed is not None:
            payload["options"]["seed"] = self.seed
        if json_schema is not None:
            payload["format"] = json_schema
        try:
            resp = httpx.post(f"{self.base_url}/api/chat", json=payload, timeout=self.timeout_s)
        except httpx.HTTPError as exc:
            raise LLMError(f"Ollama request failed: {exc}") from exc
        if resp.status_code != 200:
            raise LLMError(f"Ollama HTTP {resp.status_code}: {resp.text[:300]}")
        data = resp.json()
        text = (data.get("message") or {}).get("content", "")
        return text, int(data.get("prompt_eval_count", 0)), int(data.get("eval_count", 0))
