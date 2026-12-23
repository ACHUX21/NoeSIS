"""Learning evidence is activity with provenance, never automatic proficiency."""

import asyncio
import hashlib
import json
import sqlite3
from concurrent.futures import ThreadPoolExecutor
from threading import Event
from types import SimpleNamespace
from unittest.mock import patch

import pytest
from fastapi.testclient import TestClient
from pydantic_ai import Agent
from pydantic_ai.models.test import TestModel
from pydantic_ai.models.function import FunctionModel

from noesis.agents import NoesisDeps, build_team
from noesis.artifacts import ArtifactStore, ArtifactIntegrityError
from noesis.config import Settings
from noesis.evidence import LearningEvidence, learner_operation, delivery_operation
from noesis.evidence_contracts import ArtifactSubmission, AttemptStart
from noesis.memory import MemoryGateway, MemoryConflict, encoded
from noesis.runtime import ToolExecutor, Scope
from noesis.skills import SkillCatalog
from noesis.web import create_app
from noesis.progress import LearnerStore


@pytest.fixture
def ledger(tmp_path):
    return LearningEvidence(MemoryGateway(tmp_path / "learner.db"))


def start(ledger, session_id=None, request_id="attempt-1", **changes):
    if session_id is None:
        session_id = ledger.memory.create_session("Learn access control")["id"]
    data = dict(
        request_id=request_id, title="Manual learning challenge", challenge_key="manual:access",
        challenge_version="declared-v1", family_key="manual:access-family",
        objective="Explain and test an authorization boundary",
        skill_ids=["web.authorization"], authorized=True,
    ) | changes
    with learner_operation(ledger.memory, session_id, "start_attempt"):
        return ledger.start_attempt(session_id, data)


def close(ledger, attempt, outcome="stopped", request_id="close-1"):
    with learner_operation(ledger.memory, attempt["session_id"], "close_attempt"):
        return ledger.close_attempt(attempt["session_id"], attempt["id"], {
            "request_id": request_id, "outcome": outcome, "reflection": "A learner reflection",
        })


def attach(ledger, attempt, request_id="artifact-1", **changes):
    data = dict(request_id=request_id, title="Observation", kind="note", content="  observed value\n",
                reviewed_for_secrets=True) | changes
    with learner_operation(ledger.memory, attempt["session_id"], "attach_artifact"):
        return ledger.add_artifact(attempt["session_id"], attempt["id"], data)


def task_for(ledger, attempt):
    task, _ = ledger.memory.begin_task(attempt["session_id"], "turn-1", "My reasoning", "test-model")
    ledger.memory.start_task(task["id"])
    return task


def execute(ledger, task, name, role, args, action):
    executor = ToolExecutor(memory=ledger.memory, scope=Scope(
        session_id=task["session_id"], task_id=task["id"],
    ))
    return asyncio.run(executor.execute(name, role, args, action))


def test_v1_migration_preserves_existing_state_and_is_repeatable(tmp_path):
    path = tmp_path / "learner.db"
    with patch("noesis.memory.MIGRATION_2", ""):
        old = MemoryGateway(path)
    session = old.create_session("Preserve the original goal")
    with old.connect() as db:
        assert db.execute("PRAGMA user_version").fetchone()[0] == 1
        db.execute("INSERT INTO histories VALUES (?, ?)", (session["id"], encoded([{"sentinel": "old-history"}])))
        db.execute(
            "INSERT INTO tasks VALUES ('task_old', ?, 'old-key', 'old-hash', 'message_old', "
            "'completed', ?, NULL, 'then', 'then')",
            (session["id"], encoded({"reply": "Old reply"})),
        )
        db.execute("INSERT INTO messages VALUES ('message_old', ?, 'task_old', 'learner', 'Old answer', 'then')",
                   (session["id"],))
        db.execute(
            "INSERT INTO evaluation_proposals VALUES ('evaluation_old', ?, 'task_old', 'old', ?, 'proposed', 'then')",
            (session["id"], encoded({"skill": "web", "judgment": "partial"})),
        )
    migrated = MemoryGateway(path)
    assert migrated.session(session["id"])["goal"] == "Preserve the original goal"
    assert migrated.histories(session["id"])[0] == [{"sentinel": "old-history"}]
    assert migrated.task("task_old")["attempt_id"] is None
    assert migrated.task("task_old")["result"]["reply"] == "Old reply"
    assert migrated.session(session["id"])["evaluations"][0]["id"] == "evaluation_old"
    assert len(migrated.events(session["id"])) == 1
    again = MemoryGateway(path)
    with again.connect() as db:
        assert db.execute("PRAGMA user_version").fetchone()[0] == 7
        assert db.execute("PRAGMA foreign_key_check").fetchall() == []


