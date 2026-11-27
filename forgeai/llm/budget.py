"""Global safety budget for a factory run: max LLM calls and max wall time."""

from __future__ import annotations

import time
from typing import Any

from forgeai.llm.base import LLMClient, LLMError, Message


class BudgetExceeded(LLMError):
    """Raised instead of calling the model once the run's budget is spent.

    It subclasses `LLMError`, so every stage degrades the same way it does when the model is
    unreachable (recorded fallbacks); the pipeline then stops cleanly between stages.
    """


class BudgetedClient(LLMClient):
    """Wraps an LLM client and refuses calls beyond `max_calls` or after `max_seconds`."""

    def __init__(self, inner: LLMClient, max_calls: int = 0, max_seconds: float = 0.0) -> None:
        """`0` disables a limit."""
        super().__init__(model=inner.model, timeout_s=inner.timeout_s, max_retries=inner.max_retries)
        self.inner = inner
        self.provider_name = inner.provider_name
        self.max_calls = max_calls
        self.max_seconds = max_seconds
        self.started = time.monotonic()
        self.reason: str | None = None

    @property
    def calls_made(self) -> int:
        """Calls attempted through this client."""
        return len(self.usage.calls)

    @property
    def elapsed(self) -> float:
        """Seconds since the budget started."""
        return time.monotonic() - self.started

    @property
    def exhausted(self) -> bool:
        """True once either limit is reached (reason in `self.reason`)."""
        if self.max_calls and self.calls_made >= self.max_calls:
            self.reason = f"LLM call budget reached ({self.max_calls} calls)"
        elif self.max_seconds and self.elapsed >= self.max_seconds:
            self.reason = f"wall-time budget reached ({self.max_seconds / 60:.0f} min)"
        return self.reason is not None

    def summary(self) -> dict[str, Any]:
        """Budget usage for status/logs."""
        return {"calls": self.calls_made, "max_calls": self.max_calls,
                "elapsed_s": round(self.elapsed, 1), "max_seconds": self.max_seconds,
                "exhausted": self.exhausted, "reason": self.reason,
                "tokens": self.usage.total_tokens}

    def _chat_raw(self, messages: list[Message], temperature: float,
                  json_schema: dict[str, Any] | None) -> tuple[str, int, int]:
        if self.exhausted:
            raise BudgetExceeded(self.reason or "budget exhausted")
        return self.inner._chat_raw(messages, temperature, json_schema)
