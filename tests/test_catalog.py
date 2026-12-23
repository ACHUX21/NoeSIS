"""Catalog metadata is not qualification, deployment, scoring or unseen evidence."""

import asyncio
import json
import sqlite3
from pathlib import Path
from unittest.mock import patch

import pytest
from fastapi.testclient import TestClient
from pydantic_ai import Agent
from pydantic_ai.messages import ModelResponse, TextPart, ToolCallPart, ToolReturnPart
from pydantic_ai.models.function import FunctionModel

from noesis.agents import NoesisDeps, build_team
from noesis.catalog_contracts import CatalogSelection
from noesis.challenges import ChallengeCatalog
from noesis.config import Settings
from noesis.evidence import LearningEvidence, learner_operation
from noesis.memory import MemoryGateway, MemoryConflict, encoded
from noesis.progress import LearnerStore
from noesis.runtime import REGISTRY, Scope, ToolExecutor
from noesis.skills import SkillCatalog
from noesis.web import create_app


def legacy_catalog():
    return ChallengeCatalog.model_validate_json(
        (Path(__file__).parent / "fixtures/legacy_ctf_catalog.json").read_text("utf-8")
    )


@pytest.fixture
def ledger(tmp_path):
    # Explicit legacy fixture; production no longer loads a fixed catalog.
    return LearningEvidence(MemoryGateway(tmp_path / "learner.db"), challenges=legacy_catalog())


def session(ledger):
    return ledger.memory.create_session("Understand access control")["id"]


def selection(ledger, entry_id="juice-shop.admin-section", **changes):
    entry = ledger.challenges.inspect_metadata(entry_id)
    return dict(request_id="catalog-attempt", entry_id=entry_id, revision_hash=entry["revision_hash"],
                prior_exposure="unknown", authorized=True, linked_only_acknowledged=True) | changes


def start(ledger, session_id, data=None):
    with learner_operation(ledger.memory, session_id, "start_catalog_attempt"):
        return ledger.challenges.start_attempt(session_id, data or selection(ledger))


def close(ledger, session_id, attempt_id):
    with learner_operation(ledger.memory, session_id, "close_attempt"):
        return ledger.close_attempt(session_id, attempt_id, {
            "request_id": "close", "outcome": "stopped", "reflection": "",
        })


def inspect(ledger, session_id, action="view_description", **changes):
    data = selection(ledger)
    data = {key: data[key] for key in ("entry_id", "revision_hash")}
    data |= {"request_id": "inspect-" + action, "action": action} | changes
    with learner_operation(ledger.memory, session_id, "inspect_catalog_entry"):
        return ledger.challenges.inspect_for_learner(session_id, data)


def changed_catalog(**changes):
    data = legacy_catalog().model_dump(mode="json")
    data["entries"][0].update(changes)
    return ChallengeCatalog.model_validate(data)


def test_bundled_entries_have_pinned_licensed_reviewed_metadata(ledger):
    result = ledger.challenges.search()
    assert result["total"] == 4
    for entry in result["entries"]:
        assert len(entry["source"]["revision"]) == 40
        assert entry["source"]["revision"] in entry["source_url"]
        assert "/master" not in entry["source_url"] and "/latest" not in entry["source_url"]
        assert entry["source"]["license_spdx"] == "MIT"
        assert len(entry["source"]["license_sha256"]) == 64
        assert entry["review"]["scope"] == "metadata_and_educational_mapping"
        assert "AI-assisted" in entry["review"]["method"]
        assert entry["start_allowed"] and entry["qualification"] == "not_qualified"
        assert not entry["independent_assessment"] and not entry["difficulty_calibrated"]
        assert entry["source"]["access_note"].find("public demo") >= 0
        assert len(entry["revision_hash"]) == 64
        assert "solution" not in entry and "deployment" not in entry and "flag" not in entry


def test_search_is_bounded_deterministic_and_applies_filters(ledger):
    catalog = ledger.challenges
    assert catalog.search(skill_id="web")["total"] == 4
    assert catalog.search(skill_id="web.client.xss")["entries"][0]["title"] == "DOM XSS"
    assert catalog.search(query="basket")["entries"][0]["id"] == "juice-shop.view-basket"
    assert catalog.search(difficulty="advanced")["total"] == 0
    assert catalog.search(review_status="needs_review")["total"] == 0
    assert catalog.search(query="' OR 1=1 --")["total"] == 0
    assert catalog.search(limit=1)["total"] == 4 and len(catalog.search(limit=1)["entries"]) == 1
    assert catalog.search() == catalog.search()
    for args in ({"skill_id": "unknown"}, {"difficulty": "expert"}, {"review_status": "qualified"},
                 {"query": "x" * 201}, {"limit": 51}):
        with pytest.raises(ValueError):
            catalog.search(**args)


