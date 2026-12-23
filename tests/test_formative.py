"""Admissibility and arithmetic are reproducible; model correctness is not claimed."""

import asyncio
import json
import sqlite3
from unittest.mock import patch

import pytest
from fastapi.testclient import TestClient
from pydantic_ai.messages import ModelResponse, TextPart, ToolCallPart, ToolReturnPart
from pydantic_ai.models.function import FunctionModel

from noesis.agents import NoesisDeps, build_team
from noesis.agents.specs import resolve_enabled_tools
from noesis.config import Settings
from noesis.evidence import LearningEvidence, learner_operation
from noesis.formative_contracts import FormativeReview, RubricEvaluation
from noesis.formative_policy import FeedbackPolicy, calculate, checked_snapshot
from noesis.memory import MemoryGateway, MemoryConflict, encoded
from noesis.progress import LearnerStore
from noesis.runtime import REGISTRY, ToolExecutor, Scope
from noesis.skills import SkillCatalog
from noesis.web import create_app


@pytest.fixture
def ledger(tmp_path):
    return LearningEvidence(MemoryGateway(tmp_path / "learner.db"))


def attempt(ledger):
    sid = ledger.memory.create_session("Explain and investigate authorization")["id"]
    with learner_operation(ledger.memory, sid, "start_attempt"):
        return ledger.start_attempt(sid, {
            "request_id": "start", "title": "Authorized lab", "challenge_key": "manual:lab",
            "objective": "Compare permissions using controlled observations",
            "skill_ids": ["web.authorization"], "authorized": True,
        })


def bind(ledger, a):
    with learner_operation(ledger.memory, a["session_id"], "bind_formative_rubric"):
        return ledger.formative.bind(a["session_id"], a["id"], {
            "request_id": "bind", "rubric_hash": ledger.formative.current["revision_hash"],
        })


def task(ledger, a, request="turn"):
    value, _ = ledger.memory.begin_task(a["session_id"], request, "My bounded comparison and reasoning", "test-model")
    ledger.memory.start_task(value["id"])
    return value


def execute(ledger, t, name, data, action, role="examiner"):
    return asyncio.run(ToolExecutor(memory=ledger.memory, scope=Scope(
        session_id=t["session_id"], task_id=t["id"]),
    ).execute(name, role, data, action))


def ratings(ref, **changes):
    return [{
        "criterion_id": criterion, "judgment": "demonstrated", "rationale": "The cited learner reasoning supports this criterion.",
        "evidence_refs": [ref], "uncertainty": "medium", **changes,
    } for criterion in ("conceptual_model", "investigation_plan", "evidence_interpretation")]


def propose(ledger, a, *, changes=None, request="turn", finish=True):
    t = task(ledger, a, request)
    data = {
        "rubric_hash": ledger.formative.current["revision_hash"],
        "skill_id": "web.authorization", "ratings": ratings(t["message_id"]),
    } | (changes or {})
    result = execute(ledger, t, "submit_rubric_evaluation", data, lambda: ledger.formative.propose(
        a["session_id"], t["id"], data, model_id="test-model",
    ))
    if finish:
        ledger.memory.finish_task(t["id"], {"reply": "Proposal recorded."}, [])
    return result, t, data


def review(ledger, a, proposal, **changes):
    data = {
        "request_id": "review", "proposal_id": proposal, "decision": "accept_guided_feedback",
        "rationale": "I checked the cited explanation; this remains self-review.",
        "acknowledge_self_review": True,
    } | changes
    with learner_operation(ledger.memory, a["session_id"], "review_formative_evidence"):
        return ledger.formative.review(a["session_id"], a["id"], data)


def view(ledger, a):
    return ledger.formative.view(a["session_id"], a["id"])


def test_attaching_rubric_is_explicit_frozen_and_idempotent(ledger):
    a = attempt(ledger)
    initial = view(ledger, a)
    assert initial["rubric"] is None and initial["available_rubric"]
    assert initial["calculation"] is None
    first = bind(ledger, a)
    before = ledger.memory.events(a["session_id"])
    assert bind(ledger, a) == first
    assert ledger.memory.events(a["session_id"]) == before
    assert first["rubric"]["skills"][0]["id"] == "web.authorization"
    assert all(s["composite"] is None for s in first["calculation"]["skills"])
    assert not first["calculation"]["promotion_allowed"]
    assert first["calculation"]["skills"][0]["assessed_weight_percent"] == 0
    assert all(d["value"] is None for d in first["calculation"]["skills"][0]["dimensions"])


