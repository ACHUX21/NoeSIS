"""Build the NoeSIS agent team from the current LLM configuration."""

from pydantic_ai.settings import ModelSettings

from .agents import (
    DELEGATION_TOOLS,
    DelegationSession,
    NoesisTeam,
    build_team,
    resolve_enabled_tools,
)
from .providers import get_provider
from .store import AppConfig, ModelConfig


class NoesisConfigError(RuntimeError):
    """The LLM configuration is incomplete."""


def reasoning_effort_for(config: AppConfig, model_id: str) -> str | None:
    override: ModelConfig | None = config.models.get(model_id)
    return override.reasoning_effort if override else None


def model_settings_for(config: AppConfig, model_id: str) -> ModelSettings | None:
    effort = reasoning_effort_for(config, model_id)
    if not effort:
        return None
    return ModelSettings(openai_reasoning_effort=effort)


def build_team_for(
    config: AppConfig,
    model_id: str | None = None,
    *,
    agent_sessions: list[DelegationSession] | None = None,
    hint_only: bool = False,
) -> NoesisTeam:
    """Build the Main/Mentor/Examiner/Archivist team for one request."""
    resolved_model = model_id or config.default_model
    if not resolved_model:
        raise NoesisConfigError(
            "No model is selected. Open Settings → LLM Provider to choose a model."
        )

    provider = get_provider(config.provider)
    provider_config = config.provider_config()
    model_cache: dict[str, object] = {}

    def load_model(target_model_id: str):
        if target_model_id not in model_cache:
            model_cache[target_model_id] = provider.build_model(provider_config, target_model_id)
        return model_cache[target_model_id]

    model = load_model(resolved_model)

    if hint_only and config.tools.get("mentor", True) is False:
        raise NoesisConfigError("Enable Mentor before requesting a paid live-CTF hint.")
    enabled = {"mentor"} if hint_only else resolve_enabled_tools(config.tools)
    if not any(name in enabled for name in DELEGATION_TOOLS):
        raise NoesisConfigError(
            "Enable at least one specialist in Settings → Agents."
        )

    agent_overrides = {}
    for agent_id, override_model_id in config.agent_models.items():
        if agent_id in {"main", "mentor", "examiner", "archivist"} and override_model_id:
            agent_overrides[agent_id] = (
                load_model(override_model_id),
                model_settings_for(config, override_model_id),
            )

    return build_team(
        model,
        model_settings_for(config, resolved_model),
        enabled_tools=enabled,
        agent_sessions=agent_sessions,
        agent_models=agent_overrides or None,
    )
