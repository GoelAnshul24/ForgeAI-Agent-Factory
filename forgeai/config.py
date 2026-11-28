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

    # Intake & groundability guard
    groundability_policy: Literal["block", "downgrade_to_refuse", "warn"] = "downgrade_to_refuse"
    groundability_supported_min: float = Field(default=0.45, ge=0, le=1)
    groundability_partial_min: float = Field(default=0.30, ge=0, le=1)
    groundability_top_k: int = Field(default=5, ge=1, le=20)

    # Judge
    judge_provider: Literal["ollama", "cloud", "same"] = Field(
        default="same", description="'same' = the agent's LLM client")
    judge_model: str = Field(default="", description="e.g. a different Ollama model to reduce "
                                                     "self-preference; empty = agent model")
    judge_pass_threshold: float = Field(default=0.6, ge=0, le=1)
    judge_votes: int = Field(default=3, ge=1, le=7, description="LLM runs per gray-zone criterion")

    # Reproducible evaluation (optimizer comparisons must not be decided by sampling noise)
    eval_temperature: float | None = Field(
        default=0.0, ge=0.0, le=2.0,
        description="Agent temperature during eval runs (None = the config's own temperature)")
    eval_seed: int | None = Field(default=7, description="Sampling seed for eval runs (None = off)")
    optimizer_recheck: bool = Field(
        default=True, description="Re-run every case whose verdict flipped, with both configs, "
                                  "and count only flips that reproduce")

    # Tools
    tool_timezone: str = Field(default="UTC", description="Default IANA zone for current_date")

    # Document processing & retrieval
    embedding_model: str = "sentence-transformers/all-MiniLM-L6-v2"
    chroma_dir: Path = PROJECT_ROOT / "runs" / "chroma"
    max_file_mb: float = Field(default=50.0, gt=0, description="Larger files are skipped")
    max_pdf_pages: int = Field(default=2000, ge=1, description="PDF pages beyond this are ignored")
    csv_rows_per_group: int = Field(default=20, ge=1, description="CSV rows per text document")
    summary_max_files: int = Field(default=30, ge=0, description="Files given an LLM topic summary")
    summary_sample_chunks: int = Field(default=4, ge=1, le=20)

    # Pipeline safety budget (0 = unlimited)
    budget_max_llm_calls: int = Field(default=600, ge=0)
    budget_max_minutes: float = Field(default=180.0, ge=0)
    budget_max_tokens: int = Field(default=0, ge=0, description="0 = no token limit")

    # API
    api_max_upload_mb: float = Field(default=20.0, gt=0)
    api_max_files: int = Field(default=50, ge=1)

    # Public showcase (read-only web UI: committed demo artifacts only, no factory runs, no
    # live chat, no model required). Default False = the full local application.
    showcase_mode: bool = Field(default=False, description="FORGEAI_SHOWCASE_MODE")
    api_cors_origins: list[str] = Field(default_factory=lambda: ["*"])


@lru_cache(maxsize=1)
def get_settings() -> Settings:
    """Return the process-wide cached settings instance."""
    return Settings()
