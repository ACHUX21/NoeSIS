import json

import pytest
from fastapi.testclient import TestClient
from pydantic_ai import Agent
from pydantic_ai.models.test import TestModel

from noesis.agents import NoesisDeps
from noesis.config import Settings
from noesis.providers import ModelInfo
from noesis.providers.ollama import OllamaCloudProvider
from noesis.web import create_app

FAKE_MODELS = [
    ModelInfo(
        id="qwen3:32b",
        name="qwen3:32b",
        family="qwen3",
        parameter_size="32B",
        inputs=["text"],
        supports_tools=True,
        supports_thinking=True,
        context_length=131072,
        reasoning_efforts=["low", "medium", "high", "none"],
    ),
    ModelInfo(
        id="qwen3-vl:235b",
        name="qwen3-vl:235b",
        inputs=["text", "image"],
        context_length=262144,
        supports_thinking=True,
        reasoning_efforts=["low", "medium", "high", "none"],
    ),
]


@pytest.fixture
def client(tmp_path):
    with TestClient(create_app(Settings(data_dir=tmp_path))) as client:
        yield client


def chat_payload(client, message="help", **overrides):
    session = client.post("/api/sessions", json={"goal": "Learn web authorization"}).json()
    return {"message": message, "session_id": session["id"], "request_id": "request-1", **overrides}


def parse_sse(body: str) -> list[tuple[str, object]]:
    events = []
    for block in body.split("\n\n"):
        if not block.strip():
            continue
        event = data = None
        for line in block.splitlines():
            if line.startswith("event: "):
                event = line[7:]
            elif line.startswith("data: "):
                data = json.loads(line[6:])
        if event:
            events.append((event, data))
    return events


def test_index_serves_the_gui(client):
    response = client.get("/")
    assert response.status_code == 200
    assert "NoeSIS" in response.text


def test_settings_include_the_ollama_provider(client):
    payload = client.get("/api/settings").json()
    assert payload["settings"]["provider"] == "ollama"
    assert payload["settings"]["default_model"] is None
    assert [provider["id"] for provider in payload["providers"]] == [
        "ollama",
        "openai",
        "openai_compat",
        "openrouter",
    ]
    by_id = {provider["id"]: provider for provider in payload["providers"]}
    assert by_id["ollama"]["default_base_url"] == "https://ollama.com"
    assert by_id["openai"]["default_base_url"] == "https://api.openai.com/v1"
    assert by_id["openrouter"]["default_base_url"] == "https://openrouter.ai/api/v1"
    assert by_id["openai_compat"]["requires_api_key"] is False


def test_settings_update_persists_without_leaking_the_key(client, tmp_path):
    response = client.put(
        "/api/settings",
        json={
            "api_key": "super-secret",
            "base_url": "http://localhost:11434",
            "default_model": "qwen3:32b",
            "models": {"qwen3:32b": {"reasoning_effort": "high"}},
        },
    )
    payload = response.json()

    assert payload["settings"]["providers"]["ollama"]["has_api_key"] is True
    assert payload["settings"]["default_model"] == "qwen3:32b"
    assert payload["settings"]["models"] == {"qwen3:32b": {"reasoning_effort": "high"}}
    assert "super-secret" not in response.text

    config_file = tmp_path / "config.json"
    assert "super-secret" in config_file.read_text("utf-8")


def test_update_rejects_unknown_provider(client):
    response = client.put("/api/settings", json={"provider": "nope"})
    assert response.status_code == 404


def test_models_are_fetched_and_cached(client, monkeypatch):
    async def fake_list_models(self, config):
        return FAKE_MODELS

    monkeypatch.setattr(OllamaCloudProvider, "list_models", fake_list_models)

    first = client.get("/api/providers/ollama/models?refresh=true").json()
    assert first["cached"] is False
    assert first["stale"] is False
    assert [model["id"] for model in first["models"]] == ["qwen3:32b", "qwen3-vl:235b"]
    assert first["models"][1]["context_length"] == 262144

    cached = client.get("/api/providers/ollama/models").json()
    assert cached["cached"] is True
    assert cached["updated_at"] == first["updated_at"]