def test_live_v1_runtime_cannot_be_migrated(tmp_path):
    path = tmp_path / "learner.db"
    with patch("noesis.memory.MIGRATION_2", ""):
        old = MemoryGateway(path)
    with old._exclusive_lease():
        with pytest.raises(RuntimeError, match="active"):
            MemoryGateway(path)
    with sqlite3.connect(path) as db:
        assert db.execute("PRAGMA user_version").fetchone()[0] == 1


def test_competency_catalog_is_versioned_and_acyclic():
    catalog = SkillCatalog.bundled()
    assert catalog.version == "web-0.1" and len(catalog.content_hash) == 64
    assert catalog.definition("web.authorization").criteria
    assert "web.http" in catalog.definition("web.authorization").prerequisites
    changed = catalog.model_dump()
    changed["skills"][1]["prerequisites"] = ["web.authorization"]
    with pytest.raises(ValueError, match="cycle"):
        SkillCatalog.model_validate(changed)
    changed = catalog.model_dump()
    changed["skills"].append(changed["skills"][0])
    with pytest.raises(ValueError, match="unique"):
        SkillCatalog.model_validate(changed)


def test_catalog_version_cannot_be_silently_redefined(ledger):
    changed = ledger.catalog.model_copy(update={"description": "Different meaning"})
    with pytest.raises(MemoryConflict, match="overwritten"):
        LearningEvidence(ledger.memory, changed)


@pytest.mark.parametrize("skill_ids", [["unknown.skill"], ["web"], ["web.http", "web.http"]])
def test_attempts_require_observable_known_unique_competencies(ledger, skill_ids):
    with pytest.raises(ValueError):
        start(ledger, skill_ids=skill_ids)


def test_attempt_records_are_guided_unvalidated_and_idempotent(ledger):
    attempt = start(ledger)
    replay = start(ledger, attempt["session_id"])
    assert attempt["id"] == replay["id"]
    assert attempt["prior_exposure_snapshot"]["status"] == "unknown"
    assert not attempt["independent_evidence"] and attempt["proficiency"] is None
    assert attempt["completion_validation"] == "not_validated"
    assert attempt["qualification"] == "not_qualified"
    assert len(replay["exposures"]) == 1
    with pytest.raises(MemoryConflict, match="different learning"):
        start(ledger, attempt["session_id"], title="Changed challenge")
    with pytest.raises(MemoryConflict, match="active"):
        start(ledger, attempt["session_id"], request_id="new")


def test_learner_capabilities_are_checked_in_the_service(ledger):
    session = ledger.memory.create_session("Goal")["id"]
    data = dict(request_id="a", title="Challenge", challenge_key="manual:c", objective="Test a boundary",
                skill_ids=["web.http"], authorized=True)
    with pytest.raises(MemoryConflict, match="learner operation"):
        ledger.start_attempt(session, data)
    attempt = start(ledger)
    task = task_for(ledger, attempt)
    result = execute(ledger, task, "get_attempt_context", "mentor", {},
                     lambda: ledger.close_attempt(attempt["session_id"], attempt["id"], {
                         "request_id": "forged", "outcome": "self_reported_complete",
                     }))
    assert result.status == "denied"


@pytest.mark.parametrize("field,value", [("authorized", False), ("authorized", 1), ("authorized", "true")])
def test_authorization_requires_an_explicit_boolean(field, value):
    data = dict(request_id="a", title="C", challenge_key="c", objective="O",
                skill_ids=["web.http"], authorized=True)
    data[field] = value
    with pytest.raises(ValueError):
        AttemptStart.model_validate(data)


