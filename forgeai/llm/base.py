"""Provider-agnostic LLM interface with robust structured-output generation.

Small open models often wrap JSON in markdown fences, add chatter, or drift from the
schema. `LLMClient.generate_json` defends against this: it extracts the JSON payload,
validates it against a Pydantic model, and on failure re-prompts the model with the
exact error (a "repair" turn) up to `max_retries` times.
"""

from __future__ import annotations

import json
import logging
import re
import time
from abc import ABC, abstractmethod
from dataclasses import dataclass, field
from typing import Any, TypeVar

from pydantic import BaseModel, ValidationError

logger = logging.getLogger(__name__)

Message = dict[str, str]
T = TypeVar("T", bound=BaseModel)


class LLMError(RuntimeError):
    """Raised when a provider call fails (network, HTTP, malformed response)."""


class StructuredOutputError(LLMError):
    """Raised when the model could not produce schema-valid JSON after all retries."""

    def __init__(self, message: str, last_raw: str, errors: list[str]) -> None:
        super().__init__(message)
        self.last_raw = last_raw
        self.errors = errors


@dataclass
class CallRecord:
    """Usage record for a single provider call."""

    provider: str
    model: str
    prompt_tokens: int
    completion_tokens: int
    latency_s: float
    ok: bool


@dataclass
class UsageTracker:
    """Accumulates token and latency usage across calls (for budget tracking)."""

    calls: list[CallRecord] = field(default_factory=list)

    def add(self, record: CallRecord) -> None:
        """Record one call."""
        self.calls.append(record)

    @property
    def total_tokens(self) -> int:
        """Prompt + completion tokens across all calls."""
        return sum(c.prompt_tokens + c.completion_tokens for c in self.calls)

    @property
    def total_latency_s(self) -> float:
        """Wall-clock seconds spent waiting on the provider."""
        return sum(c.latency_s for c in self.calls)

    def summary(self) -> dict[str, Any]:
        """Return a JSON-serialisable usage summary."""
        return {
            "calls": len(self.calls),
            "failed_calls": sum(1 for c in self.calls if not c.ok),
            "prompt_tokens": sum(c.prompt_tokens for c in self.calls),
            "completion_tokens": sum(c.completion_tokens for c in self.calls),
            "total_tokens": self.total_tokens,
            "total_latency_s": round(self.total_latency_s, 3),
        }


_FENCE_RE = re.compile(r"```(?:json|JSON)?\s*(.*?)```", re.DOTALL)


def extract_json_text(raw: str) -> str:
    """Pull the most likely JSON payload out of raw model output.

    Handles markdown fences, leading/trailing prose and `<think>` blocks. Returns the
    substring from the first `{`/`[` to its matching last `}`/`]`; returns the stripped
    input unchanged when no JSON-looking span is found.
    """
    text = re.sub(r"<think>.*?</think>", "", raw, flags=re.DOTALL).strip()
    fence = _FENCE_RE.search(text)
    if fence:
        text = fence.group(1).strip()
    starts = [i for i in (text.find("{"), text.find("[")) if i != -1]
    if not starts:
        return text
    start = min(starts)
    closer = "}" if text[start] == "{" else "]"
    end = text.rfind(closer)
    return text[start : end + 1] if end > start else text[start:]


def _schema_hint(model: type[BaseModel]) -> str:
    return json.dumps(model.model_json_schema(), indent=2)


def set_decoding_seed(client: "LLMClient | None", seed: int | None) -> None:
    """Set the sampling seed on `client` and every client it wraps (`inner`, `primary`,
    `fallback`), so reproducible evaluation also works through the budget/fallback wrappers."""
    stack: list[Any] = [client]
    seen: set[int] = set()
    while stack:
        c = stack.pop()
        if c is None or id(c) in seen:
            continue
        seen.add(id(c))
        if isinstance(c, LLMClient):
            c.seed = seed
        stack += [getattr(c, attr, None) for attr in ("inner", "primary", "fallback")]


