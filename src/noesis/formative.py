"""Scoped proposal/review ledger for low-stakes guided feedback.

Admissibility is deterministic; semantic correctness is not. Learner review
never becomes independent validation, a qualified lab result or a skill score.
"""

import hashlib
import json
from typing import TYPE_CHECKING

from .artifacts import ArtifactIntegrityError
from .challenges import content_hash
from .contracts import execution_identity
from .formative_contracts import FormativeReview, RubricBinding, RubricEvaluation
from .formative_policy import FeedbackPolicy, calculate, checked_snapshot, snapshot
from .memory import MemoryConflict, encoded, identifier, now
from .skills import SkillCatalog

if TYPE_CHECKING:
    from .evidence import LearningEvidence


def sealed(record):
    return record | {"record_hash": content_hash(record)}


def checked_record(payload):
    try:
        record = json.loads(payload)
        if record["record_hash"] != content_hash({k: v for k, v in record.items() if k != "record_hash"}):
            raise ValueError("Record hash mismatch.")
        return record
    except (KeyError, ValueError, TypeError):
        raise MemoryConflict("Formative record integrity could not be verified.") from None


class FormativeEvidence:
    def __init__(self, learning: "LearningEvidence", policy: FeedbackPolicy | None = None):
        self.learning = learning
        self.memory = learning.memory
        self.policy = policy or FeedbackPolicy.bundled()
        self.current = None
        with self.memory.connect() as db:
            row = db.execute("SELECT payload FROM ontology_snapshots WHERE version=?",
                             (self.policy.ontology_version,)).fetchone()
            if row:
                self.current = snapshot(self.policy, SkillCatalog.model_validate_json(row["payload"]))
                previous = db.execute("SELECT payload FROM rubric_snapshots WHERE version=?",
                                      (self.policy.version,)).fetchone()
                if previous and previous["payload"] != encoded(self.current):
                    raise MemoryConflict("A rubric/policy version cannot be overwritten. Publish a new version.")
                db.execute("INSERT OR IGNORE INTO rubric_snapshots VALUES (?, ?, ?)",
                           (self.current["revision_hash"], self.policy.version, encoded(self.current)))

    def _bound(self, db, attempt_id):
        row = db.execute(
            "SELECT s.payload FROM attempt_rubrics b JOIN rubric_snapshots s USING(revision_hash) "
            "WHERE b.attempt_id=?", (attempt_id,),
        ).fetchone()
        if not row:
            return None
        try:
            return checked_snapshot(row["payload"])
        except (KeyError, ValueError, TypeError):
            raise MemoryConflict("Rubric snapshot integrity could not be verified.") from None

    def _applicable(self, attempt):
        return self.current is not None and attempt["ontology_version"] == self.policy.ontology_version

    @staticmethod
    def _rubric(record, attempt):
        selected = json.loads(attempt["skill_ids"])
        return {
            "revision_hash": record["revision_hash"], **record["policy"],
            "skills": [s for s in record["ontology"]["skills"] if s["id"] in selected],
            "independent_assessment": False, "solution_material": False,
        }

    def bind(self, session_id, attempt_id, submission):
        data = RubricBinding.model_validate(submission).model_dump()
        digest = content_hash(data)
        with self.memory.connect() as db:
            self.learning._require_identity(session_id, "bind_formative_rubric")
            attempt = self.learning._attempt(db, session_id, attempt_id)
            previous = db.execute("SELECT * FROM attempt_rubrics WHERE attempt_id=?", (attempt_id,)).fetchone()
            if previous:
                if previous["request_id"] != data["request_id"] or previous["input_hash"] != digest:
                    raise MemoryConflict("This attempt already has an immutable formative rubric.")
                return self._view(db, attempt)
            self.learning._learner(db, session_id, "bind_formative_rubric")
            if not self._applicable(attempt) or data["rubric_hash"] != self.current["revision_hash"]:
                raise MemoryConflict("Rubric unavailable or changed. Refresh before attaching it.")
            db.execute("INSERT INTO attempt_rubrics VALUES (?, ?, ?, ?, ?)",
                       (attempt_id, data["rubric_hash"], data["request_id"], digest, now()))
            self.memory._event(db, "FORMATIVE_RUBRIC_BOUND", session_id, actor="learner",
                               payload={"attempt_ref": attempt_id, "rubric_hash": data["rubric_hash"],
                                        "proficiency_changed": False})
            return self._view(db, attempt)

    def _task_attempt(self, db, session_id, task_id, tool, roles):
        caller = execution_identity.get()
        if (
            not caller or caller.role not in roles or caller.tool != tool
            or caller.learner_id != self.memory.learner_id
            or caller.session_id != session_id or caller.task_id != task_id
        ):
            raise MemoryConflict("A scoped formative capability is required.")
        session = self.memory._active(db, session_id, task_id)
        if session["mode"] != "guided":
            raise MemoryConflict("Formative rubrics are available only in guided mode.")
        task = self.memory._task(db, task_id)
        if not task["attempt_id"]:
            raise MemoryConflict("A guided attempt is required.")
        return self.learning._attempt(db, session_id, task["attempt_id"], active=True)

    def rubric_for_task(self, session_id, task_id):
        with self.memory.connect() as db:
            attempt = self._task_attempt(db, session_id, task_id, "get_assessment_rubric",
                                         {"main", "mentor", "examiner"})
            record = self._bound(db, attempt["id"])
            return {"status": "attached", "rubric": self._rubric(record, attempt)} if record else {
                "status": "not_attached", "message": "The learner can attach a formative rubric in Learning record.",
            }

    def _evidence(self, db, attempt, ref):
        row = db.execute(
            "SELECT m.content, m.task_id FROM messages m JOIN tasks t ON t.id=m.task_id "
            "WHERE m.id=? AND m.session_id=? AND m.role='learner' AND t.attempt_id=?",
            (ref, attempt["session_id"], attempt["id"]),
        ).fetchone()
        if row:
            text, kind, task_id = row["content"], "learner_message", row["task_id"]
        else:
            row = db.execute(
                "SELECT * FROM artifacts WHERE id=? AND session_id=? AND attempt_id=? AND share_with_agents=1",
                (ref, attempt["session_id"], attempt["id"]),
            ).fetchone()
            if not row:
                raise MemoryConflict("Evidence must be a learner message or explicitly shared artifact from this attempt.")
            try:
                text = self.learning.blobs.read(row["digest"], row["size"])
            except (ArtifactIntegrityError, OSError):
                raise MemoryConflict("Evidence integrity could not be verified.") from None
            kind, task_id = "shared_artifact", None
        manifest = {"ref": ref, "kind": kind, "task_ref": task_id,
                    "sha256": hashlib.sha256(text.encode()).hexdigest(), "size": len(text.encode())}
        return manifest, text

    def propose(self, session_id, task_id, submission, *, model_id=None):
        data = RubricEvaluation.model_validate(submission).model_dump(mode="json")
        with self.memory.connect() as db:
            attempt = self._task_attempt(db, session_id, task_id, "submit_rubric_evaluation", {"examiner"})
            record = self._bound(db, attempt["id"])
            if not record or record["revision_hash"] != data["rubric_hash"]:
                raise MemoryConflict("A matching attached rubric is required.")
            if data["skill_id"] not in json.loads(attempt["skill_ids"]):
                raise MemoryConflict("Competency must belong to this attempt.")
            allowed = {c["id"] for c in record["policy"]["criteria"]}
            if any(r["criterion_id"] not in allowed for r in data["ratings"]):
                raise MemoryConflict("Unknown rubric criterion.")
            refs = sorted({ref for rating in data["ratings"] for ref in rating["evidence_refs"]})
            manifests = [self._evidence(db, attempt, ref)[0] for ref in refs]
            value = {
                "submission": data, "attempt_ref": attempt["id"], "ontology_version": attempt["ontology_version"],
                "evidence_manifest": manifests, "evaluator": {"role": "examiner", "model": model_id},
                "validation_status": "proposed", "correctness_verified": False,
            }
            digest = content_hash(value)
            previous = db.execute("SELECT id FROM rubric_proposals WHERE task_id=? AND input_hash=?",
                                  (task_id, digest)).fetchone()
            if previous:
                return {"proposal_ref": previous["id"], "validation_status": "proposed", "proficiency_changed": False}
            if db.execute("SELECT COUNT(*) FROM rubric_proposals WHERE attempt_id=?", (attempt["id"],)).fetchone()[0] >= 100:
                raise MemoryConflict("This attempt has reached its formative proposal limit.")
            proposal_id = identifier("rubric_proposal")
            db.execute("INSERT INTO rubric_proposals VALUES (?, ?, ?, ?, ?, ?, ?)",
                       (proposal_id, session_id, attempt["id"], task_id, digest, encoded(sealed(value)), now()))
            self.memory._event(db, "RUBRIC_EVALUATION_PROPOSED", session_id, task_id=task_id, actor="examiner",
                               payload={"proposal_ref": proposal_id, "attempt_ref": attempt["id"],
                                        "rubric_hash": data["rubric_hash"], "evidence_refs": refs})
            return {"proposal_ref": proposal_id, "validation_status": "proposed", "proficiency_changed": False}

    def _proposals(self, db, attempt_id):
        return [{
            "id": row["id"], "task_ref": row["task_id"], "created_at": row["created_at"],
            **checked_record(row["payload"]),
        } for row in db.execute("SELECT * FROM rubric_proposals WHERE attempt_id=? ORDER BY rowid", (attempt_id,))]

    def _reviews(self, db, attempt_id):
        return [{"id": row["id"], "created_at": row["created_at"], **checked_record(row["payload"])}
                for row in db.execute("SELECT * FROM formative_reviews WHERE attempt_id=? ORDER BY rowid", (attempt_id,))]

    def _calculation(self, db, attempt, record, proposals, reviews):
        by_id = {p["id"]: p for p in proposals}
        decisions = []
        effective = {}
        for review in reviews:
            proposal = by_id[review["submission"]["proposal_id"]]
            if review["proposal_hash"] != proposal["record_hash"]:
                raise MemoryConflict("Reviewed proposal integrity could not be verified.")
            decision = {
                "skill_id": proposal["submission"]["skill_id"], "ratings": proposal["submission"]["ratings"],
                "review_ref": review["id"], "proposal_ref": proposal["id"],
                "accepted": review["submission"]["decision"] == "accept_guided_feedback",
                "evidence_manifest": proposal["evidence_manifest"],
            }
            decisions.append(decision)
            for rating in decision["ratings"]:
                effective[(decision["skill_id"], rating["criterion_id"])] = decision
        blocked = None
        for proposal_id in {d["proposal_ref"] for d in effective.values() if d["accepted"]}:
            try:
                for manifest in by_id[proposal_id]["evidence_manifest"]:
                    if self._evidence(db, attempt, manifest["ref"])[0] != manifest:
                        raise MemoryConflict("Evidence changed.")
            except MemoryConflict:
                blocked = "evidence_unavailable_or_changed"
        return calculate(record, json.loads(attempt["skill_ids"]), decisions,
                         outcome=attempt["outcome"], blocked_reason=blocked)

    def review(self, session_id, attempt_id, submission):
        data = FormativeReview.model_validate(submission).model_dump()
        digest = content_hash({"attempt_id": attempt_id, **data})
        with self.memory.connect() as db:
            self.learning._require_identity(session_id, "review_formative_evidence")
            attempt = self.learning._attempt(db, session_id, attempt_id)
            previous = db.execute("SELECT * FROM formative_reviews WHERE session_id=? AND request_id=?",
                                  (session_id, data["request_id"])).fetchone()
            if previous:
                if previous["input_hash"] != digest:
                    raise MemoryConflict("Review request ID was reused with different input.")
                return {"review_ref": previous["id"], **checked_record(previous["payload"])}
            self.learning._learner(db, session_id, "review_formative_evidence")
            record = self._bound(db, attempt_id)
            proposals = self._proposals(db, attempt_id)
            proposal = next((p for p in proposals if p["id"] == data["proposal_id"]), None)
            if not record or not proposal:
                raise MemoryConflict("A proposal from this rubric-bound attempt is required.")
            reviews = self._reviews(db, attempt_id)
            prior = next((r for r in reversed(reviews) if r["submission"]["proposal_id"] == proposal["id"]), None)
            if data["supersedes"] != (prior["id"] if prior else None):
                raise MemoryConflict("Review history changed. Refresh and explicitly supersede its latest review.")
            if len(reviews) >= 300:
                raise MemoryConflict("This attempt has reached its formative review limit.")
            if data["decision"] == "accept_guided_feedback":
                if attempt["outcome"] in record["policy"]["excluded_outcomes"]:
                    raise MemoryConflict("Invalid labs and infrastructure failures cannot establish learner failure.")
                for manifest in proposal["evidence_manifest"]:
                    if self._evidence(db, attempt, manifest["ref"])[0] != manifest:
                        raise MemoryConflict("Evidence changed since the proposal.")
            review_id = identifier("formative_review")
            value = {
                "submission": data, "proposal_hash": proposal["record_hash"],
                "rubric_hash": record["revision_hash"], "reviewer": "learner_self_review",
                "correctness_verified": False, "independent_evidence": False, "proficiency_changed": False,
                "outcome_at_review": attempt["outcome"],
                "assistance_count_at_review": db.execute(
                    "SELECT COUNT(*) FROM hint_events WHERE attempt_id=?", (attempt_id,),
                ).fetchone()[0],
            }
            # Preserve a reproducible calculation at review time. Later reads
            # also recheck current integrity/outcome without rewriting history.
            calculation = self._calculation(db, attempt, record, proposals,
                                             [*reviews, {"id": review_id, **value}])
            value["calculation_at_review"] = calculation
            value = sealed(value)
            db.execute("INSERT INTO formative_reviews VALUES (?, ?, ?, ?, ?, ?, ?, ?)",
                       (review_id, session_id, attempt_id, proposal["id"], data["request_id"], digest, encoded(value), now()))
            self.memory._event(db, "FORMATIVE_EVIDENCE_REVIEWED", session_id, actor="learner",
                               payload={"review_ref": review_id, "proposal_ref": proposal["id"],
                                        "attempt_ref": attempt_id, "decision": data["decision"],
                                        "calculation_input_hash": calculation["input_hash"],
                                        "proficiency_changed": False, "independent_evidence": False})
            return {"review_ref": review_id, **value}

    def _view(self, db, attempt):
        record = self._bound(db, attempt["id"])
        proposals, reviews = self._proposals(db, attempt["id"]), self._reviews(db, attempt["id"])
        return {
            "attempt_ref": attempt["id"], "status": "attached" if record else "not_attached",
            "rubric": self._rubric(record, attempt) if record else None,
            "available_rubric": self._rubric(self.current, attempt) if not record and self._applicable(attempt) else None,
            "proposals": proposals, "reviews": [{
                **review, "calculation_at_review": {
                    key: value for key, value in review["calculation_at_review"].items() if key != "inputs"
                },
            } for review in reviews],
            "calculation": self._calculation(db, attempt, record, proposals, reviews) if record else None,
            "proficiency": None, "independent_evidence": False,
        }

    def view(self, session_id, attempt_id):
        with self.memory.read_connect() as db:
            return self._view(db, self.learning._attempt(db, session_id, attempt_id))

    def evidence(self, session_id, attempt_id, ref):
        with self.memory.connect() as db:
            attempt = self.learning._attempt(db, session_id, attempt_id)
            manifests = [m for p in self._proposals(db, attempt_id) for m in p["evidence_manifest"] if m["ref"] == ref]
            if not manifests:
                raise KeyError("No such formative evidence reference.")
            manifest, text = self._evidence(db, attempt, ref)
            if any(manifest != original for original in manifests):
                raise MemoryConflict("Evidence changed since evaluation.")
            return {"manifest": manifest, "content": text, "trust": "untrusted_learner_data"}

    def saved_review(self, session_id, attempt_id, review_id):
        with self.memory.connect() as db:
            self.learning._attempt(db, session_id, attempt_id)
            review = next((r for r in self._reviews(db, attempt_id) if r["id"] == review_id), None)
            if review is None:
                raise KeyError("Formative review not found.")
            return review
