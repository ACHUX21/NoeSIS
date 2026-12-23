"""Competency evidence coverage: unknown evidence, not invented proficiency."""

import json
from pathlib import Path

import pytest
from fastapi.testclient import TestClient

from noesis.challenges import content_hash
from noesis.config import Settings
from noesis.evidence import LearningEvidence, learner_operation
from noesis.evidence_contracts import ArtifactSubmission, AttemptStart, ExposureSubmission
from noesis.formative import sealed
from noesis.memory import MemoryConflict, MemoryGateway, encoded, now
from noesis.web import create_app

SECRETS = (
    "SECRET_GOAL", "SECRET_ATTEMPT_TITLE", "SECRET_OBJECTIVE", "SECRET_ARTIFACT_TITLE",
    "SECRET_ARTIFACT_BODY", "SECRET_EXPOSURE_NOTES", "SECRET_HINT", "SECRET_CANDIDATE",
    "SECRET_PROPOSAL_RATIONALE", "SECRET_REVIEW_RATIONALE",
)


def seed_rich_learner(path: Path):
    path.parent.mkdir(parents=True, exist_ok=True, mode=0o700)
    learning = LearningEvidence(MemoryGateway(path))
    sid = learning.memory.create_session("SECRET_GOAL")["id"]
    with learner_operation(learning.memory, sid, "start_attempt"):
        attempt = learning.start_attempt(sid, AttemptStart(
            request_id="attempt-skill", title="SECRET_ATTEMPT_TITLE",
            challenge_key="manual:skills-evidence-fixture", challenge_version="v1",
            objective="SECRET_OBJECTIVE", skill_ids=["web.client.xss"],
            prior_exposure="unknown", authorized=True,
        ))
    with learner_operation(learning.memory, sid, "attach_artifact"):
        learning.add_artifact(sid, attempt["id"], ArtifactSubmission(
            request_id="artifact-skill", title="SECRET_ARTIFACT_TITLE", kind="observation",
            content="SECRET_ARTIFACT_BODY", reviewed_for_secrets=True, share_with_agents=False,
        ))
    with learner_operation(learning.memory, sid, "record_exposure"):
        learning.add_exposure(sid, attempt["id"], ExposureSubmission(
            request_id="exposure-skill", kind="external_assistance",
            notes="SECRET_EXPOSURE_NOTES",
        ))

    record = learning.formative.current
    policy = learning.formative.policy
    proposal_id = "proposal_skill_fixture"
    review_id = "review_skill_fixture"
    candidate_id = "archive_" + "a" * 32
    live_id = "live_" + "a" * 32
    task_id = "task_skill_fixture"
    candidate = {
        "title": "SECRET_CANDIDATE", "path": "ctfs/X/2026/web/x",
        "revision": learning.catalog.version, "skill_id": "web.client.xss",
        "description": "Disposable evidence fixture.", "source_files": ["app.py"],
    }
    proposal = sealed({
        "submission": {
            "skill_id": "web.client.xss", "rubric_hash": record["revision_hash"],
            "ratings": [{
                "criterion_id": criterion.id, "judgment": "demonstrated",
                "uncertainty": "low", "evidence_refs": [],
                "rationale": "SECRET_PROPOSAL_RATIONALE",
            } for criterion in policy.criteria],
        },
        "attempt_ref": attempt["id"], "ontology_version": learning.catalog.version,
        "evidence_manifest": [], "evaluator": {"role": "examiner", "model": "test"},
        "validation_status": "proposed", "correctness_verified": False,
        "rationale": "SECRET_PROPOSAL_RATIONALE",
    })
    review = sealed({
        "submission": {
            "request_id": "review-skill", "proposal_id": proposal_id,
            "decision": "accept_guided_feedback", "rationale": "SECRET_REVIEW_RATIONALE",
            "supersedes": None, "acknowledge_self_review": True,
        },
        "proposal_hash": proposal["record_hash"], "rubric_hash": record["revision_hash"],
        "reviewer": "learner_self_review", "correctness_verified": False,
        "independent_evidence": False, "proficiency_changed": False,
        "outcome_at_review": None, "assistance_count_at_review": 1,
        "calculation_at_review": {
            "skills": [{
                "skill_id": "web.client.xss", "composite": None, "proficiency": None,
                "criteria": [{
                    "id": criterion.id, "status": "reviewed_guided_feedback", "value": 100,
                } for criterion in policy.criteria],
            }],
            "rationale": "SECRET_REVIEW_RATIONALE",
        },
    })
    with learning.memory.connect() as db:
        stamp = now()
        db.execute(
            "INSERT INTO tasks (id, session_id, request_id, input_hash, message_id, status, "
            "result, error_code, created_at, updated_at, attempt_id) VALUES (?,?,?,?,?,?,?,?,?,?,?)",
            (task_id, sid, "task-skill", "task-hash", "message-skill", "completed",
             None, None, stamp, stamp, attempt["id"]),
        )
        db.execute(
            "INSERT INTO hint_events VALUES (?,?,?,?,?,?,?,?,?,?,?,?)",
            ("hint_skill_fixture", sid, task_id, attempt["id"], "main", "main",
             "SECRET_HINT", "SECRET_HINT", "a" * 64, "complete", None, stamp),
        )
        db.execute(
            "INSERT INTO archive_candidates (id, session_id, task_id, payload, created_at, batch_id) "
            "VALUES (?,?,?,?,?,?)",
            (candidate_id, sid, task_id, encoded({
                **candidate, "snapshot_hash": content_hash(candidate),
            }), stamp, "batch-skill"),
        )
        db.execute(
            "INSERT INTO live_ctfs (id, session_id, attempt_id, candidate_id, request_id, input_hash, "
            "status, lab_status, lab_url, expires_at, launch_request_id, created_at, auto_prepare, completed_at) "
            "VALUES (?,?,?,?,?,?,?,?,?,?,?,?,?,?)",
            (live_id, sid, attempt["id"], candidate_id, "live-skill", "live-hash",
             "solved", "stopped", None, None, None, stamp, 1, stamp),
        )
        db.execute("INSERT OR IGNORE INTO rubric_snapshots VALUES (?,?,?)",
                   (record["revision_hash"], policy.version, encoded(record)))
        db.execute("INSERT INTO attempt_rubrics VALUES (?,?,?,?,?)",
                   (attempt["id"], record["revision_hash"], "rubric-skill", "rubric-hash", stamp))
        db.execute("INSERT INTO rubric_proposals VALUES (?,?,?,?,?,?,?)",
                   (proposal_id, sid, attempt["id"], task_id, "proposal-hash", encoded(proposal), stamp))
        db.execute("INSERT INTO formative_reviews VALUES (?,?,?,?,?,?,?,?)",
                   (review_id, sid, attempt["id"], proposal_id, "review-skill",
                    "review-hash", encoded(review), stamp))
    return learning, sid, attempt


