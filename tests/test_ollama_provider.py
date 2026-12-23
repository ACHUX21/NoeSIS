import asyncio
import json

import httpx
import pytest

from noesis.providers.base import ProviderConfig, ProviderError
from noesis.providers.ollama import (
    OllamaCloudProvider,
    parse_balance,
    parse_model,
    reasoning_efforts,
    reasoning_efforts_from_show,
)

TAG_VISION = {
    "name": "qwen3-vl:235b",
    "model": "qwen3-vl:235b",
    "modified_at": "2026-11-01T10:00:00Z",
    "size": 250_000_000_000,
    "details": {"family": "qwen3vl", "parameter_size": "235B", "quantization_level": "FP8"},
}
SHOW_VISION = {
    "details": TAG_VISION["details"],
    "capabilities": ["completion", "tools", "thinking", "vision"],
    "model_info": {"general.architecture": "qwen3vl", "qwen3vl.context_length": 262144},
    "thinking": {"values": ["low", "medium", "high"], "default": "medium"},
}

TAG_EMBED = {
    "name": "nomic-embed-text",
    "model": "nomic-embed-text",
    "size": 274_000_000,
    "details": {"family": "nomic-bert", "parameter_size": "137M"},
}
SHOW_EMBED = {
    "details": TAG_EMBED["details"],
    "capabilities": ["embedding"],
    "model_info": {"nomic-bert.context_length": 8192},
}

TAG_GPT_OSS = {
    "name": "gpt-oss:120b",
    "model": "gpt-oss:120b",
    "size": 65_000_000_000,
    "details": {"family": "gptoss", "parameter_size": "120B", "quantization_level": "MXFP4"},
}
SHOW_GPT_OSS = {
    "details": TAG_GPT_OSS["details"],
    "capabilities": ["completion", "tools", "thinking"],
    "model_info": {"gptoss.context_length": 131072},
    "thinking": {"values": ["low", "medium", "high"], "default": "medium"},
}

TAG_DEEPSEEK = {
    "name": "deepseek-v4.1-flash:1017",
    "model": "deepseek-v4.1-flash:1017",
    "size": 700_000_000_000,
    "details": {
        "family": "deepseek_v41",
        "parameter_size": "763205315794",
        "quantization_level": "FP8",
    },
}
SHOW_DEEPSEEK = {
    "details": TAG_DEEPSEEK["details"],
    "capabilities": ["completion", "thinking", "tools", "vision"],
    "model_info": {"deepseek_v41.context_length": 1048576},
    # Real payload: effort strings plus `false` to disable thinking.
    "thinking": {"values": [False, "low", "high", "max"], "default": "high"},
}

TAG_KIMI = {
    "name": "kimi-k2.6",
    "model": "kimi-k2.6",
    "size": 1_000_000_000_000,
    "details": {"family": "kimi-k2", "parameter_size": "1042000000000"},
}
SHOW_KIMI = {
    "details": TAG_KIMI["details"],
    "capabilities": ["vision", "thinking", "completion", "tools"],
    "thinking": {"values": [False, True], "default": True},
}


def test_parse_vision_thinking_model():
    model = parse_model(TAG_VISION, SHOW_VISION)
    assert model.id == "qwen3-vl:235b"
    assert model.inputs == ["text", "image"]
    assert model.supports_tools and model.supports_thinking
    assert model.context_length == 262144
    assert model.parameter_size == "235B"
    assert model.quantization == "FP8"
    assert model.chat is True
    assert model.reasoning_efforts == ["low", "medium", "high"]


def test_parse_embedding_model_is_not_chat():
    model = parse_model(TAG_EMBED, SHOW_EMBED)
    assert model.chat is False
    assert model.inputs == ["text"]
    assert model.supports_thinking is False
    assert model.reasoning_efforts == []


def test_parse_without_show_details():
    model = parse_model(TAG_EMBED, {})
    assert model.context_length is None
    assert model.chat is True  # unknown capabilities default to usable


