"""Execution budget for a factory run, enforced in code on every LLM call.

Limits (0 disables one): maximum LLM calls, maximum wall time, and maximum tokens. The token
limit is enforced only while the provider reports token usage: a provider that returns no
counts cannot be budgeted honestly, so the limit is then reported as "not enforced" instead of
being estimated. The optimizer's iteration cap is part of the same configuration (recorded in
`budget.json`) but is enforced by the optimizer loop itself.
"""

from __future__ import annotations

import time
from typing import Any

from forgeai.llm.base import LLMClient, LLMError, Message, UsageTracker


class BudgetExceeded(LLMError):
    """Raised instead of calling the model once the run's budget is spent.

    It subclasses `LLMError`, so every stage degrades the same way it does when the model is
    unreachable (recorded fallbacks); the pipeline then stops cleanly between stages.
    """


class _Clock:
    """Shared start time (so wrappers that share a budget share its wall-time limit)."""

    def __init__(self) -> None:
        self.started = time.monotonic()


class BudgetedClient(LLMClient):
    """Wraps an LLM client and refuses calls beyond `max_calls`, `max_seconds` or `max_tokens`.

    `share(other)` wraps a second client (e.g. a separately configured judge model) so that its
    calls count against the SAME budget: usage tracker, clock and limits are shared.
    """

    def __init__(self, inner: LLMClient, max_calls: int = 0, max_seconds: float = 0.0,
                 max_tokens: int = 0, *, _usage: UsageTracker | None = None,
                 _clock: _Clock | None = None) -> None:
        """`0` disables a limit."""
        super().__init__(model=inner.model, timeout_s=inner.timeout_s, max_retries=inner.max_retries)
        self.inner = inner
        self.provider_name = inner.provider_name
        self.max_calls = max_calls
        self.max_seconds = max_seconds
        self.max_tokens = max_tokens
        if _usage is not None:
            self.usage = _usage
        self._clock = _clock or _Clock()
        self.reason: str | None = None

    def share(self, other: LLMClient) -> "BudgetedClient":
        """A budgeted wrapper around `other` that draws from this same budget."""
        if other is self or other is self.inner:
            return self
        return BudgetedClient(other, self.max_calls, self.max_seconds, self.max_tokens,
                              _usage=self.usage, _clock=self._clock)

    @property
    def started(self) -> float:
        """Monotonic start time of the budget."""
        return self._clock.started

    @property
    def calls_made(self) -> int:
        """Calls attempted through this budget (all sharing wrappers)."""
        return len(self.usage.calls)

    @property
    def elapsed(self) -> float:
        """Seconds since the budget started."""
        return time.monotonic() - self.started

    @property
    def tokens_reported(self) -> bool:
        """True once the provider has reported token counts for at least one successful call."""
        return any(c.ok and (c.prompt_tokens or c.completion_tokens) for c in self.usage.calls)

    @property
    def exhausted(self) -> bool:
        """True once any enforced limit is reached (reason in `self.reason`)."""
        if self.max_calls and self.calls_made >= self.max_calls:
            self.reason = f"LLM call budget reached ({self.max_calls} calls)"
        elif self.max_seconds and self.elapsed >= self.max_seconds:
            self.reason = f"wall-time budget reached ({self.max_seconds / 60:.0f} min)"
        elif self.max_tokens and self.tokens_reported and \
                self.usage.total_tokens >= self.max_tokens:
            self.reason = f"token budget reached ({self.max_tokens} tokens)"
        return self.reason is not None

    def remaining_calls(self) -> int | None:
        """Calls left under `max_calls` (None when unlimited)."""
        return None if not self.max_calls else max(0, self.max_calls - self.calls_made)

    def summary(self) -> dict[str, Any]:
        """Budget configuration and usage for status, logs and `budget.json`."""
        u = self.usage.summary()
        return {"calls": self.calls_made, "max_calls": self.max_calls,
                "elapsed_s": round(self.elapsed, 1), "max_seconds": self.max_seconds,
                "max_tokens": self.max_tokens,
                "token_limit_enforced": bool(self.max_tokens) and self.tokens_reported,
                "tokens_reported": self.tokens_reported,
                "exhausted": self.exhausted, "reason": self.reason,
                "tokens": u["total_tokens"], "prompt_tokens": u["prompt_tokens"],
                "completion_tokens": u["completion_tokens"], "failed_calls": u["failed_calls"],
                "llm_latency_s": u["total_latency_s"]}

    def _chat_raw(self, messages: list[Message], temperature: float,
                  json_schema: dict[str, Any] | None) -> tuple[str, int, int]:
        if self.exhausted:
            raise BudgetExceeded(self.reason or "budget exhausted")
        return self.inner._chat_raw(messages, temperature, json_schema)


def usage_window(usage: UsageTracker, start: int) -> dict[str, Any]:
    """Usage of the calls recorded since index `start` (per-stage accounting)."""
    calls = usage.calls[start:]
    return {"llm_calls": len(calls), "failed_calls": sum(1 for c in calls if not c.ok),
            "prompt_tokens": sum(c.prompt_tokens for c in calls),
            "completion_tokens": sum(c.completion_tokens for c in calls),
            "llm_latency_s": round(sum(c.latency_s for c in calls), 3)}
