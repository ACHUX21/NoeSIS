"""Catalog metadata, learner exposure and immutable attempt binding.

No HTTP client, importer, container API, shell executor or solution store lives
here. Metadata review never grants runtime qualification.
"""

import json
from typing import TYPE_CHECKING

from .catalog_contracts import CatalogSelection, CatalogInspection
from .challenges import ChallengeCatalog, ChallengeDefinition, ChallengeSource, content_hash
from .evidence_contracts import AttemptStart
from .memory import MemoryConflict, encoded, identifier, now
from .skills import SkillCatalog

if TYPE_CHECKING:
    from .evidence import LearningEvidence


def stored_snapshot(payload):
    """Detect storage corruption; hashes are not administrator-proof signatures."""
    try:
        record = json.loads(payload)
        expected = record["revision_hash"]
        base = {k: v for k, v in record.items() if k != "revision_hash"}
        if content_hash(base) != expected:
            raise ValueError("Hash mismatch.")
        source = ChallengeSource.model_validate(base["source"])
        definition = ChallengeDefinition.model_validate({
            k: v for k, v in base.items() if k not in {"source", "ontology_version"}
        })
        if source.id != definition.source_id:
            raise ValueError("Source mismatch.")
        return record
    except (ValueError, KeyError, TypeError):
        raise MemoryConflict("Catalog snapshot integrity could not be verified.") from None


