"""Verify the ForgeAI environment: config, provider reachability, chat, structured JSON.

Usage:
    .venv\\Scripts\\python scripts/check_setup.py
Exit code 0 when every check passes, 1 otherwise.
"""

from __future__ import annotations

import sys
from pathlib import Path
from typing import Callable

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))

from pydantic import BaseModel, Field  # noqa: E402

from forgeai.config import get_settings  # noqa: E402
from forgeai.llm import LLMClient, LLMError, get_llm  # noqa: E402
from forgeai.llm.factory import FallbackClient  # noqa: E402
from forgeai.llm.ollama_client import OllamaClient  # noqa: E402


class _Capital(BaseModel):
    """Tiny model used to test a generate_json round trip."""

    country: str = Field(min_length=2)
    capital: str = Field(min_length=2)


def _check(name: str, fn: Callable[[], str]) -> bool:
    try:
        detail = fn()
        print(f"[PASS] {name}: {detail}")
        return True
    except Exception as exc:  # noqa: BLE001 - report any failure clearly
        print(f"[FAIL] {name}: {type(exc).__name__}: {exc}")
        return False


def main() -> int:
    """Run all checks and print a PASS/FAIL line for each."""
    settings = get_settings()
    llm: LLMClient | None = None
    results: list[bool] = []

    def load_config() -> str:
        return (f"provider={settings.llm_provider} ollama_model={settings.ollama_model} "
                f"ollama_url={settings.ollama_base_url}")

    def build_client() -> str:
        nonlocal llm
        llm = get_llm(settings)
        return f"{type(llm).__name__} model={llm.model}"

    def ollama_model_present() -> str:
        base = llm.fallback if isinstance(llm, FallbackClient) else llm
        if not isinstance(base, OllamaClient):
            return "skipped (cloud provider without Ollama fallback)"
        try:
            present = base.has_model()
        except LLMError as exc:
            raise RuntimeError(
                f"{exc}. Install Ollama from https://ollama.com/download and make sure "
                "it is running (tray app, or `ollama serve`)."
            ) from exc
        if not present:
            raise RuntimeError(
                f"model '{base.model}' not pulled. Run: ollama pull {base.model}"
            )
        return f"'{base.model}' is available"

    def chat_roundtrip() -> str:
        text = llm.chat([{"role": "user", "content": "Reply with exactly the word: pong"}],
                        temperature=0.0)
        if not text.strip():
            raise RuntimeError("empty reply")
        return f"reply={text.strip()[:60]!r}"

    def json_roundtrip() -> str:
        obj = llm.generate_json("What is the capital of France?", _Capital)
        if "paris" not in obj.capital.lower():
            raise RuntimeError(f"valid JSON but unexpected answer: {obj!r}")
        return f"{obj.model_dump()}"

    results.append(_check("load config", load_config))
    built = _check("build LLM client", build_client)
    results.append(built)
    if built:
        for name, fn in [
            ("ollama model pulled", ollama_model_present),
            ("chat round trip", chat_roundtrip),
            ("generate_json round trip", json_roundtrip),
        ]:
            ok = _check(name, fn)
            results.append(ok)
            if not ok and name == "ollama model pulled":
                break
        print(f"usage: {llm.usage.summary()}")

    passed = all(results)
    print("\nOVERALL:", "PASS" if passed else "FAIL")
    return 0 if passed else 1


if __name__ == "__main__":
    raise SystemExit(main())
