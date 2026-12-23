import pytest
from pydantic_ai.models.test import TestModel

from noesis.agent import NoesisConfigError, build_team_for, model_settings_for
from noesis.agents import NoesisTeam
from noesis.providers import ProviderConfig
from noesis.store import AppConfig, ModelConfig


def test_build_team_requires_a_model():
    with pytest.raises(NoesisConfigError, match="No model is selected"):
        build_team_for(AppConfig())


def test_build_team_for_builds_all_four_agents():
    config = AppConfig(
        default_model="qwen3:32b",
        providers={
            "ollama": ProviderConfig(
                api_key="key", base_url="http://localhost:11434"
            )
        },
    )
    team = build_team_for(config)
    assert isinstance(team, NoesisTeam)
    assert team.main is not team.mentor
    assert team.main is not team.examiner
    assert team.main is not team.archivist


def test_model_settings_carry_reasoning_effort():
    config = AppConfig(
        default_model="qwen3:32b",
        models={"qwen3:32b": ModelConfig(reasoning_effort="high")},
    )
    assert model_settings_for(config, "qwen3:32b") == {"openai_reasoning_effort": "high"}


def test_no_override_means_no_model_settings():
    config = AppConfig(default_model="qwen3:32b")
    assert model_settings_for(config, "qwen3:32b") is None