@pytest.mark.parametrize("field,value", [
    ("repository", "http://github.com/juice-shop/juice-shop"),
    ("repository", "https://github.com.evil.invalid/a/b"),
    ("repository", "https://user:password@github.com/a/b"),
    ("repository", "https://github.com/a/b?redirect=https://elsewhere.invalid"),
    ("revision", "master"),
    ("metadata_path", "../../secrets"),
    ("license_path", "LICENSE?token=secret"),
    ("license_spdx", "NOASSERTION"),
])
def test_source_contract_rejects_unpinned_unsafe_or_unknown_review_claims(field, value):
    data = legacy_catalog().model_dump(mode="json")
    data["sources"][0][field] = value
    with pytest.raises(ValueError):
        ChallengeCatalog.model_validate(data)


def test_catalog_contract_rejects_execution_fields_duplicates_and_unknown_skills():
    data = legacy_catalog().model_dump(mode="json")
    data["entries"][0]["deployment"] = {"shell": "do-not-execute"}
    with pytest.raises(ValueError):
        ChallengeCatalog.model_validate(data)
    data = legacy_catalog().model_dump(mode="json")
    data["entries"][1]["upstream_key"] = data["entries"][0]["upstream_key"]
    with pytest.raises(ValueError, match="duplicate"):
        ChallengeCatalog.model_validate(data)
    catalog = changed_catalog(skill_ids=["unknown"])
    with pytest.raises(ValueError):
        catalog.validate_skills(SkillCatalog.bundled())


def test_catalog_start_binds_service_owned_identity_and_objectives(ledger):
    sid = session(ledger)
    data = selection(ledger)
    attempt = start(ledger, sid, data)
    entry = ledger.challenges.inspect_metadata(data["entry_id"])
    assert attempt["title"] == entry["title"]
    assert attempt["challenge_version"] == entry["source"]["revision"]
    assert attempt["challenge_key"] == entry["challenge_key"]
    assert attempt["family_key"] == entry["family_key"]
    assert attempt["objective"] == "\n".join(entry["learning_objectives"])
    assert attempt["skill_ids"] == entry["skill_ids"]
    assert attempt["ontology_version"] == entry["ontology_version"]
    assert attempt["catalog_entry"]["revision_hash"] == data["revision_hash"]
    assert attempt["challenge_identity_provenance"] == "reviewed_catalog"
    assert attempt["qualification"] == "not_qualified" and attempt["proficiency"] is None
    assert not attempt["independent_evidence"] and attempt["completion_validation"] == "not_validated"
    before = ledger.memory.events(sid)
    assert start(ledger, sid, data)["id"] == attempt["id"]
    assert ledger.memory.events(sid) == before
    assert any(e["event_type"] == "CATALOG_CHALLENGE_ASSIGNED" for e in before)


def test_actor_and_catalog_identity_cannot_be_forged(ledger):
    sid = session(ledger)
    with pytest.raises(MemoryConflict, match="learner operation"):
        ledger.challenges.start_attempt(sid, selection(ledger))
    with learner_operation(ledger.memory, sid, "start_attempt"):
        with pytest.raises(MemoryConflict, match="Catalog identities"):
            ledger.start_attempt(sid, dict(
                request_id="fake", title="Fake", challenge_key="Catalog:juice-shop.admin-section",
                objective="Fake", skill_ids=["web.http"], authorized=True,
            ))
    for extras in ({"title": "Fake"}, {"family_key": "unknown"}, {"qualification": "qualified"},
                   {"role": "learner"}, {"source_url": "file:///etc/passwd"}):
        with pytest.raises(ValueError):
            CatalogSelection.model_validate(selection(ledger) | extras)
    for field in ("authorized", "linked_only_acknowledged"):
        for value in (False, 1, "true"):
            with pytest.raises(ValueError):
                CatalogSelection.model_validate(selection(ledger) | {field: value})
    assert ledger.session_records(sid)["attempts"] == []
    task, _ = ledger.memory.begin_task(sid, "tool-test", "Recommend a challenge", "model")
    ledger.memory.start_task(task["id"])
    executor = ToolExecutor(memory=ledger.memory, scope=Scope(session_id=sid, task_id=task["id"]))
    denied = asyncio.run(executor.execute(
        "ctf_catalog_search", "main", {},
        lambda: ledger.challenges.start_attempt(sid, selection(ledger)),
    ))
    assert denied.status == "denied"
    assert ledger.session_records(sid)["attempts"] == []