def test_proposals_alone_never_contribute_values_or_acceptance(ledger):
    a = attempt(ledger); bind(ledger, a)
    result, _, _ = propose(ledger, a)
    assert result.status == "ok" and result.data["validation_status"] == "proposed"
    state = view(ledger, a)
    assert len(state["proposals"]) == 1 and state["reviews"] == []
    assert state["calculation"]["skills"][0]["reviewed_criterion_count"] == 0
    assert all(s["proficiency"] is None for s in ledger.skill_profile()["skills"])


def test_review_calculates_only_guided_dimensions_and_preserves_inputs(ledger):
    a = attempt(ledger); bind(ledger, a)
    result, _, _ = propose(ledger, a)
    accepted = review(ledger, a, result.data["proposal_ref"])
    calc = accepted["calculation_at_review"]
    assert calc["skills"][0]["assessed_weight_percent"] == 30
    dims = {d["id"]: d["value"] for d in calc["skills"][0]["dimensions"]}
    assert dims == {"theory": 100, "methodology": 100, "practical": None,
                    "independence": None, "transfer": None, "retention": None}
    assert calc["correctness_verified"] is False and calc["independent_evidence"] is False
    assert calc["composite"] is None and calc["proficiency_changed"] is False
    assert calc["skills"][0]["rank"] is None and calc["skills"][0]["mastery"] == "unassessed"
    replayed = calculate(ledger.formative.current, **{
        key: value for key, value in calc["inputs"].items() if key != "rubric_hash"
    })
    assert replayed == calc
    assert view(ledger, a)["calculation"] == calc
    assert calc["inputs"]["decisions"][0]["evidence_manifest"][0]["sha256"]
    events = ledger.memory.events(a["session_id"])
    assert events[-1]["payload"]["calculation_input_hash"] == calc["input_hash"]


@pytest.mark.parametrize("judgment,value", [
    ("demonstrated", 100), ("partial", 50), ("not_demonstrated", 0), ("insufficient_evidence", None),
])
def test_judgment_scale_preserves_observed_failure_vs_unknown(ledger, judgment, value):
    a = attempt(ledger); bind(ledger, a)
    t = task(ledger, a)
    data = {"rubric_hash": ledger.formative.current["revision_hash"], "skill_id": "web.authorization",
            "ratings": ratings(t["message_id"], judgment=judgment)}
    result = execute(ledger, t, "submit_rubric_evaluation", data,
                     lambda: ledger.formative.propose(a["session_id"], t["id"], data))
    ledger.memory.finish_task(t["id"], {"reply": "Feedback."}, [])
    calc = review(ledger, a, result.data["proposal_ref"])["calculation_at_review"]
    assert calc["skills"][0]["dimensions"][0]["value"] == value
    assert calc["composite"] is None


def test_partial_dimension_and_high_uncertainty_stay_unknown(ledger):
    a = attempt(ledger); bind(ledger, a)
    t = task(ledger, a)
    rs = ratings(t["message_id"])[:2]
    rs[0]["uncertainty"] = "high"
    data = {"rubric_hash": ledger.formative.current["revision_hash"], "skill_id": "web.authorization", "ratings": rs}
    result = execute(ledger, t, "submit_rubric_evaluation", data,
                     lambda: ledger.formative.propose(a["session_id"], t["id"], data))
    ledger.memory.finish_task(t["id"], {"reply": "Feedback."}, [])
    calc = review(ledger, a, result.data["proposal_ref"])["calculation_at_review"]
    assert calc["skills"][0]["assessed_weight_percent"] == 0
    assert calc["skills"][0]["reviewed_criterion_count"] == 1
    assert all(d["value"] is None for d in calc["skills"][0]["dimensions"])