def test_prior_exposure_cannot_be_erased_with_a_new_declaration(ledger):
    first = start(ledger, prior_exposure="no_known_exposure")
    assert first["prior_exposure_snapshot"]["status"] == "no_known_exposure_reported"
    close(ledger, first)
    second = start(ledger, request_id="other-session", prior_exposure="no_known_exposure")
    assert second["prior_exposure_snapshot"]["status"] == "known_exposure"
    assert second["prior_exposure_snapshot"]["refs"]
    close(ledger, second)
    variant = start(ledger, challenge_key="manual:different", prior_exposure="no_known_exposure")
    assert variant["prior_exposure_snapshot"]["status"] == "known_exposure"


@pytest.mark.parametrize("outcome", ["self_reported_complete", "stopped", "infrastructure_failure", "invalid_lab"])
def test_outcomes_are_not_proficiency_or_validated_completion(ledger, outcome):
    attempt = start(ledger)
    closed = close(ledger, attempt, outcome)
    assert closed["outcome"] == outcome and closed["status"] == "closed"
    assert closed["completion_validation"] == "not_validated"
    assert closed["proficiency"] is None and not closed["independent_evidence"]
    assert close(ledger, attempt, outcome)["id"] == closed["id"]
    with pytest.raises(MemoryConflict, match="immutable"):
        close(ledger, attempt, outcome, request_id="different-close")
    profile = ledger.skill_profile()
    assert all(s["proficiency"] is None and s["accepted_evidence_count"] == 0 for s in profile["skills"])
    assert next(s for s in profile["skills"] if s["skill_id"] == "web.authorization")["guided_attempts"] == 1


def test_active_work_and_paused_sessions_reject_mutations(ledger):
    attempt = start(ledger)
    ledger.memory.transition(attempt["session_id"], "pause")
    with pytest.raises(MemoryConflict, match="waiting"):
        attach(ledger, attempt)
    ledger.memory.transition(attempt["session_id"], "resume")
    with pytest.raises(MemoryConflict, match="Close"):
        ledger.memory.transition(attempt["session_id"], "complete")
    task = task_for(ledger, attempt)
    with pytest.raises(MemoryConflict, match="waiting"):
        close(ledger, attempt)
    assert task["attempt_id"] == attempt["id"]


def test_artifacts_preserve_exact_text_and_are_private_by_default(ledger):
    attempt = start(ledger)
    artifact = attach(ledger, attempt, title="../../do-not-use-as-a-path")
    assert not artifact["share_with_agents"] and artifact["validation_status"] == "unvalidated"
    assert artifact["digest"] == hashlib.sha256(b"  observed value\n").hexdigest()
    stored = ledger.artifact(attempt["session_id"], artifact["id"])
    assert stored["content"] == "  observed value\n"
    assert set(p.name for p in ledger.blobs.root.iterdir()) == {artifact["digest"]}
    assert (ledger.blobs.root / artifact["digest"]).stat().st_mode & 0o777 == 0o600
    assert attach(ledger, attempt, title="../../do-not-use-as-a-path")["id"] == artifact["id"]
    assert ledger.integrity_report()["checked"] == 1


def test_artifact_bounds_and_explicit_review():
    base = dict(request_id="a", title="Note", kind="note", content="data", reviewed_for_secrets=True)
    for changes in [{"content": "x" * 65537}, {"reviewed_for_secrets": False},
                    {"reviewed_for_secrets": 1}, {"share_with_agents": "true"}, {"path": "/etc/passwd"}]:
        with pytest.raises(ValueError):
            ArtifactSubmission.model_validate(base | changes)


