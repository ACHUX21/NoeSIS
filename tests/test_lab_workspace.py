"""Learner-wide lab workspace: pagination, literal filters, safety and recovery."""

import asyncio
import hashlib
import json

import pytest
from fastapi.testclient import TestClient

from noesis.archive import REPOSITORY
from noesis.challenges import content_hash
from noesis.config import Settings
from noesis.evidence import LearningEvidence, learner_operation
from noesis.lab_adapters import CACHE_ADAPTER, CACHE_PATH, CACHE_REVISION
from noesis.memory import MemoryGateway, MemoryConflict
from noesis.web import create_app


def seed(learning, monkeypatch, title, *, adapter=False):
    sid = learning.memory.create_session("Practice " + title)["id"]
    source = {
        "repository": REPOSITORY, "revision": CACHE_REVISION,
        "path": CACHE_PATH if adapter else "ctfs/Example/2025/web/example",
        "title": title, "description": "A test challenge",
        "source_identity_hash": "b" * 64, "source_files": ["app.py"],
    }
    source["snapshot_hash"] = content_hash(source)
    monkeypatch.setattr(learning.lives.archive, "search", lambda *args: {"entries": [source], "revision": CACHE_REVISION})
    monkeypatch.setattr(learning.lives.research, "enrich", lambda topic, entries: (entries, {}))
    with learner_operation(learning.memory, sid, "search_ctf_archive"):
        candidate = asyncio.run(learning.lives.search(sid, {"query": "cache", "skill_id": "web.http"}))["entries"][0]
    with learner_operation(learning.memory, sid, "select_archive_ctf"):
        ctf = learning.lives.select(sid, {
            "request_id": "select", "candidate_id": candidate["id"], "authorized": True,
            "prepare_lab": adapter, "acknowledge_untrusted_build": adapter, "acknowledge_rootful": adapter,
        })
    return sid, ctf


def test_workspace_crosses_chat_boundaries_and_survives_gateway_restart(tmp_path, monkeypatch):
    path = tmp_path / "learner.db"
    learning = LearningEvidence(MemoryGateway(path))
    s1, c1 = seed(learning, monkeypatch, "Cache consistency", adapter=True)
    s2, c2 = seed(learning, monkeypatch, "Second lab")
    with learner_operation(learning.memory, s2, "stop_live_ctf"):
        asyncio.run(learning.lives.stop(s2, c2["id"]))
    resumed = LearningEvidence(MemoryGateway(path))
    state = resumed.lives.library()
    assert [c["session_id"] for c in state["ctfs"]] == [s2, s1]
    assert state["summary"] == {"active": 1, "stopped": 1, "solved": 0, "managed_labs": 0}
    assert state["total"] == 2 and state["next_cursor"] is None
    assert resumed.lives.library(status="active")["ctfs"][0]["id"] == c1["id"]
    assert resumed.lives.library(status="history")["ctfs"][0]["id"] == c2["id"]
    topology = state["ctfs"][1]["topology"]
    assert topology["id"] == CACHE_ADAPTER and len(topology["components"]) == 3
    assert state["ctfs"][1]["challenge"]["hosting_adapter"]["id"] == CACHE_ADAPTER


def test_cursor_pages_are_stable_when_new_runs_are_added(tmp_path, monkeypatch):
    learning = LearningEvidence(MemoryGateway(tmp_path / "learner.db"))
    ids = [seed(learning, monkeypatch, f"Lab {i}")[1]["id"] for i in range(3)]
    page = learning.lives.library(limit=2)
    assert [c["id"] for c in page["ctfs"]] == ids[::-1][:2]
    seed(learning, monkeypatch, "New arrival")
    next_page = learning.lives.library(limit=2, before=page["next_cursor"])
    assert [c["id"] for c in next_page["ctfs"]] == [ids[0]]
    assert next_page["next_cursor"] is None and next_page["total"] == 4


@pytest.mark.parametrize("query,matches", [
    ("SQL_100%", True), ("100%", True), ("not present", False), ("' OR 1=1 --", False),
    ("cache_it_to_win_iti", False),
])
def test_workspace_search_is_literal_parameterized_and_matches_goal(tmp_path, monkeypatch, query, matches):
    learning = LearningEvidence(MemoryGateway(tmp_path / "learner.db"))
    seed(learning, monkeypatch, "SQL_100% lab")
    assert bool(learning.lives.library(query=query)["ctfs"]) == matches


def test_workspace_and_health_api_validate_inputs_and_hide_private_data(tmp_path, monkeypatch):
    with TestClient(create_app(Settings(data_dir=tmp_path))) as client:
        learning = client.app.state.learning
        sid, ctf = seed(learning, monkeypatch, "Workspace lab")
        secret = "noesis{private_test_value}"
        with learning.memory.connect() as db:
            db.execute("INSERT INTO live_flag_secrets VALUES (?, ?)", (ctf["id"], hashlib.sha256(secret.encode()).hexdigest()))
        response = client.get("/api/labs")
        assert response.status_code == 200
        assert secret not in response.text and "digest" not in response.text and "input_hash" not in response.text
        assert response.json()["ctfs"][0]["session_id"] == sid
        assert client.get("/health").json()["status"] == "ok"
        for query in ["status=unknown", "limit=0", "limit=51", "before=0", "before=bad", "q=" + "x" * 201]:
            assert client.get("/api/labs?" + query).status_code == 422


def test_correct_flag_survives_cleanup_failure_and_can_be_stopped_from_workspace(tmp_path, monkeypatch):
    with TestClient(create_app(Settings(data_dir=tmp_path))) as client:
        learning = client.app.state.learning
        sid, ctf = seed(learning, monkeypatch, "Cleanup retry")
        secret = "noesis{private_test_value}"
        with learning.memory.connect() as db:
            db.execute("INSERT INTO live_flag_secrets VALUES (?, ?)", (ctf["id"], hashlib.sha256(secret.encode()).hexdigest()))
            db.execute("UPDATE live_ctfs SET lab_status='running', launch_request_id='launch', expires_at='2099-01-01' WHERE id=?", (ctf["id"],))
        original = learning.lives.labs.stop
        async def broken(*args):
            raise MemoryConflict("Temporary cleanup failure.")
        monkeypatch.setattr(learning.lives.labs, "stop", broken)
        response = client.post(f"/api/sessions/{sid}/ctfs/{ctf['id']}/flags",
                               json={"request_id": "flag", "flag": secret})
        assert response.status_code == 200, response.text
        assert response.json()["correct"] and response.json()["cleanup_pending"]
        workspace = client.get("/api/labs?status=history").json()
        assert workspace["ctfs"][0]["status"] == "solved"
        assert workspace["summary"]["managed_labs"] == 1
        async def stopped(*args):
            pass
        monkeypatch.setattr(learning.lives.labs, "stop", stopped)
        response = client.post(f"/api/sessions/{sid}/ctfs/{ctf['id']}/stop")
        assert response.status_code == 200 and response.json()["status"] == "solved"
        assert client.get("/api/labs").json()["summary"]["managed_labs"] == 0
        monkeypatch.setattr(learning.lives.labs, "stop", original)
