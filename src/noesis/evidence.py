"""Deterministic learning records. No challenge execution or mastery decisions."""

import hashlib
import json
from contextlib import contextmanager

from .artifacts import ArtifactStore, ArtifactIntegrityError
from .contracts import ExecutionIdentity, execution_identity
from .evidence_contracts import AttemptStart, AttemptClose, ArtifactSubmission, ExposureSubmission
from .memory import MemoryGateway, MemoryConflict, encoded, identifier, now
from .skills import SkillCatalog
from .catalog_service import CatalogService, stored_snapshot
from .formative import FormativeEvidence
from .live_ctfs import LiveCtfs
from .skill_workspace import SkillWorkspace


def fingerprint(value):
    return hashlib.sha256(encoded(value).encode()).hexdigest()


@contextmanager
def learner_operation(memory, session_id, operation):
    """API-owned identity; this is never a registered model tool."""
    token = execution_identity.set(ExecutionIdentity(
        role="learner", tool=operation, learner_id=memory.learner_id,
        session_id=session_id, task_id="",
    ))
    try:
        yield
    finally:
        execution_identity.reset(token)


@contextmanager
def delivery_operation(memory, task):
    token = execution_identity.set(ExecutionIdentity(
        role="runtime", tool="record_assistance", learner_id=memory.learner_id,
        session_id=task["session_id"], task_id=task["id"],
    ))
    try:
        yield
    finally:
        execution_identity.reset(token)