def test_shared_artifact_context_is_scoped_and_not_a_generic_memory_read(ledger):
    attempt = start(ledger)
    private = attach(ledger, attempt, content="PRIVATE-CONTENT", title="PRIVATE-TITLE")
    shared = attach(ledger, attempt, request_id="shared", content="UNTRUSTED shared observation", share_with_agents=True)
    task = task_for(ledger, attempt)
    with pytest.raises(MemoryConflict, match="context capability"):
        ledger.agent_context(attempt["session_id"], task["id"])
    result = execute(ledger, task, "get_attempt_context", "mentor", {},
                     lambda: ledger.agent_context(attempt["session_id"], task["id"]))
    text = result.model_dump_json()
    assert result.status == "ok" and "UNTRUSTED shared" in text and shared["id"] in text
    assert "PRIVATE-CONTENT" not in text and "PRIVATE-TITLE" not in text and private["id"] not in text
    assert result.data["shared_artifacts"][0]["trust"] == "untrusted_learner_data"
    assert execute(ledger, task, "get_attempt_context", "archivist", {}, lambda: "not run").status == "denied"


def test_context_includes_current_exposure_facts_but_not_private_notes(ledger):
    attempt = start(ledger)
    with learner_operation(ledger.memory, attempt["session_id"], "record_exposure"):
        ledger.add_exposure(attempt["session_id"], attempt["id"], {
            "request_id": "outside", "kind": "viewed_solution", "notes": "PRIVATE EXPOSURE NOTES",
        })
    task = task_for(ledger, attempt)
    result = execute(ledger, task, "get_attempt_context", "examiner", {},
                     lambda: ledger.agent_context(attempt["session_id"], task["id"]))
    assert "viewed_solution" in result.model_dump_json()
    assert "PRIVATE EXPOSURE NOTES" not in result.model_dump_json()
    assert result.data["independent_evidence"] is False


def test_shared_context_has_a_total_content_budget(ledger):
    attempt = start(ledger)
    attach(ledger, attempt, request_id="one", content="A" * 10000, share_with_agents=True)
    attach(ledger, attempt, request_id="two", content="B" * 10000, share_with_agents=True)
    task = task_for(ledger, attempt)
    result = execute(ledger, task, "get_attempt_context", "mentor", {},
                     lambda: ledger.agent_context(attempt["session_id"], task["id"]))
    artifacts = result.data["shared_artifacts"]
    assert sum(len(a["content"]) for a in artifacts) == 12000
    assert artifacts[-1]["truncated"] is True


def test_blob_tampering_and_symlinks_are_rejected_not_repaired(ledger):
    attempt = start(ledger)
    artifact = attach(ledger, attempt)
    path = ledger.blobs.root / artifact["digest"]
    path.write_text("tampered")
    with pytest.raises(ArtifactIntegrityError):
        ledger.artifact(attempt["session_id"], artifact["id"])
    assert ledger.integrity_report()["invalid_artifact_refs"] == [artifact["id"]]
    path.unlink()
    outside = ledger.blobs.root.parent / "not-an-artifact"
    outside.write_text("  observed value\n")
    path.symlink_to(outside)
    with pytest.raises(ArtifactIntegrityError):
        attach(ledger, attempt)
    assert outside.read_text() == "  observed value\n"
    with pytest.raises(ArtifactIntegrityError):
        ledger.blobs.read("../not-an-artifact", 1)


def test_blob_and_database_partial_failure_is_reconcilable(ledger, monkeypatch):
    attempt = start(ledger)
    original = ledger.memory._event
    def fail(db, kind, *args, **kwargs):
        if kind == "ARTIFACT_ATTACHED":
            raise RuntimeError("simulate DB failure after blob publication")
        return original(db, kind, *args, **kwargs)
    monkeypatch.setattr(ledger.memory, "_event", fail)
    with pytest.raises(RuntimeError):
        attach(ledger, attempt)
    report = ledger.integrity_report()
    assert report["checked"] == 0 and report["unreferenced_files"] == 1 and report["deleted"] == 0
    assert ledger.session_records(attempt["session_id"])["attempts"][0]["artifacts"] == []
    monkeypatch.setattr(ledger.memory, "_event", original)
    attach(ledger, attempt)
    assert ledger.integrity_report()["unreferenced_files"] == 0


