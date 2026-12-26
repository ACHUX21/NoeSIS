"""Local learner state. Agents use scoped methods, never SQL or score writes.

Events and their projections commit together. A cancelled/interrupted task is
never retried automatically: an external side effect may already have occurred.
"""

import fcntl
import hashlib
import json
import os
import sqlite3
from contextlib import closing, contextmanager
from datetime import UTC, datetime
from pathlib import Path
from uuid import uuid4
from .contracts import EvaluationSubmission, execution_identity
from .evidence_contracts import MIGRATION_2
from .catalog_contracts import MIGRATION_3
from .formative_contracts import MIGRATION_4
from .live_contracts import MIGRATION_5, MIGRATION_6
from .artifacts import ArtifactStore, ArtifactIntegrityError

MIGRATION_7 = """
BEGIN IMMEDIATE;
ALTER TABLE sessions ADD COLUMN archived_at TEXT;
PRAGMA user_version=7;
COMMIT;
"""


class MemoryConflict(ValueError):
    pass


def identifier(prefix: str) -> str:
    return f"{prefix}_{uuid4().hex}"


def now() -> str:
    return datetime.now(UTC).isoformat()


def encoded(value: object) -> str:
    return json.dumps(value, sort_keys=True, ensure_ascii=False, separators=(",", ":"))