def test_proposal_retries_and_review_retries_do_not_inflate_evidence(ledger):
    a = attempt(ledger); bind(ledger, a)
    result, t, data = propose(ledger, a, finish=False)
    repeated = execute(ledger, t, "submit_rubric_evaluation", data,
                       lambda: ledger.formative.propose(a["session_id"], t["id"], data, model_id="test-model"))
    assert repeated.data["proposal_ref"] == result.data["proposal_ref"]
    ledger.memory.finish_task(t["id"], {"reply": "Feedback."}, [])
    first = review(ledger, a, result.data["proposal_ref"])
    assert review(ledger, a, result.data["proposal_ref"]) == first
    assert len(view(ledger, a)["reviews"]) == 1
    assert view(ledger, a)["calculation"]["skills"][0]["reviewed_criterion_count"] == 3
    with pytest.raises(MemoryConflict, match="reused"):
        review(ledger, a, result.data["proposal_ref"], decision="reject")


def test_corrections_append_and_can_reduce_or_withdraw_feedback(ledger):
    a = attempt(ledger); bind(ledger, a)
    result, _, _ = propose(ledger, a)
    pid = result.data["proposal_ref"]
    first = review(ledger, a, pid)
    with pytest.raises(MemoryConflict, match="supersede"):
        review(ledger, a, pid, request_id="correction", decision="reject")
    correction = review(ledger, a, pid, request_id="correction", decision="reject", supersedes=first["review_ref"])
    assert correction["calculation_at_review"]["skills"][0]["reviewed_criterion_count"] == 0
    state = view(ledger, a)
    assert len(state["reviews"]) == 2
    assert state["reviews"][0]["calculation_at_review"]["skills"][0]["assessed_weight_percent"] == 30
    assert state["calculation"]["skills"][0]["assessed_weight_percent"] == 0


def test_multiple_representations_of_one_performance_are_not_averaged(ledger):
    a = attempt(ledger); bind(ledger, a)
    first, _, _ = propose(ledger, a)
    review(ledger, a, first.data["proposal_ref"])
    t = task(ledger, a, "another-turn")
    data = {"rubric_hash": ledger.formative.current["revision_hash"], "skill_id": "web.authorization",
            "ratings": ratings(t["message_id"], judgment="partial")}
    result = execute(ledger, t, "submit_rubric_evaluation", data,
                     lambda: ledger.formative.propose(a["session_id"], t["id"], data))
    ledger.memory.finish_task(t["id"], {"reply": "Feedback."}, [])
    calc = review(ledger, a, result.data["proposal_ref"], request_id="review-2")["calculation_at_review"]
    assert calc["skills"][0]["reviewed_criterion_count"] == 3
    assert calc["skills"][0]["dimensions"][0]["value"] == 50  # not 75


@pytest.mark.parametrize("change", [
    {"skill_id": "web.http"}, {"rubric_hash": "0" * 64},
    {"ratings": [{"criterion_id": "independence", "judgment": "demonstrated", "rationale": "Fake",
                  "evidence_refs": ["invented"], "uncertainty": "low"}]},
])
def test_service_rejects_forged_or_out_of_scope_ratings(ledger, change):
    a = attempt(ledger); bind(ledger, a)
    result, _, _ = propose(ledger, a, changes=change)
    assert result.status == "denied"
    assert view(ledger, a)["proposals"] == []


@pytest.mark.parametrize("reference", ["invented", "assistant", "other_attempt", "private_artifact"])
def test_only_cited_learner_evidence_from_this_attempt_is_admissible(ledger, reference):
    a = attempt(ledger); bind(ledger, a)
    other = attempt(ledger)
    other_task = task(ledger, other)
    ledger.memory.finish_task(other_task["id"], {"reply": "Other feedback."}, [])
    with learner_operation(ledger.memory, a["session_id"], "attach_artifact"):
        artifact = ledger.add_artifact(a["session_id"], a["id"], {
            "request_id": "private", "title": "Private", "kind": "note",
            "content": "PRIVATE MATERIAL", "reviewed_for_secrets": True,
        })
    previous = task(ledger, a, "previous")
    ledger.memory.finish_task(previous["id"], {"reply": "ASSISTANT HINT"}, [])
    with ledger.memory.connect() as db:
        assistant = db.execute("SELECT id FROM messages WHERE task_id=? AND role='assistant'", (previous["id"],)).fetchone()[0]
    ref = {"invented": "invented", "assistant": assistant, "other_attempt": other_task["message_id"],
           "private_artifact": artifact["id"]}[reference]
    result, _, _ = propose(ledger, a, changes={"ratings": ratings(ref)})
    assert result.status == "denied" and not view(ledger, a)["proposals"]