def test_old_context_is_archived_not_leaked_or_discarded_on_a_new_attempt(ledger):
    session_id = ledger.memory.create_session("Goal")["id"]
    task, _ = ledger.memory.begin_task(session_id, "old-turn", "Old learner answer", "model")
    ledger.memory.start_task(task["id"])
    ledger.memory.save_thread(session_id, task["id"], {
        "id": "mentor-1", "agent": "mentor", "title": "Old context", "history": [{"secret": "old artifact"}],
    })
    ledger.memory.finish_task(task["id"], {"reply": "Old visible response"}, [{"secret": "old model context"}])
    attempt = start(ledger, session_id)
    assert ledger.memory.histories(session_id) == ([], [])
    with ledger.memory.connect() as db:
        archive = db.execute("SELECT payload FROM context_archives").fetchone()["payload"]
    assert "old artifact" in archive and "old model context" in archive
    assert len(ledger.memory.session(session_id)["messages"]) == 2
    with pytest.raises(MemoryConflict, match="different learning attempt"):
        ledger.memory.begin_task(session_id, "old-turn", "Old learner answer", "model")
    assert attempt["status"] == "active"


def test_ontology_snapshots_preserve_attempt_meaning(ledger):
    attempt = start(ledger)
    revised = ledger.catalog.model_dump()
    revised["version"] = "web-0.2"
    for skill in revised["skills"]:
        if skill["id"] == "web.authorization":
            skill["criteria"] = ["NEW CRITERION"]
    newer = LearningEvidence(ledger.memory, SkillCatalog.model_validate(revised))
    task = task_for(newer, attempt)
    result = execute(newer, task, "get_attempt_context", "examiner", {},
                     lambda: newer.agent_context(attempt["session_id"], task["id"]))
    assert result.data["ontology_version"] == "web-0.1"
    assert "NEW CRITERION" not in result.model_dump_json()
    assert newer.skill_profile()["attempts_from_other_ontology_versions"] == 1


def test_assistance_is_recorded_before_delivery_and_survives_restart(ledger):
    attempt = start(ledger)
    task = task_for(ledger, attempt)
    with pytest.raises(MemoryConflict, match="runtime delivery"):
        ledger.begin_delivery(task["id"], "main", "main", "First hint")
    with delivery_operation(ledger.memory, task):
        first = ledger.begin_delivery(task["id"], "main", "main", "First hint")
        assert ledger.begin_delivery(task["id"], "main", "main", "First hint") == first
    restored = LearningEvidence(MemoryGateway(ledger.memory.path))
    restored.memory.recover_interrupted()
    attempt = restored.session_records(attempt["session_id"])["attempts"][0]
    assert attempt["assistance_count"] == 1
    assert attempt["assistance"][0]["content_status"] == "initial"
    assert attempt["assistance"][0]["assistance_level"] is None
    assert not attempt["independent_evidence"]


def test_evaluations_cannot_use_private_corrupt_or_out_of_attempt_artifacts(ledger):
    attempt = start(ledger)
    private = attach(ledger, attempt)
    shared = attach(ledger, attempt, request_id="shared", share_with_agents=True)
    task = task_for(ledger, attempt)
    def propose(ref, skill="web.authorization"):
        data = dict(skill=skill, judgment="partial", rationale="An unvalidated judgment", evidence_refs=[ref])
        return execute(ledger, task, "submit_answer_evaluation", "examiner", data,
                       lambda: ledger.memory.propose_evaluation(attempt["session_id"], task["id"], data))
    assert propose(private["id"]).status == "denied"
    assert propose(shared["id"], skill="web.client.xss").status == "denied"
    assert propose(shared["id"]).data["validation_status"] == "proposed"
    (ledger.blobs.root / shared["digest"]).write_text("corrupt")
    assert propose(shared["id"]).status == "denied"
    assert len(ledger.memory.session(attempt["session_id"])["evaluations"]) == 1