def test_stale_selection_cannot_start_and_manual_key_conflicts_do_not_rebind(ledger):
    sid = session(ledger)
    with pytest.raises(MemoryConflict, match="changed"):
        start(ledger, sid, selection(ledger, revision_hash="0" * 64))
    with learner_operation(ledger.memory, sid, "start_attempt"):
        ledger.start_attempt(sid, dict(
            request_id="catalog-attempt", title="Manual", challenge_key="manual:a",
            objective="Observe HTTP", skill_ids=["web.http"], authorized=True,
        ))
    with pytest.raises(MemoryConflict, match="reused"):
        start(ledger, sid)


@pytest.mark.parametrize("condition", ["needs_review", "withdrawn", "license"])
def test_unreviewed_withdrawn_or_unlicensed_metadata_cannot_start(tmp_path, condition):
    data = legacy_catalog().model_dump(mode="json")
    if condition == "license":
        data["sources"][0]["license_status"] = "needs_review"
    else:
        data["entries"][0]["review"]["status"] = condition
    ledger = LearningEvidence(MemoryGateway(tmp_path / "blocked.db"),
                             challenges=ChallengeCatalog.model_validate(data))
    sid = session(ledger)
    assert not ledger.challenges.inspect_metadata("juice-shop.admin-section")["start_allowed"]
    with pytest.raises(MemoryConflict, match="not reviewed"):
        start(ledger, sid)
    assert ledger.session_records(sid)["attempts"] == []


def test_description_and_source_exposures_are_explicit_idempotent_and_conservative(ledger):
    sid = session(ledger)
    assert ledger.challenges.search(learner_warnings=True)["entries"][0]["exposure"]["status"] == "unknown"
    first = inspect(ledger, sid)
    assert first["entry"]["exposure"]["exposure_counts"]["description_view"] == 1
    assert not first["entry"]["exposure"]["unseen_verified"]
    assert first["material_url"] is None
    assert inspect(ledger, sid)["replayed"]
    assert ledger.challenges.search(learner_warnings=True)["entries"][0]["exposure"]["exposure_counts"]["description_view"] == 1
    with pytest.raises(MemoryConflict, match="Acknowledge"):
        inspect(ledger, sid, "open_source")
    result = inspect(ledger, sid, "open_source", acknowledge_spoilers=True)
    assert result["material_url"].endswith(result["entry"]["source"]["revision"])
    assert result["entry"]["exposure"]["exposure_counts"]["potential_solution_exposure"] == 1
    assert "viewed_solution" not in result["entry"]["exposure"]["exposure_counts"]
    attempt = start(ledger, sid, selection(ledger, prior_exposure="no_known_exposure"))
    assert attempt["prior_exposure_snapshot"]["status"] == "known_exposure"
    assert "potential_solution_exposure" in [w["code"] for w in attempt["catalog_exposure"]["warnings"]]
    assert not attempt["independent_evidence"]


def test_family_and_solution_history_warn_across_sessions(ledger):
    sid = session(ledger)
    attempt = start(ledger, sid)
    with learner_operation(ledger.memory, sid, "record_exposure"):
        ledger.add_exposure(sid, attempt["id"], {
            "request_id": "writeup", "kind": "viewed_solution", "notes": "PRIVATE LEARNER NOTES",
        })
    basket = next(e for e in ledger.challenges.search(learner_warnings=True)["entries"]
                  if e["id"] == "juice-shop.view-basket")
    assert basket["exposure"]["attempt_count"] == 1
    assert "viewed_solution" in [w["code"] for w in basket["exposure"]["warnings"]]
    assert "PRIVATE LEARNER NOTES" not in json.dumps(basket)
    new_sid = session(ledger)
    new_attempt = start(ledger, new_sid, selection(ledger, entry_id="juice-shop.view-basket",
                                                 prior_exposure="no_known_exposure"))
    assert new_attempt["prior_exposure_snapshot"]["status"] == "known_exposure"