def test_refresh_drops_efforts_the_api_no_longer_offers(client, monkeypatch):
    client.put(
        "/api/settings",
        json={
            "models": {
                "qwen3:32b": {"reasoning_effort": "high"},
                "qwen3-vl:235b": {"reasoning_effort": "max"},
                "not-in-catalog": {"reasoning_effort": "low"},
            }
        },
    )

    async def fake_list_models(self, config):
        return FAKE_MODELS

    monkeypatch.setattr(OllamaCloudProvider, "list_models", fake_list_models)
    payload = client.get("/api/providers/ollama/models?refresh=true").json()
    assert payload["cached"] is False

    settings = client.get("/api/settings").json()["settings"]
    # `max` isn't in qwen3-vl's API ladder, so that override becomes Auto.
    # Models missing from the catalog keep their stored preference.
    assert settings["models"] == {
        "qwen3:32b": {"reasoning_effort": "high"},
        "not-in-catalog": {"reasoning_effort": "low"},
    }


def test_models_fall_back_to_cache_on_error(client, monkeypatch):
    async def ok(self, config):
        return FAKE_MODELS

    monkeypatch.setattr(OllamaCloudProvider, "list_models", ok)
    client.get("/api/providers/ollama/models?refresh=true")

    async def failing(self, config):
        from noesis.providers import ProviderError

        raise ProviderError("offline")

    monkeypatch.setattr(OllamaCloudProvider, "list_models", failing)
    payload = client.get("/api/providers/ollama/models?refresh=true").json()

    assert payload["stale"] is True
    assert payload["error"] == "offline"
    assert len(payload["models"]) == 2


def test_provider_test_reports_errors(client, monkeypatch):
    async def failing(self, config):
        from noesis.providers import ProviderError

        raise ProviderError("bad key")

    monkeypatch.setattr(OllamaCloudProvider, "list_models", failing)
    payload = client.post("/api/providers/ollama/test", json={"api_key": "x"}).json()

    assert payload == {"ok": False, "error": "bad key", "model_count": 0}


def test_chat_requires_a_model(client):
    response = client.post("/api/chat", json=chat_payload(client, "hi"))
    assert response.status_code == 400
    assert "No model is selected" in response.json()["detail"]


def test_usage_endpoint_returns_provider_bars(client, monkeypatch):
    from noesis.providers.base import BalanceBar, ProviderBalance

    async def fake_balance(self, config):
        return ProviderBalance(
            plan="legacy",
            bars=[
                BalanceBar(
                    id="session",
                    label="Session",
                    remaining_percent=82.5,
                    resets_at="2026-12-04T21:00:00Z",
                ),
                BalanceBar(
                    id="weekly",
                    label="Weekly",
                    remaining_percent=18.0,
                    resets_at="2026-12-07T00:00:00Z",
                ),
            ],
            purchased_balance_usd=0.0,
        )

    monkeypatch.setattr(OllamaCloudProvider, "balance", fake_balance)

    payload = client.get("/api/usage").json()

    assert payload["available"] is True
    assert payload["plan"] == "legacy"
    assert [bar["id"] for bar in payload["bars"]] == ["session", "weekly"]
    assert payload["bars"][0]["remaining_percent"] == 82.5
    assert payload["fetched_at"]


def test_usage_endpoint_reports_unavailable_providers(client, monkeypatch):
    async def unsupported(self, config):
        return None

    monkeypatch.setattr(OllamaCloudProvider, "balance", unsupported)

    payload = client.get("/api/usage").json()

    assert payload["available"] is False
    assert payload["bars"] == []
    assert "does not expose" in payload["error"]


def test_settings_expose_the_agent_catalog_and_tools(client):
    payload = client.get("/api/settings").json()

    assert [agent["id"] for agent in payload["agents"]] == [
        "main",
        "mentor",
        "examiner",
        "archivist",
    ]
    main = payload["agents"][0]
    assert {tool["name"] for tool in main["tools"]} == {
        "mentor",
        "examiner",
        "archivist",
        "fetch_user_information",
        "get_skill_definition",
        "get_skill_profile",
        "get_attempt_context",
        "get_assessment_rubric",
        "ctf_archive_search",
        "ctf_archive_inspect",
    }
    assert payload["settings"]["tools"]["submit_answer_evaluation"] is True
    assert "record_assessment" not in payload["settings"]["tools"]
    assert payload["settings"]["tools"]["search_resources"] is True
    assert payload["settings"]["tools"]["web_search"] is True
    assert payload["settings"]["tools"]["web_fetch"] is True
    assert payload["settings"]["tools"]["search_papers"] is True
    assert payload["settings"]["tools"]["fetch_user_information"] is True

    archivist = next(agent for agent in payload["agents"] if agent["id"] == "archivist")
    assert {tool["name"] for tool in archivist["tools"]} == {
        "search_resources",
        "web_search",
        "web_fetch",
        "search_papers",
        "get_skill_definition",
        "ctf_archive_search",
        "ctf_archive_inspect",
    }