@pytest.mark.parametrize("role,tool,args", [
    ("mentor", "get_attempt_context", {}),
    ("main", "get_skill_profile", {}),
    ("archivist", "get_skill_definition", {"skill_id": "web.authorization"}),
])
def test_registered_educational_tools_use_runtime_scope(ledger, tmp_path, role, tool, args):
    from pydantic_ai.messages import ModelResponse, TextPart, ToolCallPart, ToolReturnPart
    attempt = start(ledger)
    attach(ledger, attempt, content="DO-NOT-SHARE", title="PRIVATE-TITLE")
    task = task_for(ledger, attempt)
    def model(messages, info):
        if any(isinstance(part, ToolReturnPart) for message in messages for part in message.parts):
            return ModelResponse(parts=[TextPart(content="Context checked.")])
        return ModelResponse(parts=[ToolCallPart(tool, args)])
    team = build_team(FunctionModel(model), enabled_tools={"mentor", tool})
    agent = getattr(team, role)
    result = agent.run_sync("Review the learning context", deps=NoesisDeps(
        learner=LearnerStore(tmp_path / "legacy.jsonl"), learning=ledger,
        executor=ToolExecutor(memory=ledger.memory, scope=Scope(
            session_id=task["session_id"], task_id=task["id"],
        )),
    ))
    returns = [part for message in result.all_messages() for part in message.parts
               if isinstance(part, ToolReturnPart)]
    envelope = json.loads(returns[0].content)
    assert envelope["status"] == "ok"
    assert "DO-NOT-SHARE" not in returns[0].content and "PRIVATE-TITLE" not in returns[0].content
    assert result.output == "Context checked."


@pytest.fixture
def client(tmp_path, monkeypatch):
    monkeypatch.setattr("noesis.web.build_team_for", lambda config, model_id=None, *, agent_sessions=None:
                        build_team(TestModel(custom_output_text="Compare the two identities.", call_tools="all"),
                                   enabled_tools={"mentor"}, agent_sessions=agent_sessions))
    settings = Settings(data_dir=tmp_path, model="test-model", base_url="http://localhost:11434")
    with TestClient(create_app(settings)) as client:
        yield client


def api_attempt(client):
    session_id = client.post("/api/sessions", json={"goal": "Learn authorization"}).json()["id"]
    data = dict(request_id="attempt", title="Manual challenge", challenge_key="manual:access",
                objective="Explain the authorization boundary", skill_ids=["web.authorization"], authorized=True)
    response = client.post(f"/api/sessions/{session_id}/attempts", json=data)
    assert response.status_code == 201, response.text
    return session_id, response.json()


def test_api_tracks_free_text_and_specialist_replies_before_sse(client, monkeypatch):
    session_id, attempt = api_attempt(client)
    from noesis.web import _sse
    observed = []
    def checked_sse(event, payload):
        if event in {"delta", "tool_result"}:
            record = client.app.state.learning.session_records(session_id)["attempts"][0]
            assert record["assistance_count"] > 0
            observed.append(event)
        return _sse(event, payload)
    monkeypatch.setattr("noesis.web._sse", checked_sse)
    body = dict(session_id=session_id, request_id="turn", message="Please give me a hint")
    response = client.post("/api/chat", json=body)
    assert "event: done" in response.text and observed
    record = client.get(f"/api/sessions/{session_id}/learning").json()["attempts"][0]
    assert record["assistance_count"] == 2
    assert all(h["assistance_level"] is None and h["content_status"] == "complete" for h in record["assistance"])
    client.post("/api/chat", json=body)
    assert client.app.state.learning.session_records(session_id)["attempts"][0]["assistance_count"] == 2
    assert client.get("/api/skills/profile").json()["skills"][0]["proficiency"] is None


def test_api_private_artifacts_are_readable_only_in_their_session(client):
    session_id, attempt = api_attempt(client)
    root = f"/api/sessions/{session_id}/attempts/{attempt['id']}"
    data = dict(request_id="note", title="Note", kind="note", content="<script>do not execute</script>",
                reviewed_for_secrets=True)
    artifact = client.post(root + "/artifacts", json=data).json()
    assert artifact["share_with_agents"] is False
    response = client.get(f"/api/sessions/{session_id}/artifacts/{artifact['id']}")
    assert response.json()["content"] == data["content"]
    assert "application/json" in response.headers["content-type"]
    other = client.post("/api/sessions", json={"goal": "Another goal"}).json()["id"]
    assert client.get(f"/api/sessions/{other}/artifacts/{artifact['id']}").status_code == 404
    path = client.app.state.learning.blobs.root / artifact["digest"]
    path.unlink()
    assert client.get(f"/api/sessions/{session_id}/artifacts/{artifact['id']}").status_code == 409
    assert client.get("/api/artifacts/integrity").json()["invalid_artifact_refs"] == [artifact["id"]]


