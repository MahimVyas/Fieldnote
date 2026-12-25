"""Environment-driven configuration for Fieldnote backend."""

from __future__ import annotations

from pathlib import Path
from pydantic_settings import BaseSettings, SettingsConfigDict


class Settings(BaseSettings):
    model_config = SettingsConfigDict(
        env_file=".env",
        env_file_encoding="utf-8",
        extra="ignore",
    )

    # Server
    host: str = "0.0.0.0"
    port: int = 8000
    cors_origins: str = "http://localhost:5173,http://127.0.0.1:5173"
    environment: str = "development"

    # Storage
    database_path: str = "./data/fieldnote.db"
    documents_path: str = "./documents"

    # LLM providers (auto-selected in priority order)
    openrouter_api_key: str = ""
    openrouter_model: str = "openai/gpt-4o-mini"
    openai_api_key: str = ""
    openai_model: str = "gpt-4o-mini"
    anthropic_api_key: str = ""
    anthropic_model: str = "claude-3-5-sonnet-latest"
    google_api_key: str = ""
    gemini_model: str = "gemini-2.0-flash"
    ollama_base_url: str = ""
    ollama_model: str = "llama3.2"

    # Optional search enhancers
    tavily_api_key: str = ""
    searxng_url: str = ""

    # Limits & timeouts
    max_question_length: int = 1000
    max_upload_bytes: int = 15 * 1024 * 1024  # 15 MB
    max_saved_runs: int = 300
    rate_limit_per_minute: int = 30
    http_timeout_seconds: float = 12.0
    pdf_max_bytes: int = 12 * 1024 * 1024  # 12 MB
    pdf_max_pages: int = 6

    @property
    def cors_origin_list(self) -> list[str]:
        origins = [o.strip() for o in self.cors_origins.split(",") if o.strip()]
        return origins or ["*"]

    @property
    def db_file(self) -> Path:
        return Path(self.database_path).resolve()

    @property
    def docs_dir(self) -> Path:
        return Path(self.documents_path).resolve()


settings = Settings()
