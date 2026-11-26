"""LLM provider layer: one interface, local Ollama by default, optional cloud with fallback."""

from forgeai.llm.base import LLMClient, LLMError, StructuredOutputError, extract_json_text
from forgeai.llm.factory import get_llm

__all__ = ["LLMClient", "LLMError", "StructuredOutputError", "extract_json_text", "get_llm"]