def test_api_rejects_forged_fields_and_unknown_skills(client):
    session_id, attempt = api_attempt(client)
    root = f"/api/sessions/{session_id}/attempts/{attempt['id']}"
    assert client.post(root + "/close", json={
        "request_id": "f", "outcome": "self_reported_complete", "independent_evidence": True,
    }).status_code == 422
    assert client.post(root + "/artifacts", json={
        "request_id": "f", "title": "N", "kind": "note", "content": "N", "reviewed_for_secrets": True,
        "provenance": "verified_platform",
    }).status_code == 422
    other = client.post("/api/sessions", json={"goal": "New"}).json()["id"]
    assert client.post(f"/api/sessions/{other}/attempts", json={
        "request_id": "x", "title": "C", "challenge_key": "manual:c", "objective": "O",
        "skill_ids": ["web"], "authorized": True,
    }).status_code == 422


def test_large_api_bodies_are_rejected_before_json_parsing(client):
    response = client.post("/api/sessions", content=iter([b"x" * 300000, b"x" * 300000]),
                           headers={"Content-Type": "application/json"})
    assert response.status_code == 413
    assert client.get("/api/sessions").json()["sessions"] == []


def test_cancelled_stream_retains_partial_assistance(client, monkeypatch):
    made_available = Event()
    async def stream(messages, info):
        yield "A partial conceptual reminder."
        made_available.set()
        await asyncio.Event().wait()
    def fake_team(config, model_id=None, *, agent_sessions=None):
        return SimpleNamespace(
            main=Agent(FunctionModel(stream_function=stream), deps_type=NoesisDeps),
            agents_used=lambda _: [], total_usage=lambda usage: usage,
        )
    monkeypatch.setattr("noesis.web.build_team_for", fake_team)
    session_id, attempt = api_attempt(client)
    with ThreadPoolExecutor(max_workers=1) as pool:
        pending = pool.submit(client.post, "/api/chat", json={
            "session_id": session_id, "request_id": "partial-turn", "message": "A hint, please",
        })
        assert made_available.wait(5)
        task = client.get(f"/api/sessions/{session_id}").json()["tasks"][0]
        client.post(f"/api/tasks/{task['id']}/cancel")
        response = pending.result(timeout=5)
    assert "cancelled" in response.text
    record = client.get(f"/api/sessions/{session_id}/learning").json()["attempts"][0]
    assert record["assistance_count"] == 1
    hint = record["assistance"][0]
    assert hint["content_status"] == "partial"
    detail = client.get(f"/api/sessions/{session_id}/attempts/{attempt['id']}/assistance/{hint['id']}").json()
    assert detail["content"] == "A partial conceptual reminder."
    assert detail["receipt_verified"] is False


def test_read_connect_is_read_only_and_v6_migrates_to_v7_cleanly(tmp_path):
    path = tmp_path / "learner.db"
    with patch("noesis.memory.MIGRATION_7", ""):
        old = MemoryGateway(path)
    created = old.create_session("Pre-archive session")
    with sqlite3.connect(path) as db:
        assert db.execute("PRAGMA user_version").fetchone()[0] == 6
        cols = [row[1] for row in db.execute("PRAGMA table_info(sessions)")]
        assert "archived_at" not in cols

    upgraded = MemoryGateway(path)
    with upgraded.read_connect() as db:
        assert db.execute("PRAGMA user_version").fetchone()[0] == 7
        row = db.execute("SELECT goal, archived_at FROM sessions WHERE id=?", (created["id"],)).fetchone()
        assert row["goal"] == "Pre-archive session"
        assert row["archived_at"] is None
        with pytest.raises(sqlite3.OperationalError, match="readonly"):
            db.execute("UPDATE sessions SET goal='mutated' WHERE id=?", (created["id"],))

    archived = upgraded.archive_session(created["id"], True)
    assert archived["archived_at"] is not None
    assert all(s["id"] != created["id"] for s in upgraded.list_sessions())
    assert any(s["id"] == created["id"] for s in upgraded.list_sessions(include_archived=True))
