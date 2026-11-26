"""Shared test fixtures: a scripted fake LLM (no network)."""

from __future__ import annotations

from typing import Any

import pytest

from forgeai.llm.base import LLMClient, LLMError, Message


class ScriptedLLM(LLMClient):
    """Fake LLM that returns pre-scripted replies in order and records every request."""

    provider_name = "scripted"

    def __init__(self, replies: list[str | Exception], max_retries: int = 3) -> None:
        """`replies` are returned one per call; Exceptions in the list are raised instead."""
        super().__init__(model="fake", timeout_s=1.0, max_retries=max_retries)
        self.replies = list(replies)
        self.requests: list[list[Message]] = []

    def _chat_raw(
        self, messages: list[Message], temperature: float, json_schema: dict[str, Any] | None
    ) -> tuple[str, int, int]:
        self.requests.append(list(messages))
        if not self.replies:
            raise LLMError("no scripted replies left")
        reply = self.replies.pop(0)
        if isinstance(reply, Exception):
            raise reply
        return reply, 10, 5


@pytest.fixture
def scripted() -> type[ScriptedLLM]:
    """Return the ScriptedLLM class for building fakes inside tests."""
    return ScriptedLLM
