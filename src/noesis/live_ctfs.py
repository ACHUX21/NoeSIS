"""Archive recommendations, live challenge cards, private flags and game points."""

import asyncio
import hashlib
import hmac
import json
import logging
import re
import secrets
import time
from datetime import UTC, datetime, timedelta
from pathlib import Path
from urllib.parse import quote

import httpx

from .ai_lab_runner import AiManagedLabRecipe
from .archive import CtfArchive, archive_path, assess_source_requirement, without_flags
from .auto_labs import AutoLabBuilder
from .builtin_labs import BuiltinLabRunner, get_builtin_drill, list_builtin_drills
from .challenges import content_hash
from .contracts import ExecutionIdentity, execution_identity
from .ctf_research import CtfResearch, topic_for
from .evidence_contracts import AttemptStart
from .labs import LocalLabs, BundleRecipe, DynamicBundleRecipe
from .lab_adapters import adapter_description
from .live_contracts import ArchiveSearch, DrillLaunch, FlagSubmission, LabLaunch, LabProbeRequest, LiveSelection
from .memory import MemoryConflict, encoded, identifier, now

logger = logging.getLogger(__name__)


class LiveCtfs:
    base_points = 100
    hint_cost = 5

    def __init__(self, learning):
        self.learning = learning
        self.memory = learning.memory
        self.archive = CtfArchive(self.memory.path.parent / "archive")
        self.labs = LocalLabs(self.memory.path.parent / "lab-recipes",
                              allow_rootful=getattr(learning, "allow_rootful_labs", True))
        self.research = CtfResearch()
        self.builder = AutoLabBuilder(self.archive, self.labs, self.memory.path.parent / "builds")
        self.builtins = BuiltinLabRunner()
        self.jobs = {}

    @staticmethod
    def list_drills():
        return list_builtin_drills()

    @staticmethod
    def _is_builtin(source):
        return isinstance(source, dict) and source.get("source") == "builtin_drill"

    @classmethod
    def _source_requirement(cls, source):
        if isinstance(source, dict):
            existing = source.get("source_requirement")
            if isinstance(existing, dict) and existing.get("mode") in {"required", "not_required", "unknown"}:
                return existing
            if cls._is_builtin(source) and source.get("drill_id"):
                try:
                    return get_builtin_drill(source["drill_id"]).source_requirement_payload()
                except ValueError:
                    pass
            return assess_source_requirement(
                source.get("source_files", []),
                description=str(source.get("description") or source.get("summary") or ""),
            )
        return assess_source_requirement([])

    @staticmethod
    def _guess_language(path: str) -> str:
        suffix = Path(path).suffix.lower()
        return {
            ".py": "python",
            ".js": "javascript",
            ".mjs": "javascript",
            ".ts": "typescript",
            ".html": "html",
            ".htm": "html",
            ".css": "css",
            ".json": "json",
            ".php": "php",
            ".sh": "bash",
            ".sql": "sql",
            ".yml": "yaml",
            ".yaml": "yaml",
            ".xml": "xml",
            ".md": "markdown",
        }.get(suffix, "text")

    def _agent(self, db, session_id, task_id, tool, roles):
        caller = execution_identity.get()
        if not caller or (
            caller.tool != tool or caller.role not in roles or caller.learner_id != self.memory.learner_id
            or caller.session_id != session_id or caller.task_id != task_id
        ):
            raise MemoryConflict("A scoped archive capability is required.")
        session = self.memory._active(db, session_id, task_id)
        if session["mode"] != "guided":
            raise MemoryConflict("Archive discovery is guided training only.")

    def _candidate(self, db, session_id, candidate_id):
        self.memory._session(db, session_id)
        row = db.execute("SELECT * FROM archive_candidates WHERE id=? AND session_id=?",
                         (candidate_id, session_id)).fetchone()
        if not row:
            raise KeyError("Archive recommendation not found in this session.")
        record = json.loads(row["payload"])
        base = {k: v for k, v in record.items() if k != "snapshot_hash"}
        if content_hash(base) != record["snapshot_hash"]:
            raise MemoryConflict("Archive recommendation integrity failed.")
        return record

    async def search(self, session_id, submission, *, task_id=None):
        data = ArchiveSearch.model_validate(submission).model_dump()
        topic = topic_for(data["query"])
        # Model/UI callers often use natural IDs such as web.xss. Map these
        # to the actual versioned ontology instead of failing an otherwise
        # useful search; unknown inputs fall back to the topic's safe default.
        topic_skills = {
            "xss": "web.client.xss", "sqli": "web.injection.sql", "ssrf": "web.server.ssrf",
            "csrf": "web.authentication", "idor": "web.api.authorization",
            "xxe": "web.source_review", "ssti": "web.source_review", "jwt": "web.authentication",
        }
        aliases = {
            "web.xss": "web.client.xss", "xss": "web.client.xss", "web.sqli": "web.injection.sql",
            "sqli": "web.injection.sql", "web.ssrf": "web.server.ssrf", "ssrf": "web.server.ssrf",
        }
        requested_skill = aliases.get(data["skill_id"], data["skill_id"])
        if topic in topic_skills:
            requested_skill = topic_skills[topic]
        try:
            self.learning.catalog.validate_selection([requested_skill])
        except ValueError:
            requested_skill = "web.authorization"
            self.learning.catalog.validate_selection([requested_skill])
        data["skill_id"] = requested_skill
        with self.memory.connect() as db:
            if task_id:
                self._agent(db, session_id, task_id, "ctf_archive_search", {"main", "archivist"})
            else:
                self.learning._learner(db, session_id, "search_ctf_archive")
        def discover():
            found = self.archive.search(data["query"], data["limit"])
            found["entries"], contexts = self.research.enrich(topic, found["entries"])
            return found, contexts
        result, _research_context = await asyncio.to_thread(discover)
        entries = []
        with self.memory.connect() as db:
            if task_id:
                self._agent(db, session_id, task_id, "ctf_archive_search", {"main", "archivist"})
            else:
                self.learning._learner(db, session_id, "search_ctf_archive")
            count = db.execute("SELECT COUNT(*) FROM archive_candidates WHERE session_id=?", (session_id,)).fetchone()[0]
            if count + len(result["entries"]) > 200:
                raise MemoryConflict("This session has reached its archive recommendation limit.")
            batch_id = identifier("search")
            for index, source in enumerate(result["entries"]):
                source_requirement = self._source_requirement(source)
                record = {**source, "source_requirement": source_requirement,
                          "skill_id": data["skill_id"], "ontology_version": self.learning.catalog.version,
                          "training_goal": data["query"]}
                if adapter := adapter_description(source):
                    record["hosting_adapter"] = adapter
                record.pop("snapshot_hash", None)
                record["snapshot_hash"] = content_hash(record)
                candidate_id = identifier("archive")
                db.execute("INSERT INTO archive_candidates (id, session_id, task_id, payload, created_at, batch_id) "
                           "VALUES (?, ?, ?, ?, ?, ?)",
                           (candidate_id, session_id, task_id, encoded(record), now(), batch_id))
                entries.append({"id": candidate_id, **record})
            self.memory._event(db, "ARCHIVE_RECOMMENDATIONS_FOUND", session_id, task_id=task_id,
                               actor="archivist" if task_id else "learner",
                               payload={"candidate_refs": [e["id"] for e in entries], "revision": result["revision"]})
        return {**result, "entries": entries}

    def inspect(self, session_id, task_id, candidate_id):
        with self.memory.connect() as db:
            self._agent(db, session_id, task_id, "ctf_archive_inspect", {"main", "archivist"})
            record = self._candidate(db, session_id, candidate_id)
        files_info = self.archive.files(record)
        source_requirement = self._source_requirement({**record, "source_files": files_info.get("files", record.get("source_files", []))})
        return record | files_info | {"source_requirement": source_requirement}

    def _live(self, db, session_id, live_id):
        self.memory._session(db, session_id)
        row = db.execute("SELECT * FROM live_ctfs WHERE id=? AND session_id=?", (live_id, session_id)).fetchone()
        if not row:
            raise KeyError("Live CTF not found in this session.")
        return dict(row)

    def _build(self, db, live_id):
        row = db.execute("SELECT * FROM live_ctf_builds WHERE live_id=?", (live_id,)).fetchone()
        return {"stage": row["stage"], "message": row["message"], "error": row["error"],
                "profile": row["profile"], "started_at": row["started_at"],
                "updated_at": row["updated_at"], "finished_at": row["finished_at"]} if row else None

    def _public(self, db, live):
        source = self._candidate(db, live["session_id"], live["candidate_id"])
        points = db.execute("SELECT COUNT(*) AS hints, COALESCE(SUM(delta),0) AS delta "
                            "FROM live_point_events WHERE live_id=?", (live["id"],)).fetchone()
        build = self._build(db, live["id"])
        if self._is_builtin(source):
            setup = None
        elif live["auto_prepare"]:
            setup = build["error"] if build and build["error"] else None
        else:
            try:
                self.labs.recipe(source)
                setup = None
            except MemoryConflict as exc:
                setup = str(exc)
        return {
            **{k: live[k] for k in ("id", "attempt_id", "status", "lab_status", "lab_url", "expires_at",
                                    "created_at", "completed_at")},
            "auto_prepare": bool(live["auto_prepare"]), "build": build,
            "topology": adapter_description(source) if live["auto_prepare"] else None,
            "runtime_mode": "builtin_loopback" if self._is_builtin(source) else self.labs.runtime_mode,
            "challenge": source, "points": max(0, live["base_points"] + points["delta"]),
            "base_points": live["base_points"], "hint_cost": live["hint_cost"], "hints_used": points["hints"],
            "score_kind": "challenge_game_points_not_proficiency", "proficiency": None,
            "setup_required": None if self._is_builtin(source) else setup,
            "flag_check_ready": live["lab_status"] == "running",
            "source_files": source.get("source_files", []),
            "source_requirement": self._source_requirement(source),
        }

    def state(self, session_id):
        with self.memory.read_connect() as db:
            self.memory._session(db, session_id)
            latest_batch = db.execute(
                "SELECT batch_id FROM archive_candidates WHERE session_id=? AND batch_id IS NOT NULL "
                "ORDER BY rowid DESC LIMIT 1", (session_id,),
            ).fetchone()
            if latest_batch:
                candidate_rows = db.execute(
                    "SELECT id FROM archive_candidates WHERE session_id=? AND batch_id=? "
                    "AND COALESCE(json_extract(payload, '$.source'), '') != 'builtin_drill' "
                    "ORDER BY rowid ASC LIMIT 16", (session_id, latest_batch["batch_id"]),
                )
            else:
                candidate_rows = db.execute(
                    "SELECT id FROM archive_candidates WHERE session_id=? "
                    "AND COALESCE(json_extract(payload, '$.source'), '') != 'builtin_drill' "
                    "ORDER BY rowid ASC LIMIT 16",
                    (session_id,),
                )
            candidates = []
            for row in candidate_rows:
                cand = self._candidate(db, session_id, row["id"])
                candidates.append({"id": row["id"], **cand, "source_requirement": self._source_requirement(cand)})
            lives = [self._public(db, dict(row)) for row in db.execute(
                "SELECT * FROM live_ctfs WHERE session_id=? ORDER BY rowid DESC LIMIT 20", (session_id,))]
            return {"recommendations": candidates, "ctfs": lives}

    def task_candidates(self, session_id: str, task_id: str) -> list[dict]:
        """Return tamper-checked archive challenge cards discovered during one chat task."""
        with self.memory.read_connect() as db:
            self.memory._session(db, session_id)
            rows = db.execute(
                "SELECT id FROM archive_candidates WHERE session_id=? AND task_id=? "
                "AND COALESCE(json_extract(payload, '$.source'), '') != 'builtin_drill' "
                "ORDER BY rowid ASC LIMIT 12",
                (session_id, task_id),
            ).fetchall()
            cards = []
            for row in rows:
                cand = self._candidate(db, session_id, row["id"])
                cards.append({"id": row["id"], **cand, "source_requirement": self._source_requirement(cand)})
            return cards

    def session_task_challenges(self, session_id: str) -> dict[str, list[dict]]:
        """Map task_id -> discovered archive challenge cards for session restoration."""
        with self.memory.read_connect() as db:
            self.memory._session(db, session_id)
            rows = db.execute(
                "SELECT id, task_id FROM archive_candidates WHERE session_id=? AND task_id IS NOT NULL "
                "AND COALESCE(json_extract(payload, '$.source'), '') != 'builtin_drill' "
                "ORDER BY rowid ASC LIMIT 200",
                (session_id,),
            ).fetchall()
            grouped: dict[str, list[dict]] = {}
            for row in rows:
                cand = self._candidate(db, session_id, row["id"])
                grouped.setdefault(row["task_id"], []).append(
                    {"id": row["id"], **cand, "source_requirement": self._source_requirement(cand)}
                )
            return grouped

    def active(self, session_id):
        with self.memory.read_connect() as db:
            row = db.execute("SELECT * FROM live_ctfs WHERE session_id=? AND status='active'", (session_id,)).fetchone()
            return self._public(db, dict(row)) if row else None

    def library(self, *, status="all", query="", limit=20, before=None):
        """A paginated, single-learner workspace across chats, not model context."""
        if status not in {"all", "active", "history"} or not 1 <= limit <= 50 or len(query) > 200:
            raise ValueError("Invalid lab library filter.")
        if before is not None and (not isinstance(before, int) or before < 1):
            raise ValueError("Invalid lab library cursor.")
        clauses, params = [], []
        if status != "all":
            clauses.append("l.status='active'" if status == "active" else "l.status<>'active'")
        if query.strip():
            escaped = query.strip().replace("\\", "\\\\").replace("%", "\\%").replace("_", "\\_")
            pattern = "%" + escaped + "%"
            clauses.append("(json_extract(c.payload, '$.title') LIKE ? ESCAPE '\\' "
                           "OR json_extract(c.payload, '$.path') LIKE ? ESCAPE '\\' "
                           "OR s.goal LIKE ? ESCAPE '\\')")
            params.extend([pattern] * 3)
        filtered = " WHERE " + " AND ".join(clauses) if clauses else ""
        join = " FROM live_ctfs l JOIN sessions s ON s.id=l.session_id JOIN archive_candidates c ON c.id=l.candidate_id"
        with self.memory.read_connect() as db:
            total = db.execute("SELECT COUNT(*)" + join + filtered, params).fetchone()[0]
            if before is not None:
                clauses.append("l.rowid<?")
                params.append(before)
            where = " WHERE " + " AND ".join(clauses) if clauses else ""
            rows = db.execute("SELECT l.*, l.rowid AS cursor, s.goal AS session_goal" + join + where
                              + " ORDER BY l.rowid DESC LIMIT ?", (*params, limit + 1)).fetchall()
            items = [
                self._public(db, dict(row)) | {"session_id": row["session_id"], "session_goal": row["session_goal"]}
                for row in rows[:limit]
            ]
            counts = {row["status"]: row["n"] for row in db.execute(
                "SELECT status, COUNT(*) AS n FROM live_ctfs GROUP BY status",
            )}
            attention = db.execute(
                "SELECT COUNT(*) FROM live_ctfs WHERE lab_status IN ('starting','running','failed') "
                "AND launch_request_id IS NOT NULL",
            ).fetchone()[0]
        return {
            "ctfs": items, "total": total, "next_cursor": rows[limit - 1]["cursor"] if len(rows) > limit else None,
            "summary": {key: counts.get(key, 0) for key in ("active", "solved", "stopped")} | {"managed_labs": attention},
            "runtime": {"mode": self.labs.runtime_mode, "socket_available": self.labs.socket.is_socket(),
                        "rootful_allowed": self.labs.allow_rootful},
        }

    def select(self, session_id, submission):
        data = LiveSelection.model_validate(submission).model_dump()
        digest = content_hash(data)
        if data["prepare_lab"] and self.labs.runtime_mode == "rootful_hardened" and not data["acknowledge_rootful"]:
            raise MemoryConflict("Explicit acknowledgment of the rootful Docker isolation trade-off is required.")
        with self.memory.connect() as db:
            self.learning._require_identity(session_id, "select_archive_ctf")
            previous = db.execute("SELECT * FROM live_ctfs WHERE session_id=? AND request_id=?",
                                  (session_id, data["request_id"])).fetchone()
            if previous:
                if previous["input_hash"] != digest:
                    raise MemoryConflict("Selection request ID was reused with different input.")
                return self._public(db, dict(previous))
            self.learning._learner(db, session_id, "select_archive_ctf")
            source = self._candidate(db, session_id, data["candidate_id"])
            generated = AttemptStart.model_validate({
                "request_id": "archive:" + data["request_id"], "title": source["title"],
                "challenge_key": "archive:" + hashlib.sha256(source["path"].encode()).hexdigest(),
                "challenge_version": source["revision"], "objective": source["training_goal"],
                "skill_ids": [source["skill_id"]], "authorized": True,
            }).model_dump()
            a = self.learning._start_attempt_tx(
                db, session_id, generated, source["ontology_version"], operation="select_archive_ctf",
            )
            live_id = identifier("live")
            db.execute("INSERT INTO live_ctfs "
                       "(id, session_id, attempt_id, candidate_id, request_id, input_hash, status, lab_status, "
                       "auto_prepare, created_at) VALUES (?, ?, ?, ?, ?, ?, 'active', 'needs_setup', ?, ?)",
                       (live_id, session_id, a["id"], data["candidate_id"], data["request_id"], digest,
                        int(data["prepare_lab"]), now()))
            self.memory._event(db, "LIVE_CTF_SELECTED", session_id, actor="learner",
                               payload={"live_ref": live_id, "attempt_ref": a["id"], "source_revision": source["revision"],
                                        "base_game_points": self.base_points, "lab_provisioned": False})
            return self._public(db, self._live(db, session_id, live_id))

    @staticmethod
    def _report_build_tx(db, live_id, stage, message, *, error=None, profile=None, finished=False):
        stamp = now()
        db.execute(
            "INSERT INTO live_ctf_builds VALUES (?, ?, ?, ?, ?, ?, ?, ?) "
            "ON CONFLICT(live_id) DO UPDATE SET stage=excluded.stage, message=excluded.message, "
            "error=excluded.error, profile=COALESCE(excluded.profile, live_ctf_builds.profile), "
            "updated_at=excluded.updated_at, finished_at=excluded.finished_at",
            (live_id, stage, message, error, profile, stamp, stamp, stamp if finished else None),
        )

    def _report_build(self, live_id, stage, message, *, error=None, profile=None, finished=False, db=None):
        if db is not None:
            self._report_build_tx(db, live_id, stage, message, error=error, profile=profile, finished=finished)
            return
        with self.memory.connect() as db:
            self._report_build_tx(db, live_id, stage, message, error=error, profile=profile, finished=finished)

    @staticmethod
    async def _http_ready(url, *, accept_any_http=False):
        async with httpx.AsyncClient(timeout=2, follow_redirects=False, trust_env=False) as client:
            saw_http = False
            for attempt in range(60):
                try:
                    response = await client.get(url)
                    if response.status_code < 500:
                        return True
                    saw_http = True
                    if accept_any_http and attempt >= 6:
                        return True
                except httpx.HTTPError:
                    pass
                await asyncio.sleep(0.5)
            return bool(accept_any_http and saw_http)

    async def prepare(self, session_id, live_id, submission):
        data = LabLaunch.model_validate(submission).model_dump()
        if not data["acknowledge_untrusted_build"]:
            raise MemoryConflict("Explicit approval for automatic source build/run is required.")
        if self.labs.runtime_mode == "rootful_hardened" and not data["acknowledge_rootful"]:
            raise MemoryConflict("Explicit acknowledgment of the rootful Docker isolation trade-off is required.")
        with self.memory.connect() as db:
            self.learning._learner(db, session_id, "launch_live_ctf")
            live = self._live(db, session_id, live_id)
            if live["lab_status"] == "running":
                return self._public(db, live)
            if live["lab_status"] == "starting" and live["launch_request_id"] == data["request_id"]:
                return self._public(db, live)
            if live["status"] != "active" or live["lab_status"] not in {"needs_setup", "stopped", "failed"}:
                raise MemoryConflict("This CTF is not eligible for preparation.")
            if db.execute("SELECT 1 FROM live_ctfs WHERE id<>? AND lab_status IN ('starting','running','failed') "
                          "AND launch_request_id IS NOT NULL", (live_id,)).fetchone():
                raise MemoryConflict("Stop or reconcile the existing local lab before preparing another.")
            source = self._candidate(db, session_id, live["candidate_id"])
            flag = "noesis{" + secrets.token_hex(24) + "}"
            expires = (datetime.now(UTC) + timedelta(minutes=30)).isoformat()
            db.execute("INSERT OR REPLACE INTO live_flag_secrets VALUES (?, ?)",
                       (live_id, hashlib.sha256(flag.encode()).hexdigest()))
            db.execute("UPDATE live_ctfs SET auto_prepare=1, lab_status='starting', launch_request_id=?, "
                       "expires_at=?, lab_url=NULL WHERE id=?", (data["request_id"], expires, live_id))
            self._report_build(live_id, "queued", "Preparing the selected archive challenge…", db=db)
        async def report(stage, message):
            self._report_build(live_id, stage, message)
        try:
            if self.builder.can_run_ai(source):
                recipe = await self.builder.run_with_ai(live_id, source, flag, report)
            else:
                recipe = await self.builder.build(live_id, source, report)
            with self.memory.connect() as db:
                current = self._live(db, session_id, live_id)
                if current["status"] != "active" or current["lab_status"] != "starting":
                    raise MemoryConflict("Preparation was cancelled.")
            if isinstance(recipe, AiManagedLabRecipe):
                url = recipe.lab_url
                self._report_build(live_id, "launching", "Verifying AI-started local lab…", profile=recipe.source)
                if not await self._http_ready(url, accept_any_http=True):
                    raise MemoryConflict("The AI-started web service did not respond on localhost.")
                ready_message = recipe.summary
            else:
                self._report_build(live_id, "launching", "Launching the isolated lab…", profile=recipe.source)
                options = {"on_progress": report} if isinstance(recipe, (BundleRecipe, DynamicBundleRecipe)) else {}
                url = await self.labs.launch(live_id, recipe, flag, **options)
                if not await self._http_ready(url):
                    raise MemoryConflict("The generated web service did not become reachable.")
                ready_message = "Your isolated CTF is ready."
            expires = (datetime.now(UTC) + timedelta(minutes=30)).isoformat()
            with self.memory.connect() as db:
                live = self._live(db, session_id, live_id)
                if live["status"] != "active" or live["lab_status"] != "starting":
                    raise MemoryConflict("Preparation was cancelled.")
                db.execute(
                    "UPDATE live_ctfs SET lab_status='running', lab_url=?, expires_at=? WHERE id=?",
                    (url, expires, live_id),
                )
                self.memory._event(db, "LIVE_LAB_STARTED", session_id,
                                   payload={"live_ref": live_id, "expires_at": expires,
                                            "loopback_only": True, "auto_profile": recipe.source})
                self._report_build(live_id, "ready", ready_message,
                                   profile=recipe.source, finished=True, db=db)
                return self._public(db, self._live(db, session_id, live_id))
        except BaseException as exc:
            try:
                await self.builder.cleanup_ai_lab(live_id)
            except Exception:
                logger.debug("AI lab work cleanup failed for %s", live_id, exc_info=True)
            try:
                await self.labs.stop(live_id)
            except MemoryConflict:
                pass
            message = str(exc) if isinstance(exc, MemoryConflict) else "Automatic build/start failed; cleanup was attempted."
            with self.memory.connect() as db:
                db.execute("UPDATE live_ctfs SET lab_status=CASE WHEN lab_status='stopped' THEN 'stopped' "
                           "ELSE 'failed' END, lab_url=NULL WHERE id=?", (live_id,))
                cancelled = isinstance(exc, asyncio.CancelledError)
                self._report_build(live_id, "cancelled" if cancelled else "failed",
                                   "Preparation cancelled." if cancelled else "Automatic preparation failed.",
                                   error=message[:1000], finished=True, db=db)
                self.memory._event(db, "LIVE_LAB_START_FAILED", session_id,
                                   payload={"live_ref": live_id, "auto_profile": True})
            raise

    def schedule_prepare(self, session_id, live_id, request_id):
        # Only the explicitly approved selection can authorize a background build.
        # The consent fields are bound by the immutable selection input hash.
        with self.memory.connect() as db:
            live = self._live(db, session_id, live_id)
            approved = any(content_hash({
                "request_id": request_id, "candidate_id": live["candidate_id"], "authorized": True,
                "prepare_lab": True, "acknowledge_untrusted_build": True,
                "acknowledge_rootful": rootful,
            }) == live["input_hash"] for rootful in (
                (True,) if self.labs.runtime_mode == "rootful_hardened" else (False, True)
            ))
            if live["status"] != "active" or not live["auto_prepare"] or not approved:
                raise MemoryConflict("An approved automatic-build selection is required.")
        existing = self.jobs.get(live_id)
        if existing and not existing.done():
            return
        async def run():
            token = execution_identity.set(ExecutionIdentity(
                role="learner", tool="launch_live_ctf", learner_id=self.memory.learner_id,
                session_id=session_id, task_id="",
            ))
            try:
                await self.prepare(session_id, live_id, {
                    "request_id": request_id, "acknowledge_local_execution": True,
                    "acknowledge_untrusted_build": True, "acknowledge_rootful": True,
                })
            except Exception:
                logger.exception("Automatic CTF preparation failed for %s", live_id)
            finally:
                execution_identity.reset(token)
        task = asyncio.create_task(run())
        self.jobs[live_id] = task
        def forget(completed):
            if self.jobs.get(live_id) is completed:
                self.jobs.pop(live_id, None)
        task.add_done_callback(forget)

    def schedule_retry_prepare(self, session_id, live_id, submission):
        """Kick off an explicitly approved retry in the background so UI polling shows live progress."""
        data = LabLaunch.model_validate(submission).model_dump()
        if not data["acknowledge_untrusted_build"]:
            raise MemoryConflict("Explicit approval for automatic source build/run is required.")
        if self.labs.runtime_mode == "rootful_hardened" and not data["acknowledge_rootful"]:
            raise MemoryConflict("Explicit acknowledgment of the rootful Docker isolation trade-off is required.")
        with self.memory.connect() as db:
            self.learning._learner(db, session_id, "launch_live_ctf")
            live = self._live(db, session_id, live_id)
            if live["lab_status"] == "running":
                return self._public(db, live)
            if live["lab_status"] == "starting" and live["launch_request_id"] == data["request_id"]:
                return self._public(db, live)
            if live["status"] != "active" or not live["auto_prepare"] or live["lab_status"] not in {"needs_setup", "stopped", "failed"}:
                raise MemoryConflict("This CTF is not eligible for preparation.")
            if db.execute(
                "SELECT 1 FROM live_ctfs WHERE id<>? AND lab_status IN ('starting','running','failed') "
                "AND launch_request_id IS NOT NULL", (live_id,),
            ).fetchone():
                raise MemoryConflict("Stop or reconcile the existing local lab before preparing another.")
            # Mark queued immediately so the returned snapshot reflects starting right away.
            expires = (datetime.now(UTC) + timedelta(minutes=30)).isoformat()
            db.execute(
                "UPDATE live_ctfs SET lab_status='starting', launch_request_id=?, expires_at=?, lab_url=NULL WHERE id=?",
                (data["request_id"], expires, live_id),
            )
            self._report_build(live_id, "queued", "Retrying preparation with AI Docker runner…", db=db)
            public_now = self._public(db, self._live(db, session_id, live_id))
        existing = self.jobs.get(live_id)
        if existing and not existing.done():
            return public_now

        async def run():
            token = execution_identity.set(ExecutionIdentity(
                role="learner", tool="launch_live_ctf", learner_id=self.memory.learner_id,
                session_id=session_id, task_id="",
            ))
            try:
                # Reset lab_status to needs_setup right before prepare() claims starting with the same request_id.
                with self.memory.connect() as db:
                    cur = self._live(db, session_id, live_id)
                    if cur["status"] != "active" or cur["lab_status"] != "starting" or cur["launch_request_id"] != data["request_id"]:
                        return
                    db.execute("UPDATE live_ctfs SET lab_status='needs_setup' WHERE id=?", (live_id,))
                await self.prepare(session_id, live_id, data)
            except Exception:
                logger.exception("Retry CTF preparation failed for %s", live_id)
            finally:
                execution_identity.reset(token)

        task = asyncio.create_task(run())
        self.jobs[live_id] = task

        def forget(completed):
            if self.jobs.get(live_id) is completed:
                self.jobs.pop(live_id, None)

        task.add_done_callback(forget)
        return public_now

    async def launch(self, session_id, live_id, submission):
        data = LabLaunch.model_validate(submission).model_dump()
        if self.labs.runtime_mode == "rootful_hardened" and not data["acknowledge_rootful"]:
            raise MemoryConflict("Explicit acknowledgment of the rootful Docker isolation trade-off is required.")
        with self.memory.connect() as db:
            live = self._live(db, session_id, live_id)
            if live["auto_prepare"]:
                if not data["acknowledge_untrusted_build"]:
                    raise MemoryConflict("Explicit approval for automatic source build/run is required.")
        if live["auto_prepare"]:
            return await self.prepare(session_id, live_id, submission)
        with self.memory.connect() as db:
            self.learning._learner(db, session_id, "launch_live_ctf")
            live = self._live(db, session_id, live_id)
            if live["lab_status"] == "running" and live["launch_request_id"] == data["request_id"]:
                return self._public(db, live)
            if live["status"] != "active" or live["lab_status"] not in {"needs_setup", "stopped", "failed"}:
                raise MemoryConflict("This lab is not eligible for launch; never blindly retry an uncertain launch.")
            if db.execute("SELECT 1 FROM live_ctfs WHERE id<>? AND lab_status IN ('starting','running','failed') "
                          "AND launch_request_id IS NOT NULL", (live_id,)).fetchone():
                raise MemoryConflict("Stop or reconcile the existing local lab before launching another.")
            recipe = self.labs.recipe(self._candidate(db, session_id, live["candidate_id"]))
            flag = "noesis{" + secrets.token_hex(24) + "}"
            expires = (datetime.now(UTC) + timedelta(minutes=15)).isoformat()
            db.execute("INSERT OR REPLACE INTO live_flag_secrets VALUES (?, ?)",
                       (live_id, hashlib.sha256(flag.encode()).hexdigest()))
            db.execute("UPDATE live_ctfs SET lab_status='starting', launch_request_id=?, expires_at=?, lab_url=NULL WHERE id=?",
                       (data["request_id"], expires, live_id))
        try:
            url = await self.labs.launch(live_id, recipe, flag)
            with self.memory.connect() as db:
                live = self._live(db, session_id, live_id)
                if live["status"] != "active" or live["lab_status"] != "starting":
                    raise MemoryConflict("Launch was cancelled.")
                db.execute("UPDATE live_ctfs SET lab_status='running', lab_url=? WHERE id=?", (url, live_id))
                self.memory._event(db, "LIVE_LAB_STARTED", session_id,
                                   payload={"live_ref": live_id, "expires_at": expires, "loopback_only": True})
                return self._public(db, self._live(db, session_id, live_id))
        except BaseException:
            try:
                await self.labs.stop(live_id)
            except MemoryConflict:
                pass  # Do not claim cleanup succeeded; retain failed state.
            with self.memory.connect() as db:
                db.execute("UPDATE live_ctfs SET lab_status='failed', lab_url=NULL WHERE id=?", (live_id,))
                self.memory._event(db, "LIVE_LAB_START_FAILED", session_id, payload={"live_ref": live_id})
            raise

    async def launch_drill(self, session_id, submission):
        data = DrillLaunch.model_validate(submission).model_dump()
        drill = get_builtin_drill(data["drill_id"])
        digest = content_hash(data)
        with self.memory.connect() as db:
            self.learning._require_identity(session_id, "launch_builtin_drill")
            previous = db.execute(
                "SELECT * FROM live_ctfs WHERE session_id=? AND request_id=?",
                (session_id, data["request_id"]),
            ).fetchone()
            if previous:
                if previous["input_hash"] != digest:
                    raise MemoryConflict("Drill launch request ID was reused with different input.")
                return self._public(db, dict(previous))
            self.learning._learner(db, session_id, "launch_builtin_drill")
            if db.execute(
                "SELECT 1 FROM live_ctfs WHERE session_id=? AND status='active'", (session_id,),
            ).fetchone():
                raise MemoryConflict("Stop the active lab in this session before launching another drill.")
            candidate_id = identifier("archive")
            record = {
                "title": drill.title,
                "path": f"builtin/{drill.id}",
                "revision": "0" * 40,
                "source": "builtin_drill",
                "drill_id": drill.id,
                "event": "NoeSIS Instant Lab",
                "category": "web",
                "difficulty": drill.difficulty,
                "estimated_minutes": drill.estimated_minutes,
                "default_probe_path": drill.default_probe_path,
                "summary": drill.summary,
                "why_recommended": drill.summary,
                "source_required": drill.source_required,
                "source_requirement": drill.source_requirement_payload(),
                "source_files": list(drill.source_files.keys()),
                "skill_id": drill.skill_id,
                "ontology_version": self.learning.catalog.version,
                "training_goal": f"Practice {drill.title}",
            }
            record["snapshot_hash"] = content_hash(record)
            db.execute(
                "INSERT INTO archive_candidates (id, session_id, task_id, payload, created_at, batch_id) "
                "VALUES (?, ?, NULL, ?, ?, NULL)",
                (candidate_id, session_id, encoded(record), now()),
            )
            generated = AttemptStart.model_validate({
                "request_id": "drill:" + data["request_id"],
                "title": drill.title,
                "challenge_key": f"builtin:{drill.id}",
                "challenge_version": "1",
                "objective": drill.summary,
                "skill_ids": [drill.skill_id],
                "authorized": True,
            }).model_dump()
            a = self.learning._start_attempt_tx(
                db, session_id, generated, self.learning.catalog.version,
                operation="launch_builtin_drill",
            )
            live_id = identifier("live")
            flag = "noesis{" + secrets.token_hex(16) + "}"
            expires = (datetime.now(UTC) + timedelta(minutes=45)).isoformat()
            db.execute(
                "INSERT INTO live_ctfs "
                "(id, session_id, attempt_id, candidate_id, request_id, input_hash, status, lab_status, "
                "launch_request_id, auto_prepare, expires_at, created_at) "
                "VALUES (?, ?, ?, ?, ?, ?, 'active', 'starting', ?, 0, ?, ?)",
                (live_id, session_id, a["id"], candidate_id, data["request_id"], digest,
                 data["request_id"], expires, now()),
            )
            db.execute(
                "INSERT OR REPLACE INTO live_flag_secrets VALUES (?, ?)",
                (live_id, hashlib.sha256(flag.encode()).hexdigest()),
            )
        try:
            url = await self.builtins.start(live_id, drill.id, flag)
            with self.memory.connect() as db:
                db.execute(
                    "UPDATE live_ctfs SET lab_status='running', lab_url=? WHERE id=?",
                    (url, live_id),
                )
                self.memory._event(
                    db, "LIVE_CTF_SELECTED", session_id, actor="learner",
                    payload={"live_ref": live_id, "attempt_ref": a["id"], "source": "builtin_drill",
                             "drill_id": drill.id, "base_game_points": self.base_points},
                )
                self.memory._event(
                    db, "LIVE_LAB_STARTED", session_id,
                    payload={"live_ref": live_id, "expires_at": expires, "loopback_only": True,
                             "builtin_drill": drill.id},
                )
                return self._public(db, self._live(db, session_id, live_id))
        except BaseException:
            await self.builtins.stop(live_id)
            with self.memory.connect() as db:
                db.execute("UPDATE live_ctfs SET lab_status='failed', lab_url=NULL WHERE id=?", (live_id,))
            raise

    async def verify_teardown(
        self,
        live_id: str,
        *,
        is_builtin: bool,
        lab_url: str | None = None,
    ) -> dict:
        """Verify that neither Docker containers/networks/volumes nor the app port remain active."""
        if is_builtin:
            return await self.builtins.verify_down(live_id, lab_url)
        lab_report = await self.labs.verify_down(live_id, lab_url)
        ai_report = await self.builder.verify_ai_lab_down(live_id)
        remaining_containers = sorted(set(lab_report["remaining_containers"]) | set(ai_report["remaining_containers"]))
        remaining_networks = sorted(set(lab_report["remaining_networks"]) | set(ai_report["remaining_networks"]))
        remaining_volumes = sorted(set(lab_report["remaining_volumes"]) | set(ai_report["remaining_volumes"]))
        docker_down = not (remaining_containers or remaining_networks or remaining_volumes)
        app_down = bool(lab_report["app_down"])
        return {
            "verified": docker_down and app_down,
            "docker_checked": bool(lab_report["docker_checked"] or ai_report["docker_checked"]),
            "docker_down": docker_down,
            "app_down": app_down,
            "forwarder_active": bool(lab_report["forwarder_active"]),
            "lab_url_reachable": bool(lab_report["lab_url_reachable"]),
            "remaining_containers": remaining_containers,
            "remaining_networks": remaining_networks,
            "remaining_volumes": remaining_volumes,
        }

    async def _teardown_resources(self, live_id: str, *, is_builtin: bool, live: dict) -> None:
        if is_builtin or self.builtins.has(live_id):
            await self.builtins.stop(live_id)
            return
        if live["launch_request_id"] or live["auto_prepare"] or live.get("lab_url"):
            await self.builder.cleanup_ai_lab(live_id)
            if live["launch_request_id"] or self.labs.can_contact_docker() or live_id in self.labs.forwards:
                await self.labs.stop(live_id)

    @staticmethod
    def _teardown_failure_detail(report: dict) -> str:
        problems = []
        if report["remaining_containers"]:
            problems.append(f"{len(report['remaining_containers'])} Docker container(s) still present")
        if report["remaining_networks"]:
            problems.append(f"{len(report['remaining_networks'])} Docker network(s) still present")
        if report["remaining_volumes"]:
            problems.append(f"{len(report['remaining_volumes'])} Docker volume(s) still present")
        if report["forwarder_active"]:
            problems.append("loopback forwarder still active")
        if report["lab_url_reachable"]:
            problems.append("challenge app port is still accepting connections")
        return "; ".join(problems) or "resource shutdown could not be verified"

    async def stop(self, session_id, live_id):
        with self.memory.connect() as db:
            self.learning._require_identity(session_id, "stop_live_ctf")
            live = self._live(db, session_id, live_id)
            source = self._candidate(db, session_id, live["candidate_id"])
            is_builtin = self._is_builtin(source)
            if live["lab_status"] == "stopped" and live["status"] != "active" and not live["lab_url"] and not self.builtins.has(live_id):
                return self._public(db, live)
        prev_url = live["lab_url"]
        job = self.jobs.get(live_id)
        if job and not job.done():
            job.cancel()
            await asyncio.gather(job, return_exceptions=True)

        await self._teardown_resources(live_id, is_builtin=is_builtin, live=live)
        report = await self.verify_teardown(live_id, is_builtin=is_builtin, lab_url=prev_url)
        if not report["verified"]:
            # Retry teardown once to handle races with exiting containers or closing sockets.
            await self._teardown_resources(live_id, is_builtin=is_builtin, live=live)
            await asyncio.sleep(0.15)
            report = await self.verify_teardown(live_id, is_builtin=is_builtin, lab_url=prev_url)

        if not report["verified"]:
            detail = self._teardown_failure_detail(report)
            with self.memory.connect() as db:
                db.execute(
                    "UPDATE live_ctfs SET lab_status='failed' WHERE id=?",
                    (live_id,),
                )
                self.memory._event(
                    db, "LIVE_TEARDOWN_INCOMPLETE", session_id, actor="runtime",
                    payload={"live_ref": live_id, **report},
                )
            raise MemoryConflict(f"Lab teardown was not confirmed ({detail}). Retry Stop in Lab Ops.")

        with self.memory.connect() as db:
            db.execute("UPDATE live_ctfs SET status=CASE WHEN status='active' THEN 'stopped' ELSE status END, "
                       "lab_status='stopped', lab_url=NULL, "
                       "completed_at=COALESCE(completed_at, ?) WHERE id=?", (now(), live_id))
            self._close_attempt(db, live, "stopped")
            self.memory._event(
                db, "LIVE_CTF_STOPPED", session_id, actor="learner",
                payload={
                    "live_ref": live_id,
                    "teardown_verified": True,
                    "docker_down": report["docker_down"],
                    "app_down": report["app_down"],
                },
            )
            return self._public(db, self._live(db, session_id, live_id)) | {"teardown": report}

    async def stop_session_labs(self, session_id: str) -> list[dict]:
        """Stop and verify teardown of all active or unstopped labs in a session."""
        with self.memory.read_connect() as db:
            self.memory._session(db, session_id)
            rows = db.execute(
                "SELECT id FROM live_ctfs WHERE session_id=? "
                "AND (status='active' OR lab_status IN ('starting','running','failed')) "
                "ORDER BY rowid DESC",
                (session_id,),
            ).fetchall()
        stopped = []
        for row in rows:
            stopped.append(await self.stop(session_id, row["id"]))
        return stopped

    def _close_attempt(self, db, live, outcome):
        db.execute("UPDATE challenge_attempts SET status='closed', outcome=?, closed_at=? WHERE id=? AND status='active'",
                   (outcome, now(), live["attempt_id"]))
        db.execute("UPDATE sessions SET phase='consolidating', updated_at=? WHERE id=?", (now(), live["session_id"]))

    def submit_flag(self, session_id, live_id, submission):
        data = FlagSubmission.model_validate(submission).model_dump()
        digest = content_hash(data)
        with self.memory.connect() as db:
            self.learning._require_identity(session_id, "submit_live_flag")
            live = self._live(db, session_id, live_id)
            previous = db.execute("SELECT * FROM live_flag_checks WHERE live_id=? AND request_id=?",
                                  (live_id, data["request_id"])).fetchone()
            if previous:
                if previous["input_hash"] != digest:
                    raise MemoryConflict("Flag request ID was reused with different input.")
                return {"correct": bool(previous["correct"]), "ctf": self._public(db, live)}
            self.learning._learner(db, session_id, "submit_live_flag")
            secret = db.execute("SELECT digest FROM live_flag_secrets WHERE live_id=?", (live_id,)).fetchone()
            if live["status"] != "active" or live["lab_status"] != "running" or not secret:
                raise MemoryConflict("A running lab with a configured private flag verifier is required.")
            if live["expires_at"] <= now():
                raise MemoryConflict("This lab has expired. Stop it before starting a fresh instance.")
            checks = db.execute("SELECT COUNT(*) FROM live_flag_checks WHERE live_id=?", (live_id,)).fetchone()[0]
            if checks >= 200:
                raise MemoryConflict("This instance has reached its flag-check limit.")
            correct = hmac.compare_digest(hashlib.sha256(data["flag"].encode()).hexdigest(), secret["digest"])
            db.execute("INSERT INTO live_flag_checks VALUES (?, ?, ?, ?, ?, ?)",
                       (identifier("flag_check"), live_id, data["request_id"], digest, int(correct), now()))
            if correct:
                db.execute("UPDATE live_ctfs SET status='solved', completed_at=? WHERE id=?", (now(), live_id))
                self._close_attempt(db, live, "self_reported_complete")
            self.memory._event(db, "LIVE_FLAG_CHECKED", session_id, actor="learner",
                               payload={"live_ref": live_id, "correct": correct, "proficiency_changed": False})
            return {"correct": correct, "ctf": self._public(db, self._live(db, session_id, live_id))}

    def charge_hint(self, db, task):
        message = db.execute("SELECT content FROM messages WHERE id=?", (task["message_id"],)).fetchone()
        if not message or not self.is_hint_request(message["content"]):
            return
        live = db.execute("SELECT * FROM live_ctfs WHERE attempt_id=? AND status='active'", (task["attempt_id"],)).fetchone()
        if not live:
            return
        previous = db.execute("SELECT 1 FROM live_point_events WHERE task_id=?", (task["id"],)).fetchone()
        if previous:
            return
        db.execute("INSERT INTO live_point_events VALUES (?, ?, ?, -5, ?)",
                   (identifier("points"), live["id"], task["id"], now()))
        self.memory._event(db, "LIVE_HINT_CHARGED", live["session_id"], task_id=task["id"],
                            payload={"live_ref": live["id"], "delta": -5, "proficiency_changed": False})

    @staticmethod
    def is_hint_request(message):
        return message.strip().split(maxsplit=1)[0].casefold() == "/hint" if message.strip() else False

    async def source(self, session_id, live_id, *, path, request_id, acknowledge_spoilers):
        if acknowledge_spoilers is not True:
            raise MemoryConflict("Acknowledge possible source/solution exposure first.")
        with self.memory.read_connect() as db:
            self.learning._learner(db, session_id, "download_live_source")
            live = self._live(db, session_id, live_id)
            source = self._candidate(db, session_id, live["candidate_id"])
        if path not in source.get("source_files", []):
            raise MemoryConflict("Choose a listed source file from this challenge.")
        if self._is_builtin(source):
            data = bytearray(self.builtins.source_bytes(source["drill_id"], path))
        else:
            archive_path(source["path"] + "/" + path)
            url = f"https://raw.githubusercontent.com/sajjadium/ctf-archives/{source['revision']}/{quote(source['path'] + '/' + path, safe='/')}"
            async with httpx.AsyncClient(timeout=30, follow_redirects=False) as client:
                async with client.stream("GET", url) as response:
                    response.raise_for_status()
                    data = bytearray()
                    async for chunk in response.aiter_bytes():
                        data.extend(chunk)
                        if len(data) > 8_000_000:
                            raise MemoryConflict("Source file exceeds the 8 MB download limit.")
        with self.memory.connect() as db:
            self.learning._learner(db, session_id, "download_live_source")
            a = self.learning._attempt(db, session_id, live["attempt_id"])
            key = "source:" + request_id
            existing = db.execute("SELECT notes FROM challenge_exposure WHERE attempt_id=? AND request_id=?",
                                  (a["id"], key)).fetchone()
            if existing and existing["notes"] != path:
                raise MemoryConflict("Source request key was reused with a different file.")
            if not existing:
                self.learning._exposure(db, a, key, "potential_solution_exposure", "platform", path)
        return bytes(data)

    async def source_preview(self, session_id, live_id, *, path, request_id, acknowledge_spoilers):
        raw = await self.source(
            session_id, live_id, path=path, request_id=request_id,
            acknowledge_spoilers=acknowledge_spoilers,
        )
        with self.memory.read_connect() as db:
            live = self._live(db, session_id, live_id)
            source = self._candidate(db, session_id, live["candidate_id"])
        limit = 200_000
        truncated = len(raw) > limit
        decoded = raw[:limit].decode("utf-8", errors="replace")
        # Built-in drills ship curated redacted code using __NOESIS_FLAG__ placeholders.
        text = decoded if self._is_builtin(source) else without_flags(decoded)
        return {
            "path": path,
            "language": self._guess_language(path),
            "content": text,
            "line_count": text.count("\n") + (1 if text else 0),
            "truncated": truncated,
        }

    async def probe(self, session_id, live_id, submission):
        """Send one bounded HTTP request strictly to the active lab's loopback URL."""
        data = LabProbeRequest.model_validate(submission)
        with self.memory.read_connect() as db:
            self.learning._learner(db, session_id, "probe_live_lab")
            live = self._live(db, session_id, live_id)
            if live["status"] != "active" or live["lab_status"] != "running" or not live["lab_url"]:
                raise MemoryConflict("Start the lab before sending requests via the HTTP Repeater.")
            base_url = live["lab_url"].rstrip("/")
        if not re.fullmatch(r"http://127\.0\.0\.1:\d{1,5}", base_url):
            raise MemoryConflict("HTTP Repeater only permits active loopback lab instances.")
        target = base_url + data.path
        started = time.perf_counter()
        async with httpx.AsyncClient(timeout=8.0, follow_redirects=False, trust_env=False) as client:
            async with client.stream(
                data.method,
                target,
                headers=data.headers,
                content=data.body.encode("utf-8") if data.body is not None and data.method not in {"GET", "HEAD"} else None,
            ) as response:
                chunks = bytearray()
                truncated = False
                max_bytes = 131_072
                async for chunk in response.aiter_bytes():
                    remaining = max_bytes - len(chunks)
                    if remaining <= 0:
                        truncated = True
                        break
                    if len(chunk) > remaining:
                        chunks.extend(chunk[:remaining])
                        truncated = True
                        break
                    chunks.extend(chunk)
                elapsed_ms = round((time.perf_counter() - started) * 1000, 1)
                req_lines = [f"{data.method} {data.path} HTTP/1.1"]
                for k, v in data.headers.items():
                    req_lines.append(f"{k}: {v}")
                if data.body and data.method not in {"GET", "HEAD"}:
                    req_lines.append("")
                    req_lines.append(data.body)
                return {
                    "url": target,
                    "method": data.method,
                    "status_code": response.status_code,
                    "reason": response.reason_phrase or "",
                    "elapsed_ms": elapsed_ms,
                    "request_raw": "\n".join(req_lines),
                    "response_headers": [{"name": k, "value": v} for k, v in response.headers.multi_items()],
                    "response_body": chunks.decode("utf-8", errors="replace"),
                    "truncated": truncated,
                }

    async def expire(self):
        """Reap expired labs AND retry teardown for already-finished labs that failed cleanup."""
        with self.memory.read_connect() as db:
            rows = db.execute(
                "SELECT l.*, json_extract(c.payload, '$.source') AS source_kind "
                "FROM live_ctfs l JOIN archive_candidates c ON c.id=l.candidate_id "
                "WHERE l.lab_status IN ('starting','running','failed') "
                "AND (l.expires_at<=? OR l.status<>'active')",
                (now(),),
            ).fetchall()
        for row in rows:
            live = dict(row)
            job = self.jobs.get(live["id"])
            if job and not job.done():
                continue
            is_builtin = live["source_kind"] == "builtin_drill" or self.builtins.has(live["id"])
            try:
                await self._teardown_resources(live["id"], is_builtin=is_builtin, live=live)
                report = await self.verify_teardown(live["id"], is_builtin=is_builtin, lab_url=live["lab_url"])
                if not report["verified"]:
                    logger.warning("Reaper teardown incomplete for %s: %s", live["id"], self._teardown_failure_detail(report))
                    continue
                event_type = "LIVE_LAB_RECONCILED" if live["status"] != "active" else "LIVE_LAB_EXPIRED"
                with self.memory.connect() as db:
                    db.execute("UPDATE live_ctfs SET lab_status='stopped', lab_url=NULL WHERE id=?", (live["id"],))
                    self.memory._event(
                        db, event_type, live["session_id"],
                        payload={"live_ref": live["id"], "teardown_verified": True},
                    )
            except Exception:
                logger.warning("Managed lab cleanup was not confirmed for %s; will retry.", live["id"])

    async def cleanup_all(self):
        """On startup/shutdown, reconcile and verify teardown of all service-owned labs."""
        await self.builtins.stop_all()
        with self.memory.read_connect() as db:
            rows = db.execute(
                "SELECT l.*, json_extract(c.payload, '$.source') AS source_kind "
                "FROM live_ctfs l JOIN archive_candidates c ON c.id=l.candidate_id "
                "WHERE l.lab_status IN ('starting','running','failed') "
                "AND (l.launch_request_id IS NOT NULL OR l.auto_prepare=1 "
                "     OR json_extract(c.payload, '$.source')='builtin_drill')"
            ).fetchall()
        failures = []
        for row in rows:
            live = dict(row)
            is_builtin = live["source_kind"] == "builtin_drill"
            try:
                if not is_builtin:
                    await self._teardown_resources(live["id"], is_builtin=False, live=live)
                report = await self.verify_teardown(live["id"], is_builtin=is_builtin, lab_url=live["lab_url"])
                if not report["verified"]:
                    failures.append(f"{live['id']}: {self._teardown_failure_detail(report)}")
                    continue
                with self.memory.connect() as db:
                    db.execute("UPDATE live_ctfs SET lab_status='stopped', lab_url=NULL WHERE id=?", (live["id"],))
                    self.memory._event(
                        db, "LIVE_LAB_RECONCILED", live["session_id"],
                        payload={"live_ref": live["id"], "teardown_verified": True},
                    )
            except Exception as exc:
                failures.append(f"{live['id']}: {exc}")
        if failures:
            raise MemoryConflict("Managed lab reconciliation incomplete: " + "; ".join(failures))
