"""Optional OpenAI-compatible cloud provider (OpenAI, Groq, OpenRouter, Together, ...)."""

from __future__ import annotations

from typing import Any

import httpx

from forgeai.llm.base import LLMClient, LLMError, Message


class CloudClient(LLMClient):
    """Chat client for any server implementing `POST {base_url}/chat/completions`.

    JSON mode uses `response_format={"type": "json_object"}`, which is the most widely
    supported variant; schema conformance is enforced afterwards by `generate_json`.
    """

    provider_name = "cloud"

    def __init__(
        self,
        model: str,
        base_url: str,
        api_key: str,
        timeout_s: float = 120.0,
        max_retries: int = 3,
    ) -> None:
        """Create a cloud client. Raises `LLMError` if no API key is configured."""
        super().__init__(model=model, timeout_s=timeout_s, max_retries=max_retries)
        if not api_key:
            raise LLMError("Cloud provider selected but FORGEAI_CLOUD_API_KEY is empty")
        self.base_url = base_url.rstrip("/")
        self._headers = {"Authorization": f"Bearer {api_key}"}

    def _chat_raw(
        self,
        messages: list[Message],
        temperature: float,
        json_schema: dict[str, Any] | None,
    ) -> tuple[str, int, int]:
        payload: dict[str, Any] = {
            "model": self.model,
            "messages": messages,
            "temperature": temperature,
        }
        if self.seed is not None:
            payload["seed"] = self.seed  # OpenAI-compatible; best effort on other providers
        if json_schema is not None:
            payload["response_format"] = {"type": "json_object"}
        try:
            resp = httpx.post(
                f"{self.base_url}/chat/completions",
                json=payload,
                headers=self._headers,
                timeout=self.timeout_s,
            )
        except httpx.HTTPError as exc:
            raise LLMError(f"Cloud request failed: {exc}") from exc
        if resp.status_code != 200:
            raise LLMError(f"Cloud HTTP {resp.status_code}: {resp.text[:300]}")
        data = resp.json()
        try:
            text = data["choices"][0]["message"]["content"] or ""
        except (KeyError, IndexError, TypeError) as exc:
            raise LLMError(f"Unexpected cloud response shape: {str(data)[:300]}") from exc
        usage = data.get("usage") or {}
        return text, int(usage.get("prompt_tokens", 0)), int(usage.get("completion_tokens", 0))