def test_settings_can_disable_a_tool(client):
    response = client.put(
        "/api/settings", json={"tools": {"submit_answer_evaluation": False}}
    )

    assert response.status_code == 200
    tools = response.json()["settings"]["tools"]
    assert tools["submit_answer_evaluation"] is False
    assert tools["search_resources"] is True

    persisted = client.get("/api/settings").json()["settings"]["tools"]
    assert persisted["submit_answer_evaluation"] is False


def test_settings_reject_disabling_all_specialists(client):
    response = client.put(
        "/api/settings",
        json={"tools": {"mentor": False, "examiner": False, "archivist": False}},
    )

    assert response.status_code == 400
    assert "At least one specialist" in response.json()["detail"]


def test_settings_reject_unknown_tools(client):
    response = client.put("/api/settings", json={"tools": {"nope": False}})

    assert response.status_code == 400
    assert "Unknown tools" in response.json()["detail"]


def test_profile_roundtrip(client, tmp_path):
    response = client.put(
        "/api/profile",
        json={
            "display_name": "  Alex  ",
            "username": "alex",
            "github": "https://github.com/example-learner",
            "linkedin": "https://www.linkedin.com/in/example-learner",
        },
    )

    assert response.status_code == 200
    assert response.json()["display_name"] == "Alex"

    loaded = client.get("/api/profile").json()
    assert loaded["username"] == "alex"
    assert loaded["github"] == "https://github.com/example-learner"
    assert loaded["linkedin"] == "https://www.linkedin.com/in/example-learner"

    profile_file = tmp_path / "profile.json"
    assert profile_file.exists()
    assert profile_file.stat().st_mode & 0o777 == 0o600


def test_profile_defaults_are_empty(client):
    payload = client.get("/api/profile").json()
    assert payload["display_name"] == ""
    assert payload["github"] == ""
    assert payload["has_avatar"] is False
    assert payload["avatar_url"] is None


def test_profile_avatar_upload_fetch_and_delete(client):
    assert client.get("/api/profile/avatar").status_code == 404

    # Rejects SVG (prevents stored XSS)
    bad = client.put(
        "/api/profile/avatar",
        content=b"<svg xmlns='http://www.w3.org/2000/svg'></svg>",
        headers={"Content-Type": "image/svg+xml"},
    )
    assert bad.status_code == 422

    # Accepts valid PNG and serves it safely with nosniff
    png_bytes = b"\x89PNG\r\n\x1a\n" + b"\x00" * 64
    up = client.put(
        "/api/profile/avatar",
        content=png_bytes,
        headers={"Content-Type": "image/png"},
    )
    assert up.status_code == 200
    assert up.json()["has_avatar"] is True
    assert up.json()["avatar_url"].startswith("/api/profile/avatar?v=")

    fetched = client.get("/api/profile/avatar")
    assert fetched.status_code == 200
    assert fetched.content == png_bytes
    assert fetched.headers["content-type"] == "image/png"
    assert fetched.headers["x-content-type-options"] == "nosniff"

    removed = client.delete("/api/profile/avatar")
    assert removed.status_code == 200
    assert removed.json()["has_avatar"] is False
    assert client.get("/api/profile/avatar").status_code == 404


def test_chat_streams_deltas_and_usage_but_keeps_history_server_side(client, monkeypatch):
    class FakeTeam:
        def __init__(self):
            self.main = Agent(
                TestModel(custom_output_text="streamed advice"),
                deps_type=NoesisDeps,
            )
            self.sub_sessions = {}

        def agents_used(self, messages):
            return ["mentor"]

        def total_usage(self, usage):
            return usage

    def fake_team(config, model_id=None, *, agent_sessions=None):
        return FakeTeam()

    monkeypatch.setattr("noesis.web.build_team_for", fake_team)

    client.put(
        "/api/settings",
        json={
            "api_key": "test-key",
            "base_url": "http://localhost:11434",
            "default_model": "qwen3:32b",
        },
    )

    payload = chat_payload(client)
    with client.stream("POST", "/api/chat", json=payload) as response:
        events = parse_sse("".join(response.iter_text()))

    names = [name for name, _ in events]
    assert names[:2] == ["task", "meta"]
    assert names[-3:] == ["agents", "usage", "done"]
    assert events[1][1]["model"] == "qwen3:32b"
    assert "".join(data for name, data in events if name == "delta") == "streamed advice"

    agents_event = next(data for name, data in events if name == "agents")
    assert agents_event == {"agents": ["mentor"]}

    usage = dict(events[-2][1])
    assert usage["requests"] == 1
    assert usage["cache_rate"] == 0.0
    assert usage["total_tokens"] >= 0

    done = events[-1][1]
    assert "history" not in done
    assert "agent_sessions" not in done
    history, _ = client.app.state.memory.histories(payload["session_id"])
    assert history
    session = client.get(f"/api/sessions/{payload['session_id']}").json()
    assert [message["content"] for message in session["messages"]] == ["help", "streamed advice"]