def test_evidence_integrity_is_checked_before_review_and_after_acceptance(ledger):
    a = attempt(ledger); bind(ledger, a)
    result, t, _ = propose(ledger, a)
    review(ledger, a, result.data["proposal_ref"])
    with ledger.memory.connect() as db:
        db.execute("UPDATE messages SET content='Changed after evaluation' WHERE id=?", (t["message_id"],))
    state = view(ledger, a)
    assert state["calculation"]["blocked_reason"] == "evidence_unavailable_or_changed"
    assert state["calculation"]["skills"][0]["reviewed_criterion_count"] == 0
    assert state["reviews"][0]["calculation_at_review"]["skills"][0]["reviewed_criterion_count"] == 3
    with pytest.raises(MemoryConflict, match="changed"):
        review(ledger, a, result.data["proposal_ref"], request_id="again", supersedes=state["reviews"][0]["id"])
    with pytest.raises(MemoryConflict, match="changed"):
        ledger.formative.evidence(a["session_id"], a["id"], t["message_id"])
    review(ledger, a, result.data["proposal_ref"], request_id="reject-broken", decision="reject",
           supersedes=state["reviews"][0]["id"])
    assert view(ledger, a)["calculation"]["blocked_reason"] is None


@pytest.mark.parametrize("outcome", ["infrastructure_failure", "invalid_lab"])
def test_lab_faults_suppress_feedback_not_create_learner_failure(ledger, outcome):
    a = attempt(ledger); bind(ledger, a)
    result, _, _ = propose(ledger, a)
    accepted = review(ledger, a, result.data["proposal_ref"])
    with learner_operation(ledger.memory, a["session_id"], "close_attempt"):
        ledger.close_attempt(a["session_id"], a["id"], {"request_id": "close", "outcome": outcome})
    state = view(ledger, a)
    assert state["calculation"]["blocked_reason"] == "invalid_learning_environment"
    assert all(d["value"] is None for d in state["calculation"]["skills"][0]["dimensions"])
    with pytest.raises(MemoryConflict, match="Invalid labs"):
        review(ledger, a, result.data["proposal_ref"], request_id="again", supersedes=accepted["review_ref"])


def test_agent_cannot_bind_or_accept_evidence_even_inside_read_tool(ledger):
    a = attempt(ledger); bind(ledger, a)
    result, t, _ = propose(ledger, a, finish=False)
    denied = execute(ledger, t, "get_assessment_rubric", {}, lambda: ledger.formative.review(
        a["session_id"], a["id"], {
            "request_id": "forged", "proposal_id": result.data["proposal_ref"],
            "decision": "accept_guided_feedback", "rationale": "forged", "acknowledge_self_review": True,
        },
    ))
    assert denied.status == "denied"
    assert "review_formative_evidence" not in REGISTRY
    assert "bind_formative_rubric" not in REGISTRY
    assert "calculate_proficiency" not in REGISTRY


@pytest.mark.parametrize("status", ["paused", "running", "completed"])
def test_mutation_session_guards_and_cross_session_scope(ledger, status):
    a = attempt(ledger); bind(ledger, a)
    result, _, _ = propose(ledger, a)
    with ledger.memory.connect() as db:
        db.execute("UPDATE sessions SET runtime_status=? WHERE id=?", (status, a["session_id"]))
    with pytest.raises(MemoryConflict, match="waiting guided"):
        review(ledger, a, result.data["proposal_ref"])
    other = attempt(ledger)
    with pytest.raises(KeyError):
        ledger.formative.view(other["session_id"], a["id"])


def test_policy_changes_preserve_historical_rubrics_and_arithmetic(ledger):
    a = attempt(ledger); bind(ledger, a)
    result, _, _ = propose(ledger, a); review(ledger, a, result.data["proposal_ref"])
    original = view(ledger, a)
    data = FeedbackPolicy.bundled().model_dump(mode="json")
    data["review"]["limitations"] += " Additional reviewed limitation."
    with pytest.raises(MemoryConflict, match="cannot be overwritten"):
        LearningEvidence(ledger.memory, feedback_policy=FeedbackPolicy.model_validate(data))
    data["version"] = "guided-feedback-0.2"
    updated = LearningEvidence(ledger.memory, feedback_policy=FeedbackPolicy.model_validate(data))
    assert view(updated, a) == original
    new_attempt = attempt(updated)
    assert view(updated, new_attempt)["available_rubric"]["version"] == "guided-feedback-0.2"
    with learner_operation(updated.memory, a["session_id"], "bind_formative_rubric"):
        with pytest.raises(MemoryConflict, match="immutable"):
            updated.formative.bind(a["session_id"], a["id"], {
                "request_id": "rebind", "rubric_hash": updated.formative.current["revision_hash"],
            })


