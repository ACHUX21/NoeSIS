"""Runtime configuration for the server, loaded from environment / .env.

The LLM configuration (provider, API key, default model, per-model reasoning)
is managed by the settings UI and persisted by `noesis.store.ConfigStore`.
The fields below only seed that store on first run.
"""

import os
from functools import lru_cache
from pathlib import Path

from pydantic_settings import BaseSettings, SettingsConfigDict
from pydantic import Field


class Settings(BaseSettings):
    """Server settings.

    Every field can be set with a NOESIS_-prefixed env var, e.g. NOESIS_PORT.
    """

    model_config = SettingsConfigDict(
        env_prefix="NOESIS_",
        env_file=".env",
        env_file_encoding="utf-8",
        extra="ignore",
    )

    host: str = "127.0.0.1"
    port: int = 8000

    # Override the directory that holds NoeSIS data (config, model catalog,
    # progress, profile, and research cache).
    data_dir: Path | None = None

    # First-run defaults for the LLM configuration.
    provider: str = "ollama"
    model: str | None = None
    api_key: str | None = None
    base_url: str | None = None

    # Research tools (Archivist). Firecrawl runs locally in Docker.
    firecrawl_url: str = "http://127.0.0.1:3002"
    firecrawl_api_key: str | None = None
    firecrawl_timeout: float = 90.0
    openalex_mailto: str | None = None
    fetch_allowlist: str | None = None
    # Archive labs: rootless is preferred. Rootful mode is only used after an
    # explicit per-launch acknowledgment, with no host mounts/socket and all
    # capabilities dropped. Set false to require rootless Docker.
    allow_rootful_labs: bool = True

    # Application-owned bounds shared by Main and every specialist in a turn.
    run_timeout: float = Field(default=180.0, gt=0, le=3600)
    request_limit: int = Field(default=24, ge=1, le=100)
    tool_call_limit: int = Field(default=24, ge=1, le=200)
    input_token_limit: int = Field(default=200000, ge=1)
    output_token_limit: int = Field(default=48000, ge=1)

    @property
    def config_dir(self) -> Path:
        if self.data_dir is not None:
            return Path(self.data_dir).expanduser()
        xdg = os.environ.get("XDG_CONFIG_HOME")
        base = Path(xdg).expanduser() if xdg else Path.home() / ".config"
        return base / "noesis"

    @property
    def config_path(self) -> Path:
        return self.config_dir / "config.json"

    @property
    def models_path(self) -> Path:
        return self.config_dir / "models.json"

    @property
    def progress_path(self) -> Path:
        return self.config_dir / "progress.jsonl"

    @property
    def profile_path(self) -> Path:
        return self.config_dir / "profile.json"

    @property
    def research_cache_path(self) -> Path:
        return self.config_dir / "cache" / "research"

    @property
    def learner_db_path(self) -> Path:
        return self.config_dir / "learners" / "learner_001" / "learner.db"


@lru_cache
def get_settings() -> Settings:
    return Settings()