def test_snapshot_history_survives_updates_and_stale_retries_are_read_only(ledger):
    sid = session(ledger)
    old_request = selection(ledger)
    attempt = start(ledger, sid, old_request)
    close(ledger, sid, attempt["id"])
    current = changed_catalog(version="2", title="Revised educational title")
    newer = LearningEvidence(ledger.memory, challenges=current)
    record = newer.session_records(sid)["attempts"][0]
    assert record["title"] == "Admin Section"
    assert record["catalog_entry"]["version"] == "1"
    assert record["catalog_entry"]["revision_hash"] == old_request["revision_hash"]
    assert start(newer, sid, old_request)["id"] == attempt["id"]
    with pytest.raises(MemoryConflict, match="changed"):
        start(newer, session(newer), old_request)
    new_attempt = start(newer, session(newer), selection(newer))
    assert new_attempt["title"] == "Revised educational title"
    assert new_attempt["catalog_entry"]["version"] == "2"


def test_withdrawal_blocks_new_attempts_but_preserves_a_completed_request(ledger):
    sid = session(ledger)
    original = selection(ledger)
    attempt = start(ledger, sid, original)
    review = legacy_catalog().entries[0].review.model_dump(mode="json") | {"status": "withdrawn"}
    updated = LearningEvidence(ledger.memory, challenges=changed_catalog(version="2", review=review))
    assert start(updated, sid, original)["id"] == attempt["id"]
    with pytest.raises(MemoryConflict):
        start(updated, session(updated), selection(updated))


def test_existing_catalog_versions_and_family_ids_cannot_be_overwritten(ledger):
    with pytest.raises(MemoryConflict, match="cannot be overwritten"):
        LearningEvidence(ledger.memory, challenges=changed_catalog(title="Silent replacement"))
    with pytest.raises(MemoryConflict, match="cannot be silently"):
        LearningEvidence(ledger.memory, challenges=changed_catalog(version="2", family_id="new-family"))


def test_missing_catalog_ontology_blocks_selection_but_not_metadata(tmp_path):
    data = legacy_catalog().model_dump(mode="json")
    data["ontology_version"] = "unavailable-version"
    ledger = LearningEvidence(MemoryGateway(tmp_path / "missing-ontology.db"),
                              challenges=ChallengeCatalog.model_validate(data))
    assert ledger.challenges.search()["total"] == 4
    assert not ledger.challenges.inspect_metadata("juice-shop.admin-section")["start_allowed"]
    with pytest.raises(MemoryConflict, match="ontology"):
        start(ledger, session(ledger))


@pytest.mark.parametrize("runtime_status", ["paused", "running", "completed"])
def test_catalog_mutations_obey_existing_session_lifecycle(ledger, runtime_status):
    sid = session(ledger)
    with ledger.memory.connect() as db:
        db.execute("UPDATE sessions SET runtime_status=? WHERE id=?", (runtime_status, sid))
    with pytest.raises(MemoryConflict, match="waiting guided session"):
        start(ledger, sid)
    with pytest.raises(MemoryConflict, match="waiting guided session"):
        inspect(ledger, sid)
    with ledger.memory.connect() as db:
        assert db.execute("SELECT COUNT(*) FROM catalog_views").fetchone()[0] == 0
        assert db.execute("SELECT COUNT(*) FROM catalog_attempt_links").fetchone()[0] == 0


def test_inspection_replay_preserves_history_without_reviving_withdrawn_source_access(ledger):
    sid = session(ledger)
    first = inspect(ledger, sid, "open_source", acknowledge_spoilers=True)
    review = legacy_catalog().entries[0].review.model_dump(mode="json") | {"status": "withdrawn"}
    newer = LearningEvidence(ledger.memory, challenges=changed_catalog(version="2", review=review))
    data = {
        "request_id": "inspect-open_source", "entry_id": first["entry"]["id"],
        "revision_hash": first["entry"]["revision_hash"], "action": "open_source",
        "acknowledge_spoilers": True,
    }
    with learner_operation(newer.memory, sid, "inspect_catalog_entry"):
        replay = newer.challenges.inspect_for_learner(sid, data)
        assert replay["replayed"] and replay["entry"]["version"] == "1"
        assert replay["material_url"] is None and not replay["entry"]["start_allowed"]
        with pytest.raises(MemoryConflict, match="reused"):
            newer.challenges.inspect_for_learner(sid, data | {"action": "view_description"})
    with newer.memory.connect() as db:
        assert db.execute("SELECT COUNT(*) FROM catalog_views").fetchone()[0] == 1