def test_atomic_review_rollback_and_storage_corruption_detection(ledger, monkeypatch):
    a = attempt(ledger); bind(ledger, a)
    result, _, _ = propose(ledger, a)
    original = ledger.memory._event
    def fail(db, event, *args, **kwargs):
        if event == "FORMATIVE_EVIDENCE_REVIEWED":
            raise RuntimeError("Simulated event failure")
        return original(db, event, *args, **kwargs)
    monkeypatch.setattr(ledger.memory, "_event", fail)
    with pytest.raises(RuntimeError):
        review(ledger, a, result.data["proposal_ref"])
    assert not view(ledger, a)["reviews"]
    with ledger.memory.connect() as db:
        db.execute("UPDATE rubric_proposals SET payload='{}'")
    with pytest.raises(MemoryConflict, match="integrity"):
        view(ledger, a)


def test_schema_v3_upgrade_preserves_existing_rows_and_respects_live_lease(tmp_path):
    path = tmp_path / "learner.db"
    with patch("noesis.memory.MIGRATION_4", ""), patch("noesis.evidence.FormativeEvidence"):
        old = LearningEvidence(MemoryGateway(path))
        a = attempt(old)
    with sqlite3.connect(path) as db:
        assert db.execute("PRAGMA user_version").fetchone()[0] == 3
        tables = [r[0] for r in db.execute("SELECT name FROM sqlite_master WHERE type='table'")]
        before = {t: db.execute(f'SELECT * FROM "{t}" ORDER BY rowid').fetchall() for t in tables}
    with old.memory._exclusive_lease():
        with pytest.raises(RuntimeError, match="active"):
            MemoryGateway(path)
    new = LearningEvidence(MemoryGateway(path))
    assert view(new, a)["status"] == "not_attached"
    with sqlite3.connect(path) as db:
        assert db.execute("PRAGMA user_version").fetchone()[0] == 7
        assert not db.execute("PRAGMA foreign_key_check").fetchall()
        for table in tables:
            rows = db.execute(f'SELECT * FROM "{table}" ORDER BY rowid').fetchall()
            if table == "sessions":
                assert [r[:-1] for r in rows] == before[table]
                assert all(r[-1] is None for r in rows)
            else:
                assert rows == before[table]
    LearningEvidence(MemoryGateway(path))


@pytest.mark.parametrize("extra", [
    {"score": 100}, {"independent_evidence": True}, {"reviewer": "expert"}, {"accepted": True},
])
def test_client_cannot_supply_authoritative_numbers_or_provenance(extra):
    with pytest.raises(ValueError):
        FormativeReview.model_validate({
            "request_id": "fake", "proposal_id": "proposal", "decision": "accept_guided_feedback",
            "rationale": "Fake", "acknowledge_self_review": True, **extra,
        })
    with pytest.raises(ValueError):
        RubricEvaluation.model_validate({
            "rubric_hash": "a" * 64, "skill_id": "web.authorization", "ratings": ratings("message"), **extra,
        })


def test_registered_examiner_tool_serializes_typed_ratings_and_requires_review(ledger, tmp_path):
    a = attempt(ledger); bind(ledger, a); t = task(ledger, a)
    data = {"rubric_hash": ledger.formative.current["revision_hash"], "skill_id": "web.authorization",
            "ratings": ratings(t["message_id"])}
    def model(messages, info):
        if any(isinstance(p, ToolReturnPart) for m in messages for p in m.parts):
            return ModelResponse(parts=[TextPart(content="A proposal was recorded, not accepted.")])
        return ModelResponse(parts=[ToolCallPart("submit_rubric_evaluation", data)])
    team = build_team(FunctionModel(model), enabled_tools={"examiner", "submit_rubric_evaluation"})
    result = team.examiner.run_sync("Review my reasoning", deps=NoesisDeps(
        learner=LearnerStore(tmp_path / "legacy.jsonl"), learning=ledger,
        executor=ToolExecutor(memory=ledger.memory, scope=Scope(session_id=a["session_id"], task_id=t["id"])),
    ))
    returned = [p for m in result.all_messages() for p in m.parts if isinstance(p, ToolReturnPart)]
    assert json.loads(returned[0].content)["status"] == "ok"
    assert len(view(ledger, a)["proposals"]) == 1 and not view(ledger, a)["reviews"]