class MemoryGateway:
    """Single-learner, single-runtime SQLite gateway with explicit transactions."""

    learner_id = "learner_001"

    def __init__(self, path: Path):
        self.path = Path(path)
        self.path.parent.mkdir(parents=True, exist_ok=True, mode=0o700)
        # Create privately before SQLite can create its WAL/SHM files.
        fd = os.open(self.path, os.O_CREAT | os.O_RDWR, 0o600)
        os.close(fd)
        os.chmod(self.path, 0o600)
        with closing(sqlite3.connect(self.path)) as db:
            db.execute("PRAGMA journal_mode=WAL")
            version = db.execute("PRAGMA user_version").fetchone()[0]
            if version not in (0, 1, 2, 3, 4, 5, 6, 7):
                raise RuntimeError("Unsupported learner database schema; refusing to overwrite it.")
            if version < 7:
                self._migrate(db)

    def _migrate(self, db):
        # Never migrate underneath a live (possibly older) app. Recheck after
        # acquiring the lease so concurrent initializers cannot run ALTER twice.
        with self._exclusive_lease():
            version = db.execute("PRAGMA user_version").fetchone()[0]
            if version == 7:
                return
            if version not in (0, 1, 2, 3, 4, 5, 6):
                raise RuntimeError("Unsupported learner database schema.")
            if version < 2:
                self._migrate_foundation(db)
                db.executescript(MIGRATION_2)
            if db.execute("PRAGMA user_version").fetchone()[0] == 2:
                db.executescript(MIGRATION_3)
            if db.execute("PRAGMA user_version").fetchone()[0] == 3:
                db.executescript(MIGRATION_4)
            if db.execute("PRAGMA user_version").fetchone()[0] == 4:
                db.executescript(MIGRATION_5)
            if db.execute("PRAGMA user_version").fetchone()[0] == 5:
                db.executescript(MIGRATION_6)
            if db.execute("PRAGMA user_version").fetchone()[0] == 6:
                db.executescript(MIGRATION_7)

    @staticmethod
    def _migrate_foundation(db):
        db.executescript("""
                BEGIN IMMEDIATE;
                CREATE TABLE IF NOT EXISTS sessions (
                    id TEXT PRIMARY KEY, learner_id TEXT NOT NULL,
                    goal TEXT NOT NULL, mode TEXT NOT NULL CHECK(mode IN ('guided', 'independent')),
                    phase TEXT NOT NULL, runtime_status TEXT NOT NULL,
                    created_at TEXT NOT NULL, updated_at TEXT NOT NULL
                );
                CREATE TABLE IF NOT EXISTS tasks (
                    id TEXT PRIMARY KEY, session_id TEXT NOT NULL REFERENCES sessions(id),
                    request_id TEXT NOT NULL, input_hash TEXT NOT NULL,
                    message_id TEXT NOT NULL, status TEXT NOT NULL,
                    result TEXT, error_code TEXT, created_at TEXT NOT NULL, updated_at TEXT NOT NULL,
                    UNIQUE(session_id, request_id)
                );
                CREATE UNIQUE INDEX IF NOT EXISTS one_active_task
                    ON tasks(session_id) WHERE status IN ('pending', 'running');
                CREATE TABLE IF NOT EXISTS messages (
                    id TEXT PRIMARY KEY, session_id TEXT NOT NULL REFERENCES sessions(id),
                    task_id TEXT NOT NULL REFERENCES tasks(id),
                    role TEXT NOT NULL CHECK(role IN ('learner', 'assistant')),
                    content TEXT NOT NULL, created_at TEXT NOT NULL,
                    UNIQUE(task_id, role)
                );
                CREATE TABLE IF NOT EXISTS histories (
                    session_id TEXT PRIMARY KEY REFERENCES sessions(id), history TEXT NOT NULL
                );
                CREATE TABLE IF NOT EXISTS threads (
                    session_id TEXT NOT NULL REFERENCES sessions(id),
                    id TEXT NOT NULL, agent TEXT NOT NULL, title TEXT NOT NULL,
                    history TEXT NOT NULL, PRIMARY KEY(session_id, id)
                );
                CREATE TABLE IF NOT EXISTS evaluation_proposals (
                    id TEXT PRIMARY KEY, session_id TEXT NOT NULL REFERENCES sessions(id),
                    task_id TEXT NOT NULL REFERENCES tasks(id), fingerprint TEXT NOT NULL,
                    payload TEXT NOT NULL, validation_status TEXT NOT NULL DEFAULT 'proposed'
                        CHECK(validation_status = 'proposed'),
                    created_at TEXT NOT NULL, UNIQUE(task_id, fingerprint)
                );
                CREATE TABLE IF NOT EXISTS event_log (
                    sequence INTEGER PRIMARY KEY AUTOINCREMENT, event_id TEXT NOT NULL UNIQUE,
                    schema_version INTEGER NOT NULL, event_type TEXT NOT NULL,
                    actor TEXT NOT NULL, learner_id TEXT NOT NULL,
                    session_id TEXT NOT NULL REFERENCES sessions(id), task_id TEXT,
                    correlation_id TEXT NOT NULL, causation_id TEXT,
                    payload TEXT NOT NULL, created_at TEXT NOT NULL
                );
                PRAGMA user_version=1;
                COMMIT;
            """)

    @contextmanager
    def connect(self):
        db = sqlite3.connect(self.path, timeout=10)
        db.row_factory = sqlite3.Row
        db.execute("PRAGMA foreign_keys=ON")
        try:
            db.execute("BEGIN IMMEDIATE")
            yield db
            db.commit()
        except BaseException:
            db.rollback()
            raise
        finally:
            db.close()

    @contextmanager
    def read_connect(self):
        """Read-only snapshot connection without acquiring a SQLite write lock."""
        db = sqlite3.connect(self.path, timeout=10)
        db.row_factory = sqlite3.Row
        db.execute("PRAGMA foreign_keys=ON")
        db.execute("PRAGMA query_only=ON")
        try:
            yield db
        finally:
            db.close()

    @contextmanager
    def _exclusive_lease(self):
        path = self.path.with_suffix(".runtime.lock")
        fd = os.open(path, os.O_CREAT | os.O_RDWR, 0o600)
        try:
            try:
                fcntl.flock(fd, fcntl.LOCK_EX | fcntl.LOCK_NB)
            except BlockingIOError as exc:
                raise RuntimeError("This learner database already has an active NoeSIS runtime.") from exc
            yield
        finally:
            os.close(fd)

    @contextmanager
    def runtime_lease(self):
        """Prevent another worker from recovering or migrating a live runtime."""
        with self._exclusive_lease():
            self.recover_interrupted()
            yield

    def _event(self, db, kind, session_id, *, task_id=None, actor="runtime", payload=None):
        previous = db.execute(
            "SELECT event_id FROM event_log WHERE session_id=? ORDER BY sequence DESC LIMIT 1",
            (session_id,),
        ).fetchone()
        db.execute(
            "INSERT INTO event_log VALUES (NULL, ?, 1, ?, ?, ?, ?, ?, ?, ?, ?, ?)",
            (identifier("evt"), kind, actor, self.learner_id, session_id, task_id,
             task_id or session_id, previous["event_id"] if previous else None,
             encoded(payload or {}), now()),
        )

    def _session(self, db, session_id):
        row = db.execute(
            "SELECT * FROM sessions WHERE id=? AND learner_id=?", (session_id, self.learner_id)
        ).fetchone()
        if row is None:
            raise KeyError("Session not found.")
        return dict(row)

    def _task(self, db, task_id):
        row = db.execute(
            "SELECT tasks.* FROM tasks JOIN sessions ON sessions.id=tasks.session_id "
            "WHERE tasks.id=? AND sessions.learner_id=?", (task_id, self.learner_id),
        ).fetchone()
        if row is None:
            raise KeyError("Task not found.")
        result = dict(row)
        result["result"] = json.loads(result["result"]) if result["result"] else None
        return result

    def create_session(self, goal: str) -> dict:
        session_id, at = identifier("session"), now()
        with self.connect() as db:
            db.execute(
                "INSERT INTO sessions (id, learner_id, goal, mode, phase, runtime_status, created_at, updated_at) "
                "VALUES (?, ?, ?, 'guided', 'planning', 'waiting', ?, ?)",
                (session_id, self.learner_id, goal, at, at),
            )
            self._event(db, "SESSION_STARTED", session_id, payload={"goal": goal, "mode": "guided"})
            return self._session(db, session_id)

    def archive_session(self, session_id: str, archived: bool = True) -> dict:
        with self.connect() as db:
            self._session(db, session_id)
            stamp = now()
            db.execute(
                "UPDATE sessions SET archived_at=?, updated_at=? WHERE id=? AND learner_id=?",
                (stamp if archived else None, stamp, session_id, self.learner_id),
            )
            self._event(
                db,
                "SESSION_ARCHIVED" if archived else "SESSION_UNARCHIVED",
                session_id,
                actor="learner",
                payload={"archived": bool(archived)},
            )
            return self._session(db, session_id)

    def rename_session(self, session_id: str, goal: str) -> dict:
        cleaned = goal.strip()
        if not cleaned or len(cleaned) > 2000:
            raise ValueError("Goal must be between 1 and 2000 characters.")
        with self.connect() as db:
            self._session(db, session_id)
            db.execute(
                "UPDATE sessions SET goal=?, updated_at=? WHERE id=? AND learner_id=?",
                (cleaned, now(), session_id, self.learner_id),
            )
            self._event(
                db,
                "SESSION_RENAMED",
                session_id,
                actor="learner",
                payload={"goal": cleaned},
            )
            return self._session(db, session_id)

    def list_sessions(self, *, include_archived: bool = False) -> list[dict]:
        archive_clause = "" if include_archived else " AND s.archived_at IS NULL"
        with self.read_connect() as db:
            return [dict(row) for row in db.execute(
                f"""
                SELECT s.*,
                    (SELECT COUNT(*) FROM messages m WHERE m.session_id = s.id) AS message_count,
                    (SELECT l.lab_status FROM live_ctfs l
                     WHERE l.session_id = s.id AND l.status = 'active'
                     ORDER BY l.rowid DESC LIMIT 1) AS active_lab_status,
                    (SELECT json_extract(c.payload, '$.title') FROM live_ctfs l
                     JOIN archive_candidates c ON c.id = l.candidate_id
                     WHERE l.session_id = s.id AND l.status = 'active'
                     ORDER BY l.rowid DESC LIMIT 1) AS active_lab_title
                FROM sessions s
                WHERE s.learner_id=?{archive_clause}
                ORDER BY s.updated_at DESC, s.created_at DESC
                LIMIT 100
                """,
                (self.learner_id,),
            )]

    def session(self, session_id: str) -> dict:
        with self.read_connect() as db:
            result = self._session(db, session_id)
            result["messages"] = [dict(row) for row in db.execute(
                "SELECT id, task_id, role, content, created_at FROM messages "
                "WHERE session_id=? ORDER BY rowid", (session_id,),
            )]
            result["evaluations"] = [
                {"id": row["id"], "validation_status": row["validation_status"],
                 "evaluation": json.loads(row["payload"])}
                for row in db.execute(
                    "SELECT * FROM evaluation_proposals WHERE session_id=? ORDER BY rowid",
                    (session_id,),
                )
            ]
            result["tasks"] = [dict(row) for row in db.execute(
                "SELECT id, status, error_code FROM tasks WHERE session_id=? ORDER BY rowid",
                (session_id,),
            )]
            return result

    def transition(self, session_id: str, action: str) -> dict:
        with self.connect() as db:
            session = self._session(db, session_id)
            expected, target = {"pause": ("waiting", "paused"), "resume": ("paused", "waiting"),
                                "complete": ("waiting", "completed")}[action]
            if session["runtime_status"] != expected:
                raise MemoryConflict(f"Cannot {action} a {session['runtime_status']} session.")
            if action == "complete" and db.execute(
                "SELECT 1 FROM challenge_attempts WHERE session_id=? AND status='active'", (session_id,),
            ).fetchone():
                raise MemoryConflict("Close the active challenge attempt before completing the session.")
            phase = "completed" if action == "complete" else session["phase"]
            db.execute(
                "UPDATE sessions SET runtime_status=?, phase=?, updated_at=? WHERE id=?",
                (target, phase, now(), session_id),
            )
            event = {"pause": "SESSION_PAUSED", "resume": "SESSION_RESUMED", "complete": "SESSION_COMPLETED"}[action]
            self._event(db, event, session_id, actor="learner")
            return self._session(db, session_id)

    def begin_task(self, session_id: str, request_id: str, message: str, model: str) -> tuple[dict, bool]:
        fingerprint = hashlib.sha256(encoded([message, model]).encode()).hexdigest()
        with self.connect() as db:
            session = self._session(db, session_id)
            existing = db.execute(
                "SELECT id, input_hash, attempt_id FROM tasks WHERE session_id=? AND request_id=?",
                (session_id, request_id),
            ).fetchone()
            if existing:
                if existing["input_hash"] != fingerprint:
                    raise MemoryConflict("Request ID was already used with different input.")
                current = db.execute(
                    "SELECT id FROM challenge_attempts WHERE session_id=? AND status='active'", (session_id,),
                ).fetchone()
                if current and current["id"] != existing["attempt_id"]:
                    raise MemoryConflict("This request belongs to a different learning attempt.")
                return self._task(db, existing["id"]), False
            if session["runtime_status"] != "waiting" or session["mode"] != "guided":
                raise MemoryConflict("Session is not available for guided learning.")
            task_id, message_id, at = identifier("task"), identifier("message"), now()
            attempt = db.execute(
                "SELECT id FROM challenge_attempts WHERE session_id=? AND status='active'", (session_id,),
            ).fetchone()
            attempt_id = attempt["id"] if attempt else None
            db.execute(
                "INSERT INTO tasks (id, session_id, request_id, input_hash, message_id, status, "
                "result, error_code, created_at, updated_at, attempt_id) "
                "VALUES (?, ?, ?, ?, ?, 'pending', NULL, NULL, ?, ?, ?)",
                (task_id, session_id, request_id, fingerprint, message_id, at, at, attempt_id),
            )
            db.execute("INSERT INTO messages VALUES (?, ?, ?, 'learner', ?, ?)",
                       (message_id, session_id, task_id, message, at))
            db.execute(
                "UPDATE sessions SET runtime_status='running', phase=?, updated_at=? WHERE id=?",
                ("practicing" if attempt_id else "learning", at, session_id),
            )
            self._event(db, "TASK_CREATED", session_id, task_id=task_id,
                        actor="learner", payload={"message_ref": message_id, "attempt_ref": attempt_id})
            return self._task(db, task_id), True

    def task(self, task_id: str) -> dict:
        with self.read_connect() as db:
            return self._task(db, task_id)

    def start_task(self, task_id: str):
        with self.connect() as db:
            task = self._task(db, task_id)
            if task["status"] != "pending":
                raise MemoryConflict("Task is no longer pending.")
            db.execute("UPDATE tasks SET status='running', updated_at=? WHERE id=?", (now(), task_id))
            self._event(db, "TASK_STARTED", task["session_id"], task_id=task_id)

    def require_active(self, session_id: str, task_id: str) -> dict:
        with self.connect() as db:
            return self._active(db, session_id, task_id)

    def _active(self, db, session_id, task_id):
        session = self._session(db, session_id)
        task = self._task(db, task_id)
        if task["session_id"] != session_id or task["status"] != "running":
            raise MemoryConflict("Tool task is not active in this session.")
        if session["runtime_status"] != "running":
            raise MemoryConflict("Session is not running.")
        return session

    def histories(self, session_id: str) -> tuple[list, list[dict]]:
        with self.read_connect() as db:
            self._session(db, session_id)
            main = db.execute("SELECT history FROM histories WHERE session_id=?", (session_id,)).fetchone()
            threads = [dict(row) for row in db.execute(
                "SELECT id, agent, title, history FROM threads WHERE session_id=?", (session_id,),
            )]
            for thread in threads:
                thread["history"] = json.loads(thread["history"])
            return json.loads(main["history"]) if main else [], threads

    def save_thread(self, session_id, task_id, thread: dict):
        with self.connect() as db:
            self._active(db, session_id, task_id)
            db.execute(
                "INSERT INTO threads VALUES (?, ?, ?, ?, ?) ON CONFLICT(session_id, id) "
                "DO UPDATE SET title=excluded.title, history=excluded.history",
                (session_id, thread["id"], thread["agent"], thread["title"], encoded(thread["history"])),
            )
            self._event(db, "SPECIALIST_RESULT_RECORDED", session_id, task_id=task_id,
                        payload={"agent": thread["agent"], "thread_ref": thread["id"]})

    def finish_task(self, task_id: str, result: dict, history: list | None):
        with self.connect() as db:
            task = self._task(db, task_id)
            self._active(db, task["session_id"], task_id)
            db.execute("UPDATE tasks SET status='completed', result=?, updated_at=? WHERE id=?",
                       (encoded(result), now(), task_id))
            db.execute("INSERT INTO messages VALUES (?, ?, ?, 'assistant', ?, ?)",
                       (identifier("message"), task["session_id"], task_id, result["reply"], now()))
            if history is not None:
                db.execute(
                    "INSERT INTO histories VALUES (?, ?) ON CONFLICT(session_id) DO UPDATE SET history=excluded.history",
                    (task["session_id"], encoded(history)),
                )
            db.execute("UPDATE sessions SET runtime_status='waiting', updated_at=? WHERE id=?",
                       (now(), task["session_id"]))
            self._event(db, "TASK_COMPLETED", task["session_id"], task_id=task_id)

    def stop_task(self, task_id: str, status: str, error_code: str):
        if status not in {"cancelled", "failed", "interrupted"}:
            raise ValueError("Invalid terminal status.")
        with self.connect() as db:
            task = self._task(db, task_id)
            if task["status"] not in {"pending", "running"}:
                return
            db.execute("UPDATE tasks SET status=?, error_code=?, updated_at=? WHERE id=?",
                       (status, error_code, now(), task_id))
            db.execute("UPDATE sessions SET runtime_status='waiting', updated_at=? WHERE id=?",
                       (now(), task["session_id"]))
            self._event(db, f"TASK_{status.upper()}", task["session_id"], task_id=task_id,
                        payload={"error_code": error_code})

    def recover_interrupted(self):
        # Called only while the exclusive runtime lease is held.
        with self.connect() as db:
            tasks = db.execute("SELECT * FROM tasks WHERE status IN ('pending', 'running')").fetchall()
            for task in tasks:
                db.execute(
                    "UPDATE tasks SET status='interrupted', error_code='runtime_restarted', updated_at=? WHERE id=?",
                    (now(), task["id"]),
                )
                db.execute("UPDATE sessions SET runtime_status='waiting', updated_at=? WHERE id=?",
                           (now(), task["session_id"]))
                self._event(db, "TASK_INTERRUPTED", task["session_id"], task_id=task["id"],
                            payload={"error_code": "runtime_restarted", "automatic_retry": False})

    def audit_tool(self, session_id, task_id, name, role, status):
        with self.connect() as db:
            self._session(db, session_id)
            self._event(db, "TOOL_" + status.upper(), session_id, task_id=task_id,
                        actor=role, payload={"tool": name})

    def propose_evaluation(self, session_id, task_id, evaluation: dict, *, model_id=None) -> dict:
        caller = execution_identity.get()
        if (
            caller is None or caller.role != "examiner" or caller.tool != "submit_answer_evaluation"
            or caller.learner_id != self.learner_id
            or caller.session_id != session_id or caller.task_id != task_id
        ):
            raise MemoryConflict("Evaluation submission requires a scoped Examiner capability.")
        evaluation = EvaluationSubmission.model_validate(evaluation).model_dump(mode="json")
        evaluation["evaluator"] = {"agent": "examiner", "model": model_id, "schema_version": 1}
        with self.connect() as db:
            session = self._active(db, session_id, task_id)
            if session["mode"] != "guided":
                raise MemoryConflict("This evaluation workflow is available only in guided mode.")
            refs = evaluation["evidence_refs"]
            task = self._task(db, task_id)
            if task["attempt_id"]:
                attempt = db.execute(
                    "SELECT skill_ids, ontology_version FROM challenge_attempts WHERE id=?", (task["attempt_id"],),
                ).fetchone()
                if evaluation["skill"] not in json.loads(attempt["skill_ids"]):
                    raise MemoryConflict("Evaluation competency must belong to the active attempt.")
                evaluation["attempt_ref"] = task["attempt_id"]
                evaluation["ontology_version"] = attempt["ontology_version"]
            for ref in refs:
                message = db.execute(
                    "SELECT tasks.attempt_id FROM messages JOIN tasks ON tasks.id=messages.task_id "
                    "WHERE messages.id=? AND messages.session_id=? AND messages.role='learner'",
                    (ref, session_id),
                ).fetchone()
                if message and (not task["attempt_id"] or message["attempt_id"] == task["attempt_id"]):
                    continue
                artifact = db.execute(
                    "SELECT * FROM artifacts WHERE id=? AND session_id=? AND attempt_id=? "
                    "AND share_with_agents=1", (ref, session_id, task["attempt_id"]),
                ).fetchone()
                if not artifact:
                    raise MemoryConflict(
                        "Evaluation references must identify learner messages or shared artifacts in scope."
                    )
                try:
                    ArtifactStore(self.path.parent / "artifacts").read(artifact["digest"], artifact["size"])
                except ArtifactIntegrityError:
                    raise MemoryConflict("Artifact integrity could not be verified; no evidence accepted.") from None
            fingerprint = hashlib.sha256(encoded(evaluation).encode()).hexdigest()
            existing = db.execute(
                "SELECT id FROM evaluation_proposals WHERE task_id=? AND fingerprint=?",
                (task_id, fingerprint),
            ).fetchone()
            proposal_id = existing["id"] if existing else identifier("evaluation")
            if not existing:
                db.execute("INSERT INTO evaluation_proposals VALUES (?, ?, ?, ?, ?, 'proposed', ?)",
                           (proposal_id, session_id, task_id, fingerprint, encoded(evaluation), now()))
                self._event(db, "ANSWER_EVALUATION_PROPOSED", session_id, task_id=task_id,
                            actor="examiner", payload={"evaluation_ref": proposal_id, "evidence_refs": refs})
            return {"evaluation_ref": proposal_id, "validation_status": "proposed",
                    "proficiency_changed": False}

    def events(self, session_id: str) -> list[dict]:
        with self.read_connect() as db:
            self._session(db, session_id)
            return [{**dict(row), "payload": json.loads(row["payload"])} for row in db.execute(
                "SELECT * FROM event_log WHERE session_id=? ORDER BY sequence", (session_id,),
            )]