def test_agent_context_uses_historical_catalog_and_exposure_without_private_notes(ledger):
    sid = session(ledger)
    inspect(ledger, sid, "open_source", acknowledge_spoilers=True)
    attempt = start(ledger, sid)
    with learner_operation(ledger.memory, sid, "record_exposure"):
        ledger.add_exposure(sid, attempt["id"], {
            "request_id": "solution", "kind": "viewed_solution", "notes": "PRIVATE EXPOSURE NOTES",
        })
    newer = LearningEvidence(ledger.memory, challenges=changed_catalog(version="2", title="New title"))
    task, _ = newer.memory.begin_task(sid, "context", "Explain my objective", "model")
    newer.memory.start_task(task["id"])
    result = asyncio.run(ToolExecutor(
        memory=newer.memory, scope=Scope(session_id=sid, task_id=task["id"]),
    ).execute(
        "get_attempt_context", "mentor", {},
        lambda: newer.agent_context(sid, task["id"]),
    ))
    assert result.status == "ok"
    assert result.data["catalog_entry"]["version"] == "1"
    assert result.data["title"] == "Admin Section"
    assert result.data["family_identity"] == "curator_grouping"
    codes = [warning["code"] for warning in result.data["catalog_exposure"]["warnings"]]
    assert "potential_solution_exposure" in codes and "viewed_solution" in codes
    assert "PRIVATE EXPOSURE NOTES" not in result.model_dump_json()


def test_catalog_attempt_and_event_binding_roll_back_atomically(ledger, monkeypatch):
    sid = session(ledger)
    original = ledger.memory._event
    def fail(db, kind, *args, **kwargs):
        if kind == "CATALOG_CHALLENGE_ASSIGNED":
            raise RuntimeError("Simulated binding event failure")
        return original(db, kind, *args, **kwargs)
    monkeypatch.setattr(ledger.memory, "_event", fail)
    with pytest.raises(RuntimeError):
        start(ledger, sid)
    assert ledger.session_records(sid)["attempts"] == []
    with ledger.memory.connect() as db:
        assert db.execute("SELECT COUNT(*) FROM catalog_attempt_links").fetchone()[0] == 0
        assert db.execute("SELECT COUNT(*) FROM challenge_exposure").fetchone()[0] == 0
    assert [e["event_type"] for e in ledger.memory.events(sid)] == ["SESSION_STARTED"]


def test_historical_snapshot_corruption_does_not_return_unverified_metadata(ledger):
    sid = session(ledger)
    attempt = start(ledger, sid)
    with ledger.memory.connect() as db:
        row = db.execute("SELECT payload FROM challenge_snapshots WHERE revision_hash=?",
                         (attempt["catalog_entry"]["revision_hash"],)).fetchone()
        payload = json.loads(row["payload"]) | {"description": "Unverified replacement"}
        db.execute("UPDATE challenge_snapshots SET payload=? WHERE revision_hash=?",
                   (encoded(payload), attempt["catalog_entry"]["revision_hash"]))
    with pytest.raises(MemoryConflict, match="integrity"):
        ledger.session_records(sid)


def test_catalog_attempt_keeps_its_competency_definition_after_ontology_updates(ledger):
    newer = ledger.catalog.model_dump()
    newer["version"] = "web-0.2"
    for skill in newer["skills"]:
        if skill["id"] == "web.authorization":
            skill["criteria"] = ["NEW UNRELATED CRITERION"]
    updated = LearningEvidence(ledger.memory, SkillCatalog.model_validate(newer), challenges=legacy_catalog())
    sid = session(updated)
    attempt = start(updated, sid)
    assert attempt["ontology_version"] == "web-0.1"
    task, _ = updated.memory.begin_task(sid, "turn", "Explain my objective", "model")
    updated.memory.start_task(task["id"])
    scope = Scope(session_id=sid, task_id=task["id"])
    result = asyncio.run(ToolExecutor(memory=updated.memory, scope=scope).execute(
        "get_skill_definition", "mentor", {"skill_id": "web.authorization"},
        lambda: updated.skill_definition("web.authorization", scope),
    ))
    assert result.data["ontology_version"] == "web-0.1"
    assert "NEW UNRELATED CRITERION" not in result.model_dump_json()