def test_shared_artifact_manifest_and_missing_blob_are_not_runtime_validation(ledger):
    a = attempt(ledger); bind(ledger, a)
    with learner_operation(ledger.memory, a["session_id"], "attach_artifact"):
        artifact = ledger.add_artifact(a["session_id"], a["id"], {
            "request_id": "shared", "title": "My reasoning", "kind": "observation",
            "content": "A claimed observation—not verified telemetry.",
            "reviewed_for_secrets": True, "share_with_agents": True,
        })
    result, _, _ = propose(ledger, a, changes={"ratings": ratings(artifact["id"])})
    assert result.status == "ok"
    state = view(ledger, a)
    assert state["proposals"][0]["evidence_manifest"][0]["sha256"] == artifact["digest"]
    reviewed = review(ledger, a, result.data["proposal_ref"])
    assert not reviewed["calculation_at_review"]["correctness_verified"]
    (ledger.blobs.root / artifact["digest"]).write_text("CORRUPTED", encoding="utf-8")
    assert view(ledger, a)["calculation"]["blocked_reason"] == "evidence_unavailable_or_changed"


@pytest.mark.parametrize("role", ["main", "mentor", "archivist"])
def test_only_examiner_can_propose_rubric_judgments(ledger, role):
    a = attempt(ledger); bind(ledger, a); t = task(ledger, a)
    data = {"rubric_hash": ledger.formative.current["revision_hash"], "skill_id": "web.authorization",
            "ratings": ratings(t["message_id"])}
    result = execute(ledger, t, "submit_rubric_evaluation", data,
                     lambda: pytest.fail("Unauthorized operation ran"), role=role)
    assert result.status == "denied"


def test_rubric_tool_excludes_prior_judgments_and_self_review_rationales(ledger):
    a = attempt(ledger); bind(ledger, a)
    result, _, _ = propose(ledger, a)
    review(ledger, a, result.data["proposal_ref"], rationale="PRIVATE REVIEW RATIONALE")
    t = task(ledger, a, "read-rubric")
    result = execute(ledger, t, "get_assessment_rubric", {},
                     lambda: ledger.formative.rubric_for_task(a["session_id"], t["id"]))
    assert result.status == "ok"
    assert "PRIVATE REVIEW RATIONALE" not in result.model_dump_json()
    assert "reviews" not in result.data and "proposals" not in result.data


def test_unavailable_ontology_and_stale_rubric_references_are_not_attached(ledger, tmp_path):
    a = attempt(ledger)
    with learner_operation(ledger.memory, a["session_id"], "bind_formative_rubric"):
        with pytest.raises(MemoryConflict, match="changed"):
            ledger.formative.bind(a["session_id"], a["id"], {"request_id": "stale", "rubric_hash": "0" * 64})
    skills = SkillCatalog.bundled().model_dump()
    skills["version"] = "web-0.2"
    newer = LearningEvidence(MemoryGateway(tmp_path / "new-ontology.db"), SkillCatalog.model_validate(skills))
    new_attempt = attempt(newer)
    assert view(newer, new_attempt)["available_rubric"] is None
    assert newer.formative.current is None


def test_restore_and_idempotent_review_replay_do_not_need_a_live_model(ledger):
    a = attempt(ledger); bind(ledger, a)
    result, _, _ = propose(ledger, a)
    first = review(ledger, a, result.data["proposal_ref"])
    newer = LearningEvidence(MemoryGateway(ledger.memory.path))
    original = view(ledger, a)
    assert view(newer, a) == original
    with newer.memory.connect() as db:
        db.execute("UPDATE sessions SET runtime_status='paused' WHERE id=?", (a["session_id"],))
    assert review(newer, a, result.data["proposal_ref"]) == first
    assert len(view(newer, a)["reviews"]) == 1