class CatalogService:
    def __init__(self, learning: "LearningEvidence", catalog: ChallengeCatalog | None = None):
        self.learning = learning
        self.memory = learning.memory
        # Retired: only explicit legacy fixtures/imports instantiate an active
        # catalog. Existing frozen attempt snapshots remain readable.
        self.catalog = catalog
        self.skills = None
        if catalog is None:
            return
        with self.memory.connect() as db:
            ontology = db.execute(
                "SELECT payload FROM ontology_snapshots WHERE version=?", (self.catalog.ontology_version,),
            ).fetchone()
            self.skills = SkillCatalog.model_validate_json(ontology["payload"]) if ontology else None
            if self.skills:
                self.catalog.validate_skills(self.skills)
            for entry in self.catalog.entries:
                record = self.catalog.entry(entry.id)
                previous = db.execute(
                    "SELECT * FROM challenge_snapshots WHERE entry_id=? AND entry_version=?",
                    (entry.id, entry.version),
                ).fetchone()
                if previous and (
                    previous["revision_hash"] != record["revision_hash"] or previous["payload"] != encoded(record)
                ):
                    raise MemoryConflict("A catalog entry version cannot be overwritten. Publish a new version.")
                # Entry IDs must keep referring to the same upstream challenge
                # and conservative family. Reclassification needs explicit aliases.
                historical = db.execute(
                    "SELECT payload FROM challenge_snapshots WHERE entry_id=?", (entry.id,),
                ).fetchall()
                for row in historical:
                    old = stored_snapshot(row["payload"])
                    if any(old[key] != record[key] for key in ("source_id", "upstream_key", "family_id")):
                        raise MemoryConflict("Catalog identity/family cannot be silently reassigned.")
                db.execute("INSERT OR IGNORE INTO challenge_snapshots VALUES (?, ?, ?, ?)",
                           (record["revision_hash"], entry.id, entry.version, encoded(record)))

    def _public(self, record):
        public = self.catalog.public(record)
        if self.skills is None:
            public["start_allowed"] = False
            public["blocking_reason"] = "The catalog's competency ontology is unavailable."
        return public

    def _current(self, entry_id, revision_hash):
        record = self.catalog.entry(entry_id)
        if record["revision_hash"] != revision_hash:
            raise MemoryConflict("The catalog entry changed. Refresh and review its current version.")
        return record

    def _require_startable(self, record):
        if not self._public(record)["start_allowed"]:
            raise MemoryConflict("This entry is not reviewed for guided tracking, or its license/ontology needs review.")

    def _warnings(self, db, record):
        key, family = "catalog:" + record["id"], "catalog:" + record["family_id"]
        attempts = db.execute(
            "SELECT a.id, a.challenge_key, a.challenge_version, a.outcome FROM challenge_attempts a "
            "JOIN sessions s ON s.id=a.session_id WHERE s.learner_id=? "
            "AND (a.challenge_key=? OR a.family_key=?)",
            (self.memory.learner_id, key, family),
        ).fetchall()
        events = db.execute(
            "SELECT e.id, e.kind, e.provenance FROM challenge_exposure e JOIN sessions s ON s.id=e.session_id "
            "WHERE s.learner_id=? AND (e.challenge_key=? OR e.family_key=?) UNION ALL "
            "SELECT v.id, v.kind, v.provenance FROM catalog_views v JOIN sessions s ON s.id=v.session_id "
            "WHERE s.learner_id=? AND (v.challenge_key=? OR v.family_key=?)",
            (self.memory.learner_id, key, family, self.memory.learner_id, key, family),
        ).fetchall()
        counts = {}
        for event in events:
            counts[event["kind"]] = counts.get(event["kind"], 0) + 1
        warnings = []
        if attempts:
            warnings.append({"code": "prior_attempt", "count": len(attempts),
                             "message": "You have attempt history for this challenge or its conservatively grouped family."})
        for kind, message in {
            "description_view": "Challenge descriptions were previously made available; this is not verified unseen material.",
            "potential_solution_exposure": "Source was made available and may contain answers. Actual reading was not verified.",
            "viewed_solution": "You previously reported solution access for this challenge or family.",
            "read_writeup": "You previously reported reading a writeup for this challenge or family.",
            "external_assistance": "You reported outside assistance for this challenge or family.",
            "platform_guidance": "Platform guidance was made available for this challenge or family.",
        }.items():
            if counts.get(kind):
                warnings.append({"code": kind, "count": counts[kind], "message": message})
        return {"status": "known_exposure" if events or attempts else "unknown",
                "warnings": warnings, "attempt_count": len(attempts), "exposure_counts": counts,
                "unseen_verified": False, "independent_evidence": False}

    def search(self, *, query="", skill_id=None, difficulty=None, review_status=None, limit=20, learner_warnings=False):
        # Search is local, deterministic and has no learner mutation or network side effects.
        skills = self.skills or self.learning.catalog
        result = self.catalog.search(skills, query=query, skill_id=skill_id, difficulty=difficulty,
                                     review_status=review_status, limit=limit)
        if self.skills is None:
            for entry in result["entries"]:
                entry["start_allowed"] = False
                entry["blocking_reason"] = "The catalog's competency ontology is unavailable."
        if learner_warnings:
            with self.memory.connect() as db:
                for entry in result["entries"]:
                    entry["exposure"] = self._warnings(db, entry)
        return result

    def inspect_metadata(self, entry_id):
        """Public safe metadata only; agent calls receive no learner history."""
        return self._public(self.catalog.entry(entry_id))

    def inspect_for_learner(self, session_id, submission: CatalogInspection | dict):
        data = CatalogInspection.model_validate(submission).model_dump()
        request_hash = content_hash(data)
        with self.memory.connect() as db:
            self.learning._require_identity(session_id, "inspect_catalog_entry")
            self.memory._session(db, session_id)
            previous = db.execute(
                "SELECT * FROM catalog_views WHERE session_id=? AND request_id=?", (session_id, data["request_id"]),
            ).fetchone()
            if previous:
                if previous["input_hash"] != request_hash:
                    raise MemoryConflict("Inspection request ID was reused with different input.")
                record = stored_snapshot(db.execute(
                    "SELECT payload FROM challenge_snapshots WHERE revision_hash=?", (previous["revision_hash"],),
                ).fetchone()["payload"])
            else:
                self.learning._learner(db, session_id, "inspect_catalog_entry")
                record = self._current(data["entry_id"], data["revision_hash"])
                if data["action"] == "open_source" and not data["acknowledge_spoilers"]:
                    raise MemoryConflict("Acknowledge possible solution exposure before opening source.")
                if data["action"] == "open_source":
                    self._require_startable(record)
                kind = "description_view" if data["action"] == "view_description" else "potential_solution_exposure"
                view_id = identifier("catalog_view")
                db.execute("INSERT INTO catalog_views VALUES (?, ?, ?, ?, ?, ?, ?, ?, 'platform_made_available', ?)", (
                    view_id, session_id, record["revision_hash"], "catalog:" + record["id"],
                    "catalog:" + record["family_id"], data["request_id"], request_hash, kind, now(),
                ))
                self.memory._event(
                    db, "CATALOG_MATERIAL_MADE_AVAILABLE", session_id, actor="learner",
                    payload={"catalog_view_ref": view_id, "entry_id": record["id"],
                             "revision_hash": record["revision_hash"], "kind": kind, "receipt_verified": False},
                )
            public = self._public(record)
            public["exposure"] = self._warnings(db, record)
            current = next((e for e in self.catalog.entries if e.id == record["id"]), None)
            still_current = current is not None and self.catalog.entry(record["id"])["revision_hash"] == record["revision_hash"]
            if not still_current:
                public["start_allowed"] = False
            return {"entry": public, "replayed": previous is not None,
                    "material_url": public["source_url"] if data["action"] == "open_source"
                    and still_current and public["start_allowed"] else None}

    def start_attempt(self, session_id, submission: CatalogSelection | dict):
        data = CatalogSelection.model_validate(submission).model_dump()
        request_hash = content_hash(data)
        with self.memory.connect() as db:
            self.learning._require_identity(session_id, "start_catalog_attempt")
            self.memory._session(db, session_id)
            previous = db.execute(
                "SELECT a.id, l.request_hash AS catalog_request_hash FROM challenge_attempts a "
                "LEFT JOIN catalog_attempt_links l ON l.attempt_id=a.id "
                "WHERE a.session_id=? AND a.request_id=?", (session_id, data["request_id"]),
            ).fetchone()
            if previous:
                if previous["catalog_request_hash"] != request_hash:
                    raise MemoryConflict("Attempt request ID was reused with different input.")
                return self.learning._summary(db, self.learning._attempt(db, session_id, previous["id"]))
            self.learning._learner(db, session_id, "start_catalog_attempt")
            record = self._current(data["entry_id"], data["revision_hash"])
            self._require_startable(record)
            # All identity, objective and mapping fields are service-owned. The
            # client cannot substitute a family, revision, score or qualification.
            generated = AttemptStart.model_validate({
                "request_id": data["request_id"], "title": record["title"],
                "challenge_key": "catalog:" + record["id"],
                "challenge_version": record["source"]["revision"],
                "family_key": "catalog:" + record["family_id"],
                "objective": "\n".join(record["learning_objectives"]), "skill_ids": record["skill_ids"],
                "prior_exposure": data["prior_exposure"], "authorized": True,
            }).model_dump()
            self.skills.validate_selection(generated["skill_ids"])
            attempt = self.learning._start_attempt_tx(
                db, session_id, generated, record["ontology_version"], operation="start_catalog_attempt",
            )
            db.execute("INSERT INTO catalog_attempt_links VALUES (?, ?, ?)",
                       (attempt["id"], record["revision_hash"], request_hash))
            self.memory._event(
                db, "CATALOG_CHALLENGE_ASSIGNED", session_id, actor="learner",
                payload={"attempt_ref": attempt["id"], "entry_id": record["id"],
                         "revision_hash": record["revision_hash"], "source_revision": record["source"]["revision"],
                         "qualification": "not_qualified", "lab_provisioned": False},
            )
            return self.learning._summary(db, self.learning._attempt(db, session_id, attempt["id"]))