def test_chat_streams_safe_tool_calls_and_recovers_server_threads(client, monkeypatch):
    captured: dict[str, object] = {}

    def fake_team(config, model_id=None, *, agent_sessions=None):
        from noesis.agents import build_team
        captured["agent_sessions"] = agent_sessions
        return build_team(
            TestModel(custom_output_text="final answer", call_tools="all"),
            enabled_tools={"mentor"}, agent_sessions=agent_sessions,
        )

    monkeypatch.setattr("noesis.web.build_team_for", fake_team)

    client.put(
        "/api/settings",
        json={"api_key": "test-key", "default_model": "qwen3:32b"},
    )

    payload = chat_payload(client)
    with client.stream(
        "POST",
        "/api/chat",
        json=payload,
    ) as response:
        events = parse_sse("".join(response.iter_text()))

    assert captured["agent_sessions"] == []

    names = [name for name, _ in events]
    assert "tool_call" in names
    assert "tool_result" in names

    call = next(data for name, data in events if name == "tool_call")
    assert call["name"] == "mentor"
    assert call["args"]["request"] == "Scoped learning task"
    assert call["session_id"] == "mentor-1"
    assert call["new_session"] is True

    result = next(data for name, data in events if name == "tool_result")
    assert result["name"] == "mentor"
    assert result["output"] == "final answer"

    done = events[-1][1]
    assert "agent_sessions" not in done
    assert "history" not in done
    payload.update(request_id="request-2", message="continue")
    client.post("/api/chat", json=payload)
    sessions = captured["agent_sessions"]
    assert [session.id for session in sessions] == ["mentor-1"]
    assert sessions[0].history


def test_chat_surfaces_clear_auth_error_without_leaking_secret(client, monkeypatch):
    from pydantic_ai.exceptions import ModelAuthenticationError
    from pydantic_ai.models.function import FunctionModel
    from noesis.agents import build_team

    async def failing_stream(messages, info):
        raise ModelAuthenticationError("ollama", "sk-secret-value-do-not-leak")
        yield ""

    def fake_team(config, model_id=None, *, agent_sessions=None, hint_only=False):
        return build_team(
            FunctionModel(stream_function=failing_stream),
            enabled_tools={"mentor"},
        )

    monkeypatch.setattr("noesis.web.build_team_for", fake_team)
    client.put("/api/settings", json={"api_key": "test-key", "default_model": "qwen3:32b"})
    payload = chat_payload(client, message="hello")
    res = client.post("/api/chat", json=payload)
    events = parse_sse(res.text)
    err = next(data for name, data in events if name == "error")
    assert err["code"] == "auth_failed"
    assert "API key" in err["message"]
    assert "sk-secret-value-do-not-leak" not in res.text


def test_chat_inserts_paragraph_break_between_text_parts_around_tool_calls(client, monkeypatch):
    from pydantic_ai.models.function import DeltaToolCall, FunctionModel
    from noesis.agents import build_team

    call_count = {"n": 0}

    async def two_step_stream(messages, info):
        call_count["n"] += 1
        if call_count["n"] == 1:
            yield "Checking your profile."
            yield {0: DeltaToolCall(name="fetch_user_information", json_args="{}")}
        else:
            yield "### Recommendations\nDone."

    def fake_team(config, model_id=None, *, agent_sessions=None, hint_only=False):
        return build_team(
            FunctionModel(stream_function=two_step_stream),
            enabled_tools={"mentor", "fetch_user_information"},
        )

    monkeypatch.setattr("noesis.web.build_team_for", fake_team)
    client.put("/api/settings", json={"api_key": "test-key", "default_model": "qwen3:32b"})
    res = client.post("/api/chat", json=chat_payload(client, message="find labs"))
    events = parse_sse(res.text)
    text = "".join(data for name, data in events if name == "delta")
    assert "Checking your profile.\n\n### Recommendations" in text
