"""Application settings loaded from environment variables / `.env`."""

from __future__ import annotations

from functools import lru_cache
from pathlib import Path
from typing import Literal

from pydantic import Field
from pydantic_settings import BaseSettings, SettingsConfigDict

PROJECT_ROOT: Path = Path(__file__).resolve().parent.parent


class Settings(BaseSettings):
    """All runtime configuration for ForgeAI. Values come from env vars prefixed `FORGEAI_`."""

    model_config = SettingsConfigDict(
        env_file=PROJECT_ROOT / ".env",
        env_file_encoding="utf-8",
        env_prefix="FORGEAI_",
        extra="ignore",
    )

    # Provider selection
    llm_provider: Literal["ollama", "cloud"] = "ollama"
    llm_fallback_to_ollama: bool = True

    # Ollama (local, default)
    ollama_base_url: str = "http://localhost:11434"
    ollama_model: str = "qwen2.5:3b"

    # Optional OpenAI-compatible cloud provider
    cloud_base_url: str = "https://api.openai.com/v1"
    cloud_api_key: str = ""
    cloud_model: str = "gpt-4o-mini"

    # Call behaviour
    llm_timeout_seconds: float = Field(default=120.0, gt=0)
    llm_max_retries: int = Field(default=3, ge=1, le=10)
    llm_default_temperature: float = Field(default=0.2, ge=0.0, le=2.0)

    # Storage
    runs_dir: Path = PROJECT_ROOT / "runs"
    db_path: Path = PROJECT_ROOT / "runs" / "forgeai.sqlite3"

    # Embeddings (used from Step 2)
    embedding_model: str = "sentence-transformers/all-MiniLM-L6-v2"


@lru_cache(maxsize=1)
def get_settings() -> Settings:
    """Return the process-wide cached settings instance."""
    return Settings()