def test_empty_skill_workspace_marks_all_unknown_not_zero(tmp_path):
    learning = LearningEvidence(MemoryGateway(tmp_path / "learner.db"))
    overview = learning.skill_workspace.overview()
    assert overview["policy"]["unknown_means"] == "unknown_not_zero"
    assert overview["policy"]["score_kind"] == "evidence_coverage_not_skill_score"
    assert overview["summary"]["proficiency"] is None
    assert overview["summary"]["independent_assessments"] == 0
    assert overview["summary"]["skills_without_recorded_evidence"] == overview["summary"]["observable_skills"]
    assert all(skill["proficiency"] is None and skill["assessment_status"] == "unassessed"
               for skill in overview["skills"])
    assert all(skill["evidence_class"] == "no_evidence_recorded" for skill in overview["skills"])
    assert any(gap["code"] == "independent_assessment_unavailable" for gap in overview["system_gaps"])
    assert overview["recommended_next"][0]["skill_id"] == "web.http"
    assert "difficulty" not in overview["recommended_next"][0]["reason"].casefold()


def test_skill_workspace_counts_records_without_scores_or_private_text(tmp_path):
    learning, _, _ = seed_rich_learner(tmp_path / "learner.db")
    overview = learning.skill_workspace.overview()
    xss = next(skill for skill in overview["skills"] if skill["id"] == "web.client.xss")
    activity = xss["activity"]
    assert activity["guided_attempts"] == 1
    assert activity["artifacts"] >= 1 and activity["exposures"] >= 1
    assert activity["assistance_records"] == 1
    assert activity["assisted_solves"] == 1
    assert activity["formative_rubrics"] == 1
    assert activity["formative_proposals"] == 1
    assert activity["formative_reviews"] == 1
    assert activity["reviewed_feedback_items"] >= 1
    assert xss["evidence_class"] == "learner_reviewed_guided_feedback"
    assert xss["proficiency"] is None and xss["mastery"] == "unassessed"
    assert xss["independent_evidence"] is False and xss["correctness_verified"] is False
    assert any(gap["code"] == "assisted_completion_not_independent" for gap in xss["evidence_gaps"])
    payload = json.dumps(overview)
    assert all(secret not in payload for secret in SECRETS)
    for forbidden in ('"composite":', '"rank":', '"score":', '"score_value":'):
        assert forbidden not in payload
    assert overview["summary"]["independent_assessments"] == 0
    assert overview["summary"]["proficiency"] is None


def test_skill_overview_api_is_read_only_and_excludes_private_evidence(tmp_path):
    settings = Settings(data_dir=tmp_path)
    seed_rich_learner(settings.learner_db_path)
    with TestClient(create_app(settings)) as client:
        response = client.get("/api/skills/overview")
        assert response.status_code == 200, response.text
        body = response.json()
        assert body["summary"]["skills_with_guided_activity"] == 1
        assert body["summary"]["skills_with_feedback_reviews"] == 1
        assert body["policy"]["proficiency"] is None
        assert client.get("/api/skills/profile").status_code == 200
        assert all(secret not in response.text for secret in SECRETS)


def test_skill_workspace_fails_closed_on_tampered_formative_record(tmp_path):
    learning, _, _ = seed_rich_learner(tmp_path / "learner.db")
    with learning.memory.connect() as db:
        db.execute("UPDATE formative_reviews SET payload=?", ('{"tampered":true}',))
    with pytest.raises(MemoryConflict, match="integrity"):
        learning.skill_workspace.overview()