@pytest.mark.parametrize("value", [False, 1, "true"])
def test_self_review_acknowledgment_must_be_explicit(value):
    with pytest.raises(ValueError):
        FormativeReview.model_validate({
            "request_id": "test", "proposal_id": "proposal", "decision": "reject",
            "rationale": "Unsupported judgment", "acknowledge_self_review": value,
        })


def test_snapshot_and_duplicate_criterion_contracts_reject_corruption(ledger):
    record = ledger.formative.current
    assert checked_snapshot(encoded(record)) == record
    modified = record | {"revision_hash": "0" * 64}
    with pytest.raises(ValueError, match="hash"):
        checked_snapshot(encoded(modified))
    rs = ratings("message")
    with pytest.raises(ValueError, match="once"):
        RubricEvaluation.model_validate({
            "rubric_hash": record["revision_hash"], "skill_id": "web.authorization", "ratings": [rs[0], rs[0]],
        })


def test_new_proposal_tool_honors_existing_evaluation_recording_opt_out():
    assert "submit_rubric_evaluation" not in resolve_enabled_tools({"record_assessment": False})
    assert "submit_rubric_evaluation" not in resolve_enabled_tools({"submit_answer_evaluation": False})
    assert "submit_rubric_evaluation" in resolve_enabled_tools({
        "submit_answer_evaluation": False, "submit_rubric_evaluation": True,
    })


def test_effective_calculation_inputs_are_bounded_and_saved_history_is_accessible(ledger):
    a = attempt(ledger); bind(ledger, a)
    result, _, _ = propose(ledger, a)
    first = review(ledger, a, result.data["proposal_ref"])
    latest = first
    for index in range(5):
        latest = review(ledger, a, result.data["proposal_ref"], request_id=f"revision-{index}",
                        supersedes=latest["review_ref"], rationale=f"Explicit correction {index}")
    assert len(latest["calculation_at_review"]["inputs"]["decisions"]) == 3
    assert all(d["review_ref"] == latest["review_ref"] for d in latest["calculation_at_review"]["inputs"]["decisions"])
    saved = ledger.formative.saved_review(a["session_id"], a["id"], first["review_ref"])
    assert saved["calculation_at_review"] == first["calculation_at_review"]
    assert "inputs" not in view(ledger, a)["reviews"][0]["calculation_at_review"]
    other = attempt(ledger)
    with pytest.raises(KeyError):
        ledger.formative.saved_review(other["session_id"], other["id"], first["review_ref"])


def test_formative_api_has_strict_learner_contract_and_no_proposal_endpoint(tmp_path):
    with TestClient(create_app(Settings(data_dir=tmp_path))) as client:
        ledger = client.app.state.learning
        a = attempt(ledger)
        base = f"/api/sessions/{a['session_id']}/attempts/{a['id']}/formative"
        available = client.get(base).json()["available_rubric"]
        binding = {"request_id": "bind", "rubric_hash": available["revision_hash"]}
        assert client.post(base + "/rubric", json=binding).status_code == 200
        proposal, t, _ = propose(ledger, a)
        data = {
            "request_id": "review", "proposal_id": proposal.data["proposal_ref"],
            "decision": "accept_guided_feedback", "rationale": "I reviewed the actual cited reasoning.",
            "acknowledge_self_review": True,
        }
        for extras in ({"score": 100}, {"acknowledge_self_review": 1}, {"reviewer": "expert"}):
            assert client.post(base + "/reviews", json=data | extras).status_code == 422
        response = client.post(base + "/reviews", json=data)
        assert response.status_code == 201, response.text
        assert not response.json()["proficiency_changed"]
        assert client.get(base + "/evidence/" + t["message_id"]).json()["trust"] == "untrusted_learner_data"
        assert client.get(base + "/evidence/missing").status_code == 404
        assert client.post(base + "/proposals", json={}).status_code in {404, 405}
        restored = client.get(base).json()
        assert restored["calculation"]["skills"][0]["assessed_weight_percent"] == 30
        saved = client.get(base + "/reviews/" + response.json()["review_ref"])
        assert saved.status_code == 200
        assert saved.json()["calculation_at_review"]["inputs"]
        assert client.get(base + "/reviews/missing").status_code == 404
        assert client.get("/api/skills/profile").json()["skills"][0]["proficiency"] is None
