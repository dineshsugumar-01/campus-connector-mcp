"""Typed application configuration loaded from environment variables."""

from functools import lru_cache

from pydantic_settings import BaseSettings, SettingsConfigDict


class Settings(BaseSettings):
    model_config = SettingsConfigDict(
        env_file=".env",
        env_file_encoding="utf-8",
        extra="ignore",
    )

    app_name: str = "Campus Connector"
    app_env: str = "development"
    log_level: str = "INFO"

    # Primary DB is PostgreSQL; SQLite works out of the box for local testing.
    database_url: str = "sqlite:///./data/campus_connector.db"

    # Actor resolution for stdio MCP sessions (e.g., MCP Inspector).
    campus_user_email: str = "labadmin@campus.edu"
    campus_api_key: str = ""

    # Optional OpenAI-compatible LLM adapter (e.g., local Ollama Qwen2.5:7B).
    llm_enabled: bool = False
    llm_base_url: str = "http://localhost:11434/v1"
    llm_model: str = "qwen2.5:7b"
    llm_api_key: str = "ollama"
    llm_timeout_seconds: float = 30.0

    # Server settings.
    api_host: str = "0.0.0.0"
    api_port: int = 8000
    mcp_transport: str = "stdio"
    mcp_host: str = "127.0.0.1"
    mcp_port: int = 8001

    # Campus Problem Intelligence threshold.
    pattern_min_count: int = 2


@lru_cache(maxsize=1)
def get_settings() -> Settings:
    """Return cached settings instance."""
    return Settings()
