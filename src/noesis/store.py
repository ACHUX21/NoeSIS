"""Persistence for the LLM configuration and the model catalog cache."""

import os
from datetime import UTC, datetime
from pathlib import Path
from typing import Any

from pydantic import BaseModel, Field, ValidationError

from .config import Settings
from .providers import ModelInfo, ProviderConfig


class ModelConfig(BaseModel):
    """Settings that apply to one model."""

    reasoning_effort: str | None = None


class AppConfig(BaseModel):
    """The LLM configuration managed from the web UI."""

    provider: str = "ollama"
    default_model: str | None = None
    providers: dict[str, ProviderConfig] = Field(default_factory=dict)
    models: dict[str, ModelConfig] = Field(default_factory=dict)
    tools: dict[str, bool] = Field(default_factory=dict)
    agent_models: dict[str, str] = Field(default_factory=dict)

    def provider_config(self, provider_id: str | None = None) -> ProviderConfig:
        return self.providers.get(provider_id or self.provider) or ProviderConfig()


class ModelCatalog(BaseModel):
    provider: str
    updated_at: datetime
    models: list[ModelInfo]


def seed_from_settings(settings: Settings) -> AppConfig:
    """First-run config from NOESIS_* env vars, if any were provided."""
    providers: dict[str, ProviderConfig] = {}
    if settings.api_key or settings.base_url:
        providers[settings.provider] = ProviderConfig(
            api_key=settings.api_key,
            base_url=settings.base_url,
        )
    return AppConfig(
        provider=settings.provider,
        default_model=settings.model,
        providers=providers,
    )


def public_settings(config: AppConfig) -> dict[str, Any]:
    """Serializable settings without secrets."""
    return {
        "provider": config.provider,
        "default_model": config.default_model,
        "providers": {
            provider_id: {
                "base_url": provider.base_url,
                "has_api_key": bool(provider.api_key),
            }
            for provider_id, provider in config.providers.items()
        },
        "models": {
            model_id: model.model_dump()
            for model_id, model in config.models.items()
            if model.reasoning_effort
        },
        "agent_models": dict(config.agent_models),
    }


class ConfigStore:
    """Loads/saves `config.json` and the model catalog cache."""

    def __init__(
        self,
        config_path: Path,
        models_path: Path,
        seed: AppConfig | None = None,
    ) -> None:
        self.config_path = config_path
        self.models_path = models_path
        self.seed = seed or AppConfig()

    # -- LLM configuration -------------------------------------------------

    def load(self) -> AppConfig:
        if not self.config_path.exists():
            config = self.seed.model_copy(deep=True)
            self.save(config)
            return config

        try:
            return AppConfig.model_validate_json(self.config_path.read_text("utf-8"))
        except (ValidationError, ValueError):
            # Never block startup on a corrupt file; keep it for inspection.
            self.config_path.replace(self.config_path.with_suffix(".invalid.json"))
            return self.seed.model_copy(deep=True)

    def save(self, config: AppConfig) -> None:
        self._write(self.config_path, config.model_dump_json(indent=2) + "\n")

    # -- model catalog cache ----------------------------------------------

    def load_catalog(self, provider_id: str) -> ModelCatalog | None:
        if not self.models_path.exists():
            return None
        try:
            catalog = ModelCatalog.model_validate_json(self.models_path.read_text("utf-8"))
        except (ValidationError, ValueError, OSError):
            return None
        return catalog if catalog.provider == provider_id else None

    def save_catalog(self, catalog: ModelCatalog) -> None:
        self._write(self.models_path, catalog.model_dump_json(indent=2) + "\n")

    def save_models(self, provider_id: str, models: list[ModelInfo]) -> ModelCatalog:
        catalog = ModelCatalog(
            provider=provider_id,
            updated_at=datetime.now(UTC),
            models=models,
        )
        self.save_catalog(catalog)
        return catalog

    # -- helpers -----------------------------------------------------------

    @staticmethod
    def _write(path: Path, text: str) -> None:
        path.parent.mkdir(parents=True, exist_ok=True)
        temp_path = path.with_name(f".{path.name}.tmp")
        temp_path.write_text(text, "utf-8")
        os.chmod(temp_path, 0o600)
        os.replace(temp_path, path)
