from functools import lru_cache
from typing import Literal

from pydantic import Field, model_validator
from pydantic_settings import BaseSettings, SettingsConfigDict


class Settings(BaseSettings):
    """Application settings with fail-fast startup validation."""

    model_config = SettingsConfigDict(
        env_file=".env",
        env_file_encoding="utf-8",
        extra="ignore",
        case_sensitive=False,
    )

    app_name: str = "smard-sql-agent"
    app_env: Literal["development", "staging", "production", "test"] = "development"
    log_level: Literal["DEBUG", "INFO", "WARNING", "ERROR"] = "INFO"
    log_format: Literal["json", "console"] = "json"

    # LLM configuration
    llm_provider: Literal["mock", "ollama", "openai"] = "mock"
    ollama_base_url: str = "http://ollama:11434"
    ollama_model: str = "qwen2.5-coder:7b"
    openai_base_url: str = "https://api.openai.com/v1"
    openai_api_key: str = ""
    openai_model: str = "gpt-4o-mini"

    # Database DSNs (least-privilege separation matching Project 1)
    analytics_database_url: str = (
        "postgresql+psycopg://smard_ro:smard_ro_password@localhost:5432/smard_elt"
    )
    ops_database_url: str = (
        "postgresql+psycopg://agent_ops_app:agent_ops_password@localhost:5432/smard_elt"
    )
    admin_database_url: str = (
        "postgresql+psycopg://smard_app:smard_dev_password@localhost:5432/smard_elt"
    )

    # SQL guardrail & sandbox limits
    sql_max_rows: int = Field(default=200, ge=1, le=1000)
    sql_timeout_ms: int = Field(default=5000, ge=500, le=30000)
    agent_max_retries: int = Field(default=2, ge=0, le=5)

    # Optional self-hosted Langfuse observability
    langfuse_enabled: bool = False
    langfuse_host: str = "http://langfuse:3000"
    langfuse_public_key: str = ""
    langfuse_secret_key: str = ""

    # CORS
    cors_origins: list[str] = Field(default_factory=lambda: ["http://localhost:5173"])

    @model_validator(mode="after")
    def validate_provider_credentials(self) -> "Settings":
        if self.llm_provider == "openai" and not self.openai_api_key.strip():
            raise ValueError("OPENAI_API_KEY must be set when LLM_PROVIDER='openai'.")
        if self.langfuse_enabled and (
            not self.langfuse_public_key.strip() or not self.langfuse_secret_key.strip()
        ):
            raise ValueError(
                "LANGFUSE_PUBLIC_KEY and LANGFUSE_SECRET_KEY must be set "
                "when LANGFUSE_ENABLED=true."
            )
        return self


@lru_cache(maxsize=1)
def get_settings() -> Settings:
    """Cached application settings singleton."""
    return Settings()