def test_reasoning_efforts_are_read_from_show():
    deepseek = parse_model(TAG_DEEPSEEK, SHOW_DEEPSEEK)
    # The API's ladder wins: no `medium`, and `false` becomes Off.
    assert deepseek.reasoning_efforts == ["low", "high", "max", "none"]

    gpt_oss = parse_model(TAG_GPT_OSS, SHOW_GPT_OSS)
    assert gpt_oss.reasoning_efforts == ["low", "medium", "high"]

    kimi = parse_model(TAG_KIMI, SHOW_KIMI)
    # Boolean-only thinking models expose on/off, mapped to High/Off.
    assert kimi.reasoning_efforts == ["high", "none"]


def test_thinking_payload_normalization():
    assert reasoning_efforts_from_show({}) == []
    assert reasoning_efforts_from_show({"thinking": {"values": []}}) == []
    assert reasoning_efforts_from_show(
        {"thinking": {"values": ["HIGH", "low", "high", "off", None, 3]}}
    ) == ["low", "high", "none"]


def test_reasoning_efforts_fallback_without_show_metadata():
    # Older servers omit `thinking`; family heuristics still apply.
    assert reasoning_efforts("gpt-oss:120b") == ["low", "medium", "high"]
    assert reasoning_efforts("deepseek-v4.1-flash:1017") == [
        "low",
        "medium",
        "high",
        "max",
        "none",
    ]
    assert reasoning_efforts("qwen3:32b") == ["low", "medium", "high", "none"]

    model = parse_model(TAG_GPT_OSS, {"capabilities": ["completion", "tools", "thinking"]})
    assert model.reasoning_efforts == ["low", "medium", "high"]
    assert model.supports_thinking is True


def test_cloud_requires_api_key():
    provider = OllamaCloudProvider()
    with pytest.raises(ProviderError, match="API key"):
        provider.validate(ProviderConfig())


def test_local_endpoint_needs_no_key():
    provider = OllamaCloudProvider()
    provider.validate(ProviderConfig(base_url="http://localhost:11434"))


def _client_with(handler):
    return httpx.AsyncClient(transport=httpx.MockTransport(handler))


def test_list_models_enriches_tags(monkeypatch):
    shows = {"qwen3-vl:235b": SHOW_VISION, "nomic-embed-text": SHOW_EMBED}

    def handler(request: httpx.Request) -> httpx.Response:
        if request.url.path == "/api/tags":
            return httpx.Response(200, json={"models": [TAG_EMBED, TAG_VISION]})
        if request.url.path == "/api/show":
            name = json.loads(request.content)["model"]
            return httpx.Response(200, json=shows[name])
        return httpx.Response(404)

    provider = OllamaCloudProvider()
    monkeypatch.setattr(provider, "_make_client", lambda: _client_with(handler))

    models = asyncio.run(provider.list_models(ProviderConfig(api_key="k")))

    assert [model.id for model in models] == ["qwen3-vl:235b", "nomic-embed-text"]
    assert models[0].context_length == 262144
    assert models[0].inputs == ["text", "image"]
    assert models[1].chat is False


def test_show_failure_falls_back_to_tags(monkeypatch):
    def handler(request: httpx.Request) -> httpx.Response:
        if request.url.path == "/api/tags":
            return httpx.Response(200, json={"models": [TAG_GPT_OSS]})
        return httpx.Response(500)

    provider = OllamaCloudProvider()
    monkeypatch.setattr(provider, "_make_client", lambda: _client_with(handler))

    models = asyncio.run(provider.list_models(ProviderConfig(api_key="k")))
    assert models[0].id == "gpt-oss:120b"
    assert models[0].context_length is None
    assert models[0].supports_thinking is False