def test_v2_migration_keeps_attempts_messages_and_ontology_snapshots(tmp_path):
    path = tmp_path / "learner.db"
    with patch("noesis.memory.MIGRATION_3", ""):
        old = MemoryGateway(path)
    sid = old.create_session("Keep this goal")["id"]
    skills = SkillCatalog.bundled()
    with old.connect() as db:
        assert db.execute("PRAGMA user_version").fetchone()[0] == 2
        db.execute("INSERT INTO ontology_snapshots VALUES (?, ?, ?)",
                   (skills.version, skills.content_hash, encoded(skills.model_dump())))
        db.execute(
            "INSERT INTO challenge_attempts VALUES "
            "('attempt_old', ?, 'old', 'hash', 'Old title', 'manual:old', NULL, NULL, "
            "'Old objective', ?, ?, 'active', 'guided', 'unknown', ?, NULL, NULL, NULL, NULL, 'then', NULL)",
            (sid, encoded(["web.http"]), skills.version, encoded({"status": "unknown", "refs": []})),
        )
    task, _ = old.begin_task(sid, "old-message", "Keep this answer", "test-model")
    old.start_task(task["id"])
    old.finish_task(task["id"], {"reply": "Keep this response"}, [])
    new = LearningEvidence(MemoryGateway(path))
    record = new.session_records(sid)["attempts"][0]
    assert record["id"] == "attempt_old" and record["objective"] == "Old objective"
    assert record["catalog_entry"] is None and record["challenge_identity_provenance"] == "learner_declared"
    assert [m["content"] for m in new.memory.session(sid)["messages"]] == ["Keep this answer", "Keep this response"]
    with new.memory.connect() as db:
        assert db.execute("PRAGMA user_version").fetchone()[0] == 7
        assert db.execute("PRAGMA foreign_key_check").fetchall() == []
    LearningEvidence(MemoryGateway(path))


def test_live_v2_runtime_cannot_be_migrated(tmp_path):
    path = tmp_path / "learner.db"
    with patch("noesis.memory.MIGRATION_3", ""):
        old = MemoryGateway(path)
    with old._exclusive_lease():
        with pytest.raises(RuntimeError, match="active"):
            MemoryGateway(path)
    with sqlite3.connect(path) as db:
        assert db.execute("PRAGMA user_version").fetchone()[0] == 2


@pytest.mark.parametrize("role,tool,args", [
    ("main", "ctf_catalog_search", {"skill_id": "web.client.xss"}),
    ("archivist", "ctf_inspect", {"entry_id": "juice-shop.admin-section"}),
])
def test_agents_can_read_metadata_but_cannot_select_or_qualify(ledger, tmp_path, role, tool, args):
    sid = session(ledger)
    inspect(ledger, sid)
    task, _ = ledger.memory.begin_task(sid, "turn", "Find a challenge", "model")
    ledger.memory.start_task(task["id"])
    executor = ToolExecutor(memory=ledger.memory, scope=Scope(session_id=sid, task_id=task["id"]))
    result = asyncio.run(executor.execute(tool, role, args, lambda: pytest.fail("Retired tool executed.")))
    assert result.status == "denied" and tool not in REGISTRY
    assert "start_catalog_attempt" not in REGISTRY and "ctf_qualify" not in REGISTRY
    assert ledger.session_records(sid)["attempts"] == []


@pytest.fixture
def client(tmp_path):
    with TestClient(create_app(Settings(data_dir=tmp_path))) as client:
        yield client


def test_catalog_api_filters_and_strict_start_contract(client):
    sid = client.post("/api/sessions", json={"goal": "Learn XSS contexts"}).json()["id"]
    assert client.get("/api/challenges").status_code == 410
    assert client.get("/api/challenges/juice-shop.admin-section").status_code == 410
    assert client.post(f"/api/sessions/{sid}/catalog/attempts", json={}).status_code == 410
    assert client.get(f"/api/sessions/{sid}/learning").json()["attempts"] == []


def test_catalog_inspection_api_records_source_access_without_fetching(client, monkeypatch):
    import httpx
    def no_network(*args, **kwargs):
        pytest.fail("Catalog operations must not fetch or import remote source.")
    monkeypatch.setattr(httpx.Client, "__init__", no_network)
    monkeypatch.setattr(httpx.AsyncClient, "__init__", no_network)
    # The already-created ASGI TestClient is usable; new upstream clients are not.
    sid = client.post("/api/sessions", json={"goal": "Learn"}).json()["id"]
    response = client.post(f"/api/sessions/{sid}/catalog/inspect", json={})
    assert response.status_code == 410
    events = client.get(f"/api/sessions/{sid}/events").json()["events"]
    assert len(events) == 1
    assert client.get(f"/api/sessions/{sid}/learning").json()["attempts"] == []