class LLMClient(ABC):
    """Abstract chat-completion client. Subclasses implement `_chat_raw` only."""

    provider_name: str = "base"

    def __init__(self, model: str, timeout_s: float = 120.0, max_retries: int = 3) -> None:
        """Create a client.

        Args:
            model: provider-specific model identifier.
            timeout_s: per-request timeout in seconds.
            max_retries: attempts for `generate_json` (first try + repairs).
        """
        self.model = model
        self.timeout_s = timeout_s
        self.max_retries = max_retries
        self.usage = UsageTracker()
        # Sampling seed sent to providers that support one (None = provider default). Set
        # through `set_decoding_seed` so wrapped clients (fallback, budget) get it too.
        self.seed: int | None = None

    @abstractmethod
    def _chat_raw(
        self,
        messages: list[Message],
        temperature: float,
        json_schema: dict[str, Any] | None,
    ) -> tuple[str, int, int]:
        """Perform one provider call. Returns (text, prompt_tokens, completion_tokens)."""

    def ping(self) -> bool:
        """Return True if the provider is reachable and the model is available."""
        try:
            self.chat([{"role": "user", "content": "Reply with: ok"}], temperature=0.0)
            return True
        except LLMError:
            return False

    def chat(
        self,
        messages: list[Message],
        temperature: float = 0.2,
        json_schema: dict[str, Any] | None = None,
    ) -> str:
        """Send a chat request and return the assistant text, logging tokens + latency.

        Args:
            messages: OpenAI-style `[{"role": ..., "content": ...}]` list.
            temperature: sampling temperature.
            json_schema: if given, request JSON output constrained to this schema where
                the provider supports it (best effort; output is still validated later).
        """
        start = time.perf_counter()
        try:
            text, p_tok, c_tok = self._chat_raw(messages, temperature, json_schema)
        except Exception as exc:  # noqa: BLE001 - normalise every provider failure
            latency = time.perf_counter() - start
            self.usage.add(CallRecord(self.provider_name, self.model, 0, 0, latency, ok=False))
            logger.warning("%s call failed after %.2fs: %s", self.provider_name, latency, exc)
            if isinstance(exc, LLMError):
                raise
            raise LLMError(f"{self.provider_name} call failed: {exc}") from exc
        latency = time.perf_counter() - start
        self.usage.add(CallRecord(self.provider_name, self.model, p_tok, c_tok, latency, ok=True))
        logger.info(
            "%s/%s tokens=%d+%d latency=%.2fs",
            self.provider_name, self.model, p_tok, c_tok, latency,
        )
        return text

    def generate_json(
        self,
        prompt: str,
        model: type[T],
        system: str | None = None,
        temperature: float = 0.1,
    ) -> T:
        """Generate an instance of `model` from `prompt`, with validation, retry and repair.

        Each failed attempt appends the bad output and the exact parse/validation error
        to the conversation and asks the model to return corrected JSON only.

        Raises:
            StructuredOutputError: if no attempt produced valid JSON for `model`.
        """
        schema = model.model_json_schema()
        sys_msg = (system + "\n\n" if system else "") + (
            "Respond with a single JSON object only. No markdown, no commentary.\n"
            f"It must validate against this JSON schema:\n{_schema_hint(model)}"
        )
        messages: list[Message] = [
            {"role": "system", "content": sys_msg},
            {"role": "user", "content": prompt},
        ]
        errors: list[str] = []
        raw = ""
        for attempt in range(1, self.max_retries + 1):
            raw = self.chat(messages, temperature=temperature, json_schema=schema)
            candidate = extract_json_text(raw)
            try:
                return model.model_validate_json(candidate)
            except ValidationError as exc:
                err = f"Schema validation failed: {exc.errors(include_url=False)}"
            except ValueError as exc:
                err = f"Invalid JSON: {exc}"
            errors.append(err)
            logger.info("generate_json attempt %d/%d failed: %s", attempt, self.max_retries, err)
            messages = messages + [
                {"role": "assistant", "content": raw},
                {
                    "role": "user",
                    "content": (
                        f"Your previous reply was not valid. {err}\n"
                        "Return ONLY the corrected JSON object that satisfies the schema. "
                        "Do not include markdown fences or any other text."
                    ),
                },
            ]
        raise StructuredOutputError(
            f"Could not obtain valid {model.__name__} after {self.max_retries} attempts",
            last_raw=raw,
            errors=errors,
        )