def test_rejected_key_has_friendly_error(monkeypatch):
    def handler(request: httpx.Request) -> httpx.Response:
        return httpx.Response(401, json={"error": "unauthorized"})

    provider = OllamaCloudProvider()
    monkeypatch.setattr(provider, "_make_client", lambda: _client_with(handler))

    with pytest.raises(ProviderError, match="rejected the API key"):
        asyncio.run(provider.list_models(ProviderConfig(api_key="bad")))


LEGACY_BALANCE = {
    "included": {
        "session": {"remaining_percent": 76.6, "resets_at": "2026-12-04T21:00:00Z"},
        "weekly": {"remaining_percent": 15.37, "resets_at": "2026-12-07T00:00:00Z"},
    },
    "purchased": {"balance_usd": 0},
}


def test_parse_legacy_balance():
    balance = parse_balance(LEGACY_BALANCE)

    assert balance is not None
    assert balance.plan == "legacy"
    assert [bar.id for bar in balance.bars] == ["session", "weekly"]
    assert balance.bars[0].remaining_percent == 76.6
    assert balance.bars[1].resets_at == "2026-12-07T00:00:00Z"
    assert balance.purchased_balance_usd == 0.0


def test_parse_credit_balance():
    balance = parse_balance(
        {
            "included": {
                "allowance_usd": 60,
                "balance_usd": 42.5,
                "period": {"until": "2026-12-31T00:00:00Z"},
            },
            "purchased": {"balance_usd": 10},
        }
    )

    assert balance is not None
    assert balance.plan == "credits"
    assert balance.bars[0].id == "included"
    assert round(balance.bars[0].remaining_percent, 1) == 70.8
    assert balance.bars[0].resets_at == "2026-12-31T00:00:00Z"
    assert balance.purchased_balance_usd == 10.0


def test_parse_unknown_balance_returns_none():
    assert parse_balance({}) is None
    assert parse_balance({"included": {}}) is None
    assert parse_balance(
        {"included": {"session": {"remaining_percent": "bad"}}}
    ) is None


def test_balance_request_uses_the_cloud_endpoint(monkeypatch):
    def handler(request: httpx.Request) -> httpx.Response:
        assert request.url.path == "/api/balance"
        assert request.headers["Authorization"] == "Bearer key"
        return httpx.Response(200, json=LEGACY_BALANCE)

    provider = OllamaCloudProvider()
    monkeypatch.setattr(provider, "_make_client", lambda: _client_with(handler))

    balance = asyncio.run(provider.balance(ProviderConfig(api_key="key")))

    assert balance is not None
    assert len(balance.bars) == 2


def test_balance_unsupported_endpoint_returns_none(monkeypatch):
    def handler(request: httpx.Request) -> httpx.Response:
        return httpx.Response(404, json={"error": "not found"})

    provider = OllamaCloudProvider()
    monkeypatch.setattr(provider, "_make_client", lambda: _client_with(handler))

    assert asyncio.run(provider.balance(ProviderConfig(api_key="key"))) is None


def test_ollama_strips_trailing_v1_and_reports_empty_http_error_type(monkeypatch):
    seen_paths = []

    def handler(request: httpx.Request) -> httpx.Response:
        seen_paths.append(request.url.path)
        return httpx.Response(200, json={"models": []})

    provider = OllamaCloudProvider()
    monkeypatch.setattr(provider, "_make_client", lambda: _client_with(handler))
    models = asyncio.run(
        provider.list_models(ProviderConfig(api_key="key", base_url="https://ollama.com/v1/"))
    )
    assert models == []
    assert seen_paths == ["/api/tags"]

    def timeout_handler(request: httpx.Request) -> httpx.Response:
        raise httpx.ConnectTimeout("")

    monkeypatch.setattr(provider, "_make_client", lambda: _client_with(timeout_handler))
    with pytest.raises(ProviderError, match="ConnectTimeout"):
        asyncio.run(provider.list_models(ProviderConfig(api_key="key", base_url="https://ollama.com/v1")))