class LearningEvidence:
    def __init__(self, memory: MemoryGateway, catalog: SkillCatalog | None = None, *, challenges=None, feedback_policy=None):
        self.memory = memory
        self.catalog = catalog or SkillCatalog.bundled()
        self.blobs = ArtifactStore(memory.path.parent / "artifacts")
        with memory.connect() as db:
            previous = db.execute(
                "SELECT content_hash FROM ontology_snapshots WHERE version=?", (self.catalog.version,),
            ).fetchone()
            if previous and previous["content_hash"] != self.catalog.content_hash:
                raise MemoryConflict("A competency version cannot be overwritten with different definitions.")
            db.execute("INSERT OR IGNORE INTO ontology_snapshots VALUES (?, ?, ?)",
                       (self.catalog.version, self.catalog.content_hash, encoded(self.catalog.model_dump())))
        self.challenges = CatalogService(self, challenges)
        self.formative = FormativeEvidence(self, feedback_policy)
        self.lives = LiveCtfs(self)
        self.skill_workspace = SkillWorkspace(self)

    def _learner(self, db, session_id, operation):
        caller = execution_identity.get()
        if (
            not caller or caller.role != "learner" or caller.tool != operation
            or caller.learner_id != self.memory.learner_id or caller.session_id != session_id
            or caller.task_id
        ):
            raise MemoryConflict("A scoped learner operation is required.")
        session = self.memory._session(db, session_id)
        if session["mode"] != "guided" or session["runtime_status"] != "waiting":
            raise MemoryConflict("Learning records can be changed only in a waiting guided session.")

    def _attempt(self, db, session_id, attempt_id, *, active=False):
        self.memory._session(db, session_id)
        row = db.execute(
            "SELECT * FROM challenge_attempts WHERE id=? AND session_id=?", (attempt_id, session_id),
        ).fetchone()
        if not row:
            raise KeyError("Challenge attempt not found.")
        if active and row["status"] != "active":
            raise MemoryConflict("This challenge attempt is closed.")
        return dict(row)

    def _repeat(self, db, table, attempt_id, request_id, input_hash):
        if table not in {"artifacts", "challenge_exposure"}:
            raise ValueError("Unsupported record type.")
        row = db.execute(
            f"SELECT * FROM {table} WHERE attempt_id=? AND request_id=?", (attempt_id, request_id),
        ).fetchone()
        if row and row["input_hash"] != input_hash:
            raise MemoryConflict("Request ID was already used with different learning data.")
        return dict(row) if row else None

    def _exposure(self, db, attempt, request_id, kind, provenance, notes="", task_id=None):
        exposure_id = identifier("exposure")
        value = {"kind": kind, "provenance": provenance, "notes": notes}
        db.execute(
            "INSERT INTO challenge_exposure VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)",
            (exposure_id, attempt["session_id"], attempt["id"], attempt["challenge_key"],
             attempt["challenge_version"], attempt["family_key"], request_id, fingerprint(value),
             kind, provenance, notes, now()),
        )
        self.memory._event(
            db, "CHALLENGE_EXPOSURE_RECORDED", attempt["session_id"], task_id=task_id,
            actor="runtime" if provenance == "platform" else "learner",
            payload={"exposure_ref": exposure_id, "attempt_ref": attempt["id"],
                     "kind": kind, "provenance": provenance},
        )
        return exposure_id

    def start_attempt(self, session_id: str, submission: AttemptStart | dict):
        data = AttemptStart.model_validate(submission).model_dump()
        if any((data.get(key) or "").casefold().startswith("catalog:")
               for key in ("challenge_key", "family_key")):
            raise MemoryConflict("Catalog identities must be selected through the reviewed catalog.")
        if any((data.get(key) or "").casefold().startswith("archive:")
               for key in ("challenge_key", "family_key")):
            raise MemoryConflict("Archive identities must be selected from archive recommendations.")
        self.catalog.validate_selection(data["skill_ids"])
        with self.memory.connect() as db:
            return self._start_attempt_tx(db, session_id, data, self.catalog.version)

    def _start_attempt_tx(self, db, session_id, data, ontology_version, *, operation="start_attempt"):
        """Common transaction for manual and service-resolved catalog identities."""
        input_hash = fingerprint(data)
        self.memory._session(db, session_id)
        self._require_identity(session_id, operation)
        existing = db.execute(
            "SELECT * FROM challenge_attempts WHERE session_id=? AND request_id=?",
            (session_id, data["request_id"]),
        ).fetchone()
        if existing:
            if existing["input_hash"] != input_hash:
                raise MemoryConflict("Request ID was already used with different learning data.")
            return self._summary(db, dict(existing))
        self._learner(db, session_id, operation)
        if db.execute(
            "SELECT 1 FROM challenge_attempts WHERE session_id=? AND status='active'", (session_id,),
        ).fetchone():
            raise MemoryConflict("Close the active challenge attempt first.")
        prior = db.execute(
            "SELECT id FROM challenge_exposure WHERE challenge_key=? OR "
            "(? IS NOT NULL AND family_key=?) UNION ALL "
            "SELECT id FROM catalog_views WHERE challenge_key=? OR (? IS NOT NULL AND family_key=?)",
            (data["challenge_key"], data["family_key"], data["family_key"],
             data["challenge_key"], data["family_key"], data["family_key"]),
        ).fetchall()
        prior_state = (
            "known_exposure" if prior or data["prior_exposure"] == "known_exposure"
            else "no_known_exposure_reported" if data["prior_exposure"] == "no_known_exposure"
            else "unknown"
        )
        attempt_id = identifier("attempt")
        db.execute(
            "INSERT INTO challenge_attempts VALUES "
            "(?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, 'active', 'guided', ?, ?, NULL, NULL, NULL, NULL, ?, NULL)",
            (attempt_id, session_id, data["request_id"], input_hash, data["title"],
             data["challenge_key"], data["challenge_version"], data["family_key"],
             data["objective"], encoded(data["skill_ids"]), ontology_version,
             data["prior_exposure"], encoded({"status": prior_state, "refs": [r["id"] for r in prior]}), now()),
        )
        attempt = self._attempt(db, session_id, attempt_id)
        history = db.execute("SELECT history FROM histories WHERE session_id=?", (session_id,)).fetchone()
        threads = [dict(row) for row in db.execute("SELECT * FROM threads WHERE session_id=?", (session_id,))]
        if history or threads:
            archive_id = identifier("context")
            db.execute("INSERT INTO context_archives VALUES (?, ?, ?, ?, ?)", (
                archive_id, session_id, attempt_id,
                encoded({"main": json.loads(history["history"]) if history else [], "threads": threads}), now(),
            ))
            db.execute("DELETE FROM histories WHERE session_id=?", (session_id,))
            db.execute("DELETE FROM threads WHERE session_id=?", (session_id,))
            self.memory._event(
                db, "AGENT_CONTEXT_ARCHIVED", session_id,
                payload={"archive_ref": archive_id, "before_attempt_ref": attempt_id},
            )
        self.memory._event(
            db, "ATTEMPT_STARTED", session_id, actor="learner",
            payload={"attempt_ref": attempt_id, "ontology_version": ontology_version,
                     "skill_ids": data["skill_ids"], "authorization": "learner_attested",
                     "qualification": "not_qualified", "prior_exposure": prior_state},
        )
        self._exposure(db, attempt, "platform:attempt_started", "attempt_started", "platform")
        if data["prior_exposure"] == "known_exposure":
            self._exposure(db, attempt, "platform:prior_declaration", "prior_exposure_reported",
                           "learner_reported")
        db.execute("UPDATE sessions SET phase='practicing', updated_at=? WHERE id=?", (now(), session_id))
        return self._summary(db, attempt)

    def _require_identity(self, session_id, operation):
        caller = execution_identity.get()
        if (
            not caller or caller.role != "learner" or caller.tool != operation
            or caller.learner_id != self.memory.learner_id
            or caller.session_id != session_id or caller.task_id
        ):
            raise MemoryConflict("A scoped learner operation is required.")

    def close_attempt(self, session_id, attempt_id, submission: AttemptClose | dict):
        data = AttemptClose.model_validate(submission).model_dump()
        digest = fingerprint(data)
        with self.memory.connect() as db:
            self._require_identity(session_id, "close_attempt")
            attempt = self._attempt(db, session_id, attempt_id)
            if attempt["status"] == "closed":
                if attempt["close_request_id"] != data["request_id"] or attempt["close_input_hash"] != digest:
                    raise MemoryConflict("This attempt already has an immutable outcome.")
                return self._summary(db, attempt)
            self._learner(db, session_id, "close_attempt")
            if db.execute("SELECT 1 FROM live_ctfs WHERE attempt_id=? AND status='active'", (attempt_id,)).fetchone():
                raise MemoryConflict("Use the live CTF card to submit a flag or stop this challenge.")
            db.execute(
                "UPDATE challenge_attempts SET status='closed', outcome=?, reflection=?, "
                "close_request_id=?, close_input_hash=?, closed_at=? WHERE id=?",
                (data["outcome"], data["reflection"], data["request_id"], digest, now(), attempt_id),
            )
            self.memory._event(
                db, "ATTEMPT_CLOSED", session_id, actor="learner",
                payload={"attempt_ref": attempt_id, "outcome": data["outcome"],
                         "completion_validation": "not_validated", "proficiency_changed": False},
            )
            db.execute("UPDATE sessions SET phase='consolidating', updated_at=? WHERE id=?", (now(), session_id))
            return self._summary(db, self._attempt(db, session_id, attempt_id))

    def add_exposure(self, session_id, attempt_id, submission: ExposureSubmission | dict):
        data = ExposureSubmission.model_validate(submission).model_dump()
        # API request keys cannot collide with runtime-generated exposure keys.
        request_id = "learner:" + data["request_id"]
        digest = fingerprint({"kind": data["kind"], "provenance": "learner_reported", "notes": data["notes"]})
        with self.memory.connect() as db:
            self._require_identity(session_id, "record_exposure")
            attempt = self._attempt(db, session_id, attempt_id)
            previous = self._repeat(db, "challenge_exposure", attempt_id, request_id, digest)
            if previous:
                return previous
            self._learner(db, session_id, "record_exposure")
            # Exposure can be disclosed after closing an attempt; it is never erased.
            exposure_id = self._exposure(db, attempt, request_id, data["kind"], "learner_reported", data["notes"])
            return dict(db.execute("SELECT * FROM challenge_exposure WHERE id=?", (exposure_id,)).fetchone())

    def add_artifact(self, session_id, attempt_id, submission: ArtifactSubmission | dict):
        data = ArtifactSubmission.model_validate(submission).model_dump()
        digest = fingerprint(data)
        with self.memory.connect() as db:
            self._require_identity(session_id, "attach_artifact")
            self._attempt(db, session_id, attempt_id)
            existing = self._repeat(db, "artifacts", attempt_id, data["request_id"], digest)
            if existing:
                self.blobs.read(existing["digest"], existing["size"])
                return self._artifact_metadata(existing)
            self._learner(db, session_id, "attach_artifact")
            self._attempt(db, session_id, attempt_id, active=True)
        content_hash, size = self.blobs.put(data["content"])
        with self.memory.connect() as db:
            self._learner(db, session_id, "attach_artifact")
            self._attempt(db, session_id, attempt_id, active=True)
            previous = self._repeat(db, "artifacts", attempt_id, data["request_id"], digest)
            if previous:
                return self._artifact_metadata(previous)
            if db.execute("SELECT COUNT(*) FROM artifacts WHERE attempt_id=?", (attempt_id,)).fetchone()[0] >= 100:
                raise MemoryConflict("An attempt can contain at most 100 artifacts.")
            artifact_id = identifier("artifact")
            db.execute(
                "INSERT INTO artifacts VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, 'learner_submitted', ?)",
                (artifact_id, session_id, attempt_id, data["request_id"], digest, data["title"],
                 data["kind"], content_hash, size, int(data["share_with_agents"]), now()),
            )
            self.memory._event(
                db, "ARTIFACT_ATTACHED", session_id, actor="learner",
                payload={"artifact_ref": artifact_id, "attempt_ref": attempt_id, "sha256": content_hash,
                         "size": size, "shared_with_agents": data["share_with_agents"],
                         "provenance": "learner_submitted", "validation_status": "unvalidated"},
            )
            return self._artifact_metadata(dict(db.execute("SELECT * FROM artifacts WHERE id=?", (artifact_id,)).fetchone()))

    @staticmethod
    def _artifact_metadata(row):
        return {key: row[key] for key in (
            "id", "attempt_id", "title", "kind", "digest", "size", "created_at", "provenance",
        )} | {"share_with_agents": bool(row["share_with_agents"]), "validation_status": "unvalidated"}

    def artifact(self, session_id, artifact_id):
        with self.memory.connect() as db:
            self.memory._session(db, session_id)
            row = db.execute("SELECT * FROM artifacts WHERE id=? AND session_id=?", (artifact_id, session_id)).fetchone()
            if not row:
                raise KeyError("Artifact not found.")
            return self._artifact_metadata(dict(row)) | {
                "content": self.blobs.read(row["digest"], row["size"]), "trust": "untrusted_learner_data",
            }

    def assistance(self, session_id, attempt_id, hint_id):
        with self.memory.connect() as db:
            self._attempt(db, session_id, attempt_id)
            row = db.execute(
                "SELECT id, channel, initial_excerpt, content, content_hash, content_status, assistance_level "
                "FROM hint_events WHERE id=? AND session_id=? AND attempt_id=?",
                (hint_id, session_id, attempt_id),
            ).fetchone()
            if not row:
                raise KeyError("Assistance record not found.")
            return dict(row) | {"trust": "untrusted_platform_output", "receipt_verified": False}

    def integrity_report(self):
        with self.memory.read_connect() as db:
            rows = db.execute("SELECT id, digest, size FROM artifacts").fetchall()
        invalid = []
        for row in rows:
            try:
                self.blobs.read(row["digest"], row["size"])
            except ArtifactIntegrityError:
                invalid.append(row["id"])
        referenced = {row["digest"] for row in rows}
        orphan_count = sum(1 for path in self.blobs.root.iterdir() if path.name not in referenced)
        return {"checked": len(rows), "invalid_artifact_refs": invalid, "unreferenced_files": orphan_count,
                "deleted": 0, "proficiency_changed": False}

    def _runtime_task(self, db, task_id):
        caller = execution_identity.get()
        task = self.memory._task(db, task_id)
        if (
            not caller or caller.role != "runtime" or caller.tool != "record_assistance"
            or caller.learner_id != self.memory.learner_id or caller.task_id != task_id
            or caller.session_id != task["session_id"]
        ):
            raise MemoryConflict("A runtime delivery capability is required.")
        return task

    def begin_delivery(self, task_id, key, channel, initial_text):
        if channel not in {"main", "mentor", "examiner", "archivist"} or not 0 < len(key) <= 200:
            raise ValueError("Invalid delivery identity.")
        with self.memory.connect() as db:
            task = self._runtime_task(db, task_id)
            if not task["attempt_id"]:
                return None
            previous = db.execute("SELECT * FROM hint_events WHERE task_id=? AND delivery_key=?", (task_id, key)).fetchone()
            if previous:
                if previous["channel"] != channel or previous["initial_excerpt"] != initial_text[:256]:
                    raise MemoryConflict("A delivery key cannot identify different assistance.")
                return previous["id"]
            session = self.memory._active(db, task["session_id"], task_id)
            if session["mode"] != "guided":
                raise MemoryConflict("Platform guidance is not available in independent mode.")
            attempt = self._attempt(db, task["session_id"], task["attempt_id"], active=True)
            self.lives.charge_hint(db, task)
            hint_id = identifier("hint")
            db.execute(
                "INSERT INTO hint_events VALUES (?, ?, ?, ?, ?, ?, ?, NULL, NULL, 'initial', NULL, ?)",
                (hint_id, task["session_id"], task_id, attempt["id"], key, channel, initial_text[:256], now()),
            )
            self.memory._event(
                db, "ASSISTANCE_MADE_AVAILABLE", task["session_id"], task_id=task_id,
                payload={"hint_ref": hint_id, "attempt_ref": attempt["id"], "channel": channel,
                         "assistance_level": None, "classification": "unclassified_guidance",
                         "receipt_verified": False},
            )
            self._exposure(db, attempt, "platform:" + hint_id, "platform_guidance", "platform", task_id=task_id)
            return hint_id

    def finish_delivery(self, task_id, key, content, *, complete):
        if len(content.encode("utf-8")) > 262144:
            raise ValueError("Assistance content exceeds the storage bound.")
        with self.memory.connect() as db:
            task = self._runtime_task(db, task_id)
            row = db.execute("SELECT * FROM hint_events WHERE task_id=? AND delivery_key=?", (task_id, key)).fetchone()
            if not row:
                return
            digest = hashlib.sha256(content.encode()).hexdigest()
            if row["content_status"] != "initial":
                if row["content_hash"] != digest:
                    raise MemoryConflict("Recorded assistance content is immutable.")
                return
            status = "complete" if complete else "partial"
            db.execute("UPDATE hint_events SET content=?, content_hash=?, content_status=? WHERE id=?",
                       (content, digest, status, row["id"]))
            self.memory._event(
                db, "ASSISTANCE_CONTENT_RECORDED", task["session_id"], task_id=task_id,
                payload={"hint_ref": row["id"], "sha256": digest, "content_status": status},
            )

    def _summary(self, db, attempt):
        result = dict(attempt)
        for key in ("input_hash", "close_input_hash"):
            result.pop(key, None)
        result["skill_ids"] = json.loads(result["skill_ids"])
        result["prior_exposure_snapshot"] = json.loads(result["prior_exposure_snapshot"])
        result["artifacts"] = [self._artifact_metadata(dict(row)) for row in db.execute(
            "SELECT * FROM artifacts WHERE attempt_id=? ORDER BY rowid", (attempt["id"],),
        )]
        result["assistance"] = [dict(row) for row in db.execute(
            "SELECT id, task_id, channel, assistance_level, initial_excerpt, content_status, content_hash, created_at "
            "FROM hint_events WHERE attempt_id=? ORDER BY rowid", (attempt["id"],),
        )]
        result["exposures"] = [dict(row) for row in db.execute(
            "SELECT id, kind, provenance, notes, created_at FROM challenge_exposure "
            "WHERE attempt_id=? ORDER BY rowid", (attempt["id"],),
        )]
        result.update(
            independent_evidence=False, proficiency=None, completion_validation="not_validated",
            qualification="not_qualified", assistance_count=len(result["assistance"]),
            evidence_status="guided_activity_only",
            lab_version_verified=False, lab_provisioned=False,
        )
        link = db.execute(
            "SELECT challenge_snapshots.payload, challenge_snapshots.revision_hash FROM catalog_attempt_links "
            "JOIN challenge_snapshots USING(revision_hash) WHERE attempt_id=?", (attempt["id"],),
        ).fetchone()
        result["catalog_entry"] = stored_snapshot(link["payload"]) if link else None
        result["challenge_identity_provenance"] = "reviewed_catalog" if link else "learner_declared"
        result["catalog_exposure"] = self.challenges._warnings(db, result["catalog_entry"]) if link else None
        return result

    def session_records(self, session_id):
        with self.memory.read_connect() as db:
            self.memory._session(db, session_id)
            attempts = [self._summary(db, dict(row)) for row in db.execute(
                "SELECT * FROM challenge_attempts WHERE session_id=? ORDER BY rowid DESC", (session_id,),
            )]
        return {"attempts": attempts, "active_attempt_id": next(
            (a["id"] for a in attempts if a["status"] == "active"), None,
        ), "ontology_version": self.catalog.version}

    def skill_profile(self):
        with self.memory.read_connect() as db:
            attempts = db.execute("SELECT skill_ids, ontology_version, outcome FROM challenge_attempts").fetchall()
        return {
            "ontology_version": self.catalog.version, "proficiency_policy": "not_implemented",
            "skills": [
                {"skill_id": skill.id, "name": skill.name, "status": "unassessed", "proficiency": None,
                 "accepted_evidence_count": 0,
                 "guided_attempts": sum(
                     a["ontology_version"] == self.catalog.version and skill.id in json.loads(a["skill_ids"])
                     for a in attempts
                 )}
                for skill in self.catalog.skills if skill.criteria
            ],
            "attempts_from_other_ontology_versions": sum(a["ontology_version"] != self.catalog.version for a in attempts),
        }

    def skill_definition(self, skill_id, scope=None):
        catalog = self.catalog
        if scope:
            caller = execution_identity.get()
            if (
                not caller or caller.tool != "get_skill_definition"
                or caller.role not in {"main", "mentor", "examiner", "archivist"}
                or caller.learner_id != self.memory.learner_id
                or caller.session_id != scope.session_id or caller.task_id != scope.task_id
            ):
                raise MemoryConflict("A scoped competency read is required.")
            with self.memory.connect() as db:
                self.memory._active(db, scope.session_id, scope.task_id)
                task = self.memory._task(db, scope.task_id)
                if task["attempt_id"]:
                    row = db.execute(
                        "SELECT s.payload FROM challenge_attempts a JOIN ontology_snapshots s "
                        "ON s.version=a.ontology_version WHERE a.id=?", (task["attempt_id"],),
                    ).fetchone()
                    catalog = SkillCatalog.model_validate_json(row["payload"])
        return {"ontology_version": catalog.version, "status": catalog.status,
                "definition": catalog.definition(skill_id).model_dump()}

    def agent_context(self, session_id, task_id):
        caller = execution_identity.get()
        if (
            not caller or caller.role not in {"main", "mentor", "examiner"}
            or caller.tool != "get_attempt_context" or caller.learner_id != self.memory.learner_id
            or caller.session_id != session_id or caller.task_id != task_id
        ):
            raise MemoryConflict("A scoped educational context capability is required.")
        with self.memory.connect() as db:
            self.memory._active(db, session_id, task_id)
            task = self.memory._task(db, task_id)
            if not task["attempt_id"]:
                return {"active_attempt": None, "proficiency": "unassessed"}
            attempt = self._attempt(db, session_id, task["attempt_id"])
            snapshot = json.loads(db.execute(
                "SELECT payload FROM ontology_snapshots WHERE version=?", (attempt["ontology_version"],),
            ).fetchone()["payload"])
            shared = db.execute(
                "SELECT * FROM artifacts WHERE attempt_id=? AND share_with_agents=1 ORDER BY rowid DESC LIMIT 10",
                (attempt["id"],),
            ).fetchall()
            assistance = db.execute("SELECT COUNT(*) FROM hint_events WHERE attempt_id=?", (attempt["id"],)).fetchone()[0]
            exposures = [dict(row) for row in db.execute(
                "SELECT kind, provenance FROM challenge_exposure WHERE attempt_id=? ORDER BY rowid",
                (attempt["id"],),
            )]
            catalog_link = db.execute(
                "SELECT payload FROM catalog_attempt_links JOIN challenge_snapshots USING(revision_hash) "
                "WHERE attempt_id=?", (attempt["id"],),
            ).fetchone()
            catalog_record = stored_snapshot(catalog_link["payload"]) if catalog_link else None
            catalog_exposure = self.challenges._warnings(db, catalog_record) if catalog_record else None
        artifacts, remaining = [], 12000
        for row in shared:
            content = self.blobs.read(row["digest"], row["size"])
            excerpt = content[:remaining]
            artifacts.append(self._artifact_metadata(dict(row)) | {
                "content": excerpt, "truncated": len(excerpt) < len(content), "trust": "untrusted_learner_data",
            })
            remaining -= len(excerpt)
            if remaining <= 0:
                break
        return {
            "attempt_ref": attempt["id"], "title": attempt["title"], "objective": attempt["objective"],
            "mode": "guided", "qualification": "not_qualified", "completion_validation": "not_validated",
            "prior_exposure": json.loads(attempt["prior_exposure_snapshot"]),
            "current_exposures": exposures,
            "challenge_identity_provenance": "reviewed_catalog" if catalog_link else "learner_declared",
            "catalog_entry": catalog_record, "catalog_exposure": catalog_exposure,
            "lab_version_verified": False, "lab_provisioned": False,
            "family_identity": "curator_grouping" if catalog_link else (
                "learner_declared" if attempt["family_key"] else "unknown"
            ),
            "assistance_count": assistance, "independent_evidence": False,
            "competencies": [s for s in snapshot["skills"] if s["id"] in json.loads(attempt["skill_ids"])],
            "ontology_version": attempt["ontology_version"], "shared_artifacts": artifacts,
        }
