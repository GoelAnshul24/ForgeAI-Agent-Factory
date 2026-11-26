"""JSON extraction, retry/repair and provider fallback, all without network."""

from __future__ import annotations

import pytest
from pydantic import BaseModel, Field

from forgeai.config import Settings
from forgeai.llm.base import LLMError, StructuredOutputError, extract_json_text
from forgeai.llm.factory import FallbackClient, get_llm
from forgeai.llm.ollama_client import OllamaClient


class Item(BaseModel):
    name: str = Field(min_length=1)
    qty: int = Field(ge=0)


@pytest.mark.parametrize(
    "raw, expected",
    [
        ('{"a": 1}', '{"a": 1}'),
        ('```json\n{"a": 1}\n```', '{"a": 1}'),
        ('```\n{"a": 1}\n```', '{"a": 1}'),
        ('Sure! Here it is: {"a": {"b": 2}} Hope that helps.', '{"a": {"b": 2}}'),
        ('<think>hmm {"x":0}</think>{"a": 1}', '{"a": 1}'),
        ("[1, 2, 3] trailing", "[1, 2, 3]"),
        ("no json here", "no json here"),
    ],
)
def test_extract_json_text(raw: str, expected: str) -> None:
    assert extract_json_text(raw) == expected


def test_generate_json_first_try(scripted) -> None:
    llm = scripted(['```json\n{"name": "bolt", "qty": 4}\n```'])
    assert llm.generate_json("give item", Item) == Item(name="bolt", qty=4)
    assert len(llm.requests) == 1


def test_generate_json_repairs_invalid_json(scripted) -> None:
    llm = scripted(['{"name": "bolt", "qty": 4', '{"name": "bolt", "qty": 4}'])
    assert llm.generate_json("give item", Item).qty == 4
    assert len(llm.requests) == 2
    repair_turn = llm.requests[1][-1]["content"]
    assert "Invalid JSON" in repair_turn
    assert llm.requests[1][-2]["role"] == "assistant"


def test_generate_json_repairs_schema_violation(scripted) -> None:
    llm = scripted(['{"name": "bolt", "qty": -1}', '{"name": "bolt", "qty": 1}'])
    assert llm.generate_json("give item", Item).qty == 1
    assert "Schema validation failed" in llm.requests[1][-1]["content"]


def test_generate_json_gives_up_after_max_retries(scripted) -> None:
    llm = scripted(["nope", "still nope", "never"], max_retries=3)
    with pytest.raises(StructuredOutputError) as info:
        llm.generate_json("give item", Item)
    assert len(info.value.errors) == 3
    assert info.value.last_raw == "never"


def test_system_prompt_contains_schema(scripted) -> None:
    llm = scripted(['{"name": "a", "qty": 0}'])
    llm.generate_json("p", Item, system="You are careful.")
    sys_msg = llm.requests[0][0]
    assert sys_msg["role"] == "system"
    assert sys_msg["content"].startswith("You are careful.")
    assert '"qty"' in sys_msg["content"]


def test_usage_tracking(scripted) -> None:
    llm = scripted(["hi", LLMError("boom")])
    llm.chat([{"role": "user", "content": "x"}])
    with pytest.raises(LLMError):
        llm.chat([{"role": "user", "content": "x"}])
    s = llm.usage.summary()
    assert s["calls"] == 2 and s["failed_calls"] == 1 and s["total_tokens"] == 15


def test_non_llm_errors_are_wrapped(scripted) -> None:
    llm = scripted([ValueError("weird")])
    with pytest.raises(LLMError):
        llm.chat([{"role": "user", "content": "x"}])


def test_fallback_client_switches_and_sticks(scripted) -> None:
    primary = scripted([LLMError("cloud down")])
    fallback = scripted(["from fallback", "again"])
    client = FallbackClient(primary, fallback)
    assert client.chat([{"role": "user", "content": "x"}]) == "from fallback"
    assert client.chat([{"role": "user", "content": "x"}]) == "again"
    assert len(primary.requests) == 1  # primary not retried after first failure


def test_factory_defaults_to_ollama() -> None:
    assert isinstance(get_llm(Settings(_env_file=None)), OllamaClient)


def test_factory_cloud_without_key_falls_back() -> None:
    s = Settings(_env_file=None, llm_provider="cloud", cloud_api_key="")
    assert isinstance(get_llm(s), OllamaClient)


def test_factory_cloud_without_key_no_fallback_raises() -> None:
    s = Settings(_env_file=None, llm_provider="cloud", cloud_api_key="", llm_fallback_to_ollama=False)
    with pytest.raises(LLMError):
        get_llm(s)


def test_factory_cloud_with_key_wraps_in_fallback() -> None:
    s = Settings(_env_file=None, llm_provider="cloud", cloud_api_key="test-key")
    assert isinstance(get_llm(s), FallbackClient)
