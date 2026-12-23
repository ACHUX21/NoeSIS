"""Tests for OpenAI-compatible providers and per-agent model routing."""

import httpx
import pytest
from fastapi.testclient import TestClient
from pydantic_ai.models.test import TestModel

from noesis.agent import build_team_for
from noesis.config import Settings
from noesis.providers import (
    ProviderConfig,
    ProviderError,
    get_provider,
    list_providers,
)
from noesis.providers.openai_compat import parse_openai_model
from noesis.store import AppConfig
from noesis.web import create_app


def test_all_providers_are_registered():
    ids = [meta.id for meta in list_providers()]
    assert ids == ["ollama", "openai", "openai_compat", "openrouter"]


def test_openai_compat_local_no_key_validation():
    compat = get_provider("openai_compat")
    compat.validate(ProviderConfig(base_url="http://localhost:1234/v1"))
    compat.validate(ProviderConfig(base_url="http://127.0.0.1:8080/v1"))
    compat.validate(ProviderConfig(base_url="https://api.example.com/v1"))

    openai = get_provider("openai")
    with pytest.raises(ProviderError, match="API key"):
        openai.validate(ProviderConfig())
    openai.validate(ProviderConfig(api_key="sk-test"))

    openrouter = get_provider("openrouter")
    with pytest.raises(ProviderError, match="API key"):
        openrouter.validate(ProviderConfig())


def test_parse_openai_model_filters_non_chat_and_detects_reasoning():
    embed = parse_openai_model({"id": "text-embedding-3-large", "owned_by": "openai"})
    assert embed.chat is False
    assert embed.supports_tools is False

    reasoner = parse_openai_model({"id": "o3-mini", "owned_by": "openai"})
    assert reasoner.chat is True
    assert reasoner.supports_thinking is True
    assert reasoner.reasoning_efforts == ["low", "medium", "high"]
    assert reasoner.context_length == 200000

    routed = parse_openai_model({
        "id": "anthropic/claude-sonnet-4",
        "name": "Claude Sonnet 4",
        "context_length": 200000,
        "supported_parameters": ["tools", "reasoning"],
        "architecture": {"input_modalities": ["text", "image"]},
    })
    assert routed.chat is True
    assert routed.supports_tools is True
    assert routed.supports_thinking is True
    assert routed.inputs == ["text", "image"]
    assert routed.context_length == 200000


@pytest.mark.anyio
async def test_openai_compat_list_models(monkeypatch):
    def handler(request: httpx.Request) -> httpx.Response:
        assert request.url.path == "/v1/models"
        assert request.headers.get("Authorization") == "Bearer sk-demo"
        return httpx.Response(200, json={
            "data": [
                {"id": "text-embedding-3-small"},
                {"id": "gpt-4o", "owned_by": "openai"},
                {"id": "gpt-4.1-mini", "owned_by": "openai"},
            ]
        })

    provider = get_provider("openai")
    orig = provider._make_client
    monkeypatch.setattr(
        provider,
        "_make_client",
        lambda: httpx.AsyncClient(transport=httpx.MockTransport(handler)),
    )
    try:
        models = await provider.list_models(ProviderConfig(api_key="sk-demo"))
    finally:
        monkeypatch.setattr(provider, "_make_client", orig)

    assert [m.id for m in models] == ["gpt-4.1-mini", "gpt-4o", "text-embedding-3-small"]
    assert models[-1].chat is False


def test_per_agent_model_routing_persists_and_validates(tmp_path):
    with TestClient(create_app(Settings(data_dir=tmp_path))) as client:
        bad = client.put("/api/settings", json={"agent_models": {"wizard": "gpt-4o"}})
        assert bad.status_code == 400

        res = client.put("/api/settings", json={
            "provider": "openai",
            "api_key": "sk-test",
            "default_model": "gpt-4.1-mini",
            "agent_models": {
                "mentor": "gpt-4.1",
                "examiner": "o3-mini",
                "archivist": "   ",
            },
        })
        assert res.status_code == 200
        assert res.json()["settings"]["agent_models"] == {
            "mentor": "gpt-4.1",
            "examiner": "o3-mini",
        }


def test_build_team_for_routes_distinct_models_per_agent(monkeypatch):
    created = {}
    provider = get_provider("openai")

    def fake_build_model(config, model_id):
        created[model_id] = TestModel(custom_output_text=f"from:{model_id}")
        return created[model_id]

    monkeypatch.setattr(provider, "build_model", fake_build_model)
    cfg = AppConfig(
        provider="openai",
        default_model="fast-model",
        agent_models={"mentor": "deep-model", "examiner": "audit-model"},
    )
    team = build_team_for(cfg)
    assert team.main.model is created["fast-model"]
    assert team.archivist.model is created["fast-model"]
    assert team.mentor.model is created["deep-model"]
    assert team.examiner.model is created["audit-model"]
