"""Archive selection and game points; never proficiency or arbitrary execution."""

from typing import Literal
from pydantic import BaseModel, ConfigDict, Field, field_validator, model_validator
from .evidence_contracts import Submission


class ArchiveSearch(BaseModel):
    model_config = ConfigDict(extra="forbid", str_strip_whitespace=True)
    query: str = Field(min_length=1, max_length=200)
    skill_id: str = Field(default="web.authorization", min_length=1, max_length=120)
    limit: int = Field(default=5, ge=1, le=8)


class CandidateInput(BaseModel):
    model_config = ConfigDict(extra="forbid")
    candidate_id: str = Field(pattern=r"^archive_[a-f0-9]{32}$")


class LiveSelection(Submission, CandidateInput):
    authorized: Literal[True]
    prepare_lab: bool = Field(default=False, strict=True)
    acknowledge_untrusted_build: bool = Field(default=False, strict=True)
    acknowledge_rootful: bool = Field(default=False, strict=True)

    @field_validator("authorized", mode="before")
    @classmethod
    def explicit_authorization(cls, value):
        if value is not True:
            raise ValueError("Explicit authorized-lab consent is required.")
        return value

    @model_validator(mode="after")
    def build_consent(self):
        if self.prepare_lab and not self.acknowledge_untrusted_build:
            raise ValueError("Explicit local build/run approval is required.")
        return self


class FlagSubmission(Submission):
    flag: str = Field(min_length=1, max_length=512)


class LabLaunch(Submission):
    acknowledge_local_execution: Literal[True]
    acknowledge_untrusted_build: bool = Field(default=False, strict=True)
    acknowledge_rootful: bool = Field(default=False, strict=True)

    @field_validator("acknowledge_local_execution", mode="before")
    @classmethod
    def explicit_launch(cls, value):
        if value is not True:
            raise ValueError("Explicit local execution approval is required.")
        return value


class SourceDownload(Submission):
    path: str = Field(min_length=1, max_length=350)
    acknowledge_spoilers: bool = Field(strict=True)


class DrillLaunch(Submission):
    drill_id: str = Field(pattern=r"^[a-z0-9][a-z0-9-]{1,60}$")
    authorized: Literal[True]

    @field_validator("authorized", mode="before")
    @classmethod
    def explicit_drill_authorization(cls, value):
        if value is not True:
            raise ValueError("Explicit authorized-lab consent is required.")
        return value


class LabProbeRequest(BaseModel):
    model_config = ConfigDict(extra="forbid")
    method: Literal["GET", "POST", "PUT", "PATCH", "DELETE", "OPTIONS", "HEAD"] = "GET"
    path: str = Field(default="/", min_length=1, max_length=2000)
    headers: dict[str, str] = Field(default_factory=dict)
    body: str | None = Field(default=None, max_length=65536)

    @field_validator("path")
    @classmethod
    def loopback_relative_path(cls, value: str) -> str:
        if not value.startswith("/") or value.startswith("//"):
            raise ValueError("Probe path must be relative and start with a single '/'.")
        if any(ord(ch) < 32 or ord(ch) == 127 for ch in value):
            raise ValueError("Probe path cannot contain control characters.")
        return value

    @field_validator("headers")
    @classmethod
    def safe_headers(cls, value: dict[str, str]) -> dict[str, str]:
        import re

        if len(value) > 25:
            raise ValueError("Too many headers (maximum 25).")
        cleaned: dict[str, str] = {}
        for key, val in value.items():
            if not re.fullmatch(r"[A-Za-z0-9-]{1,64}", key):
                raise ValueError(f"Invalid header name: {key!r}")
            if any(ord(ch) < 32 or ord(ch) == 127 for ch in val) or len(val) > 4096:
                raise ValueError(f"Invalid value for header {key!r}")
            if key.lower() in {"host", "content-length", "connection", "transfer-encoding"}:
                continue
            cleaned[key] = val
        return cleaned


MIGRATION_5 = """
BEGIN IMMEDIATE;
CREATE TABLE archive_candidates (
    id TEXT PRIMARY KEY, session_id TEXT NOT NULL REFERENCES sessions(id),
    task_id TEXT REFERENCES tasks(id), payload TEXT NOT NULL, created_at TEXT NOT NULL
);
CREATE TABLE live_ctfs (
    id TEXT PRIMARY KEY, session_id TEXT NOT NULL REFERENCES sessions(id),
    attempt_id TEXT NOT NULL UNIQUE REFERENCES challenge_attempts(id),
    candidate_id TEXT NOT NULL REFERENCES archive_candidates(id),
    request_id TEXT NOT NULL, input_hash TEXT NOT NULL,
    status TEXT NOT NULL CHECK(status IN ('active','solved','stopped')),
    lab_status TEXT NOT NULL CHECK(lab_status IN ('needs_setup','starting','running','stopped','failed')),
    lab_url TEXT, expires_at TEXT, launch_request_id TEXT,
    created_at TEXT NOT NULL, base_points INTEGER NOT NULL DEFAULT 100 CHECK(base_points=100),
    hint_cost INTEGER NOT NULL DEFAULT 5 CHECK(hint_cost=5), UNIQUE(session_id, request_id)
);
CREATE UNIQUE INDEX one_active_live_ctf ON live_ctfs(session_id) WHERE status='active';
CREATE TABLE live_flag_secrets (
    live_id TEXT PRIMARY KEY REFERENCES live_ctfs(id), digest TEXT NOT NULL
);
CREATE TABLE live_flag_checks (
    id TEXT PRIMARY KEY, live_id TEXT NOT NULL REFERENCES live_ctfs(id),
    request_id TEXT NOT NULL, input_hash TEXT NOT NULL, correct INTEGER NOT NULL,
    created_at TEXT NOT NULL, UNIQUE(live_id, request_id)
);
CREATE TABLE live_point_events (
    id TEXT PRIMARY KEY, live_id TEXT NOT NULL REFERENCES live_ctfs(id),
    task_id TEXT NOT NULL UNIQUE REFERENCES tasks(id),
    delta INTEGER NOT NULL CHECK(delta=-5), created_at TEXT NOT NULL
);
PRAGMA user_version=5;
COMMIT;
"""

MIGRATION_6 = """
BEGIN IMMEDIATE;
ALTER TABLE live_ctfs ADD COLUMN auto_prepare INTEGER NOT NULL DEFAULT 0;
ALTER TABLE live_ctfs ADD COLUMN completed_at TEXT;
ALTER TABLE archive_candidates ADD COLUMN batch_id TEXT;
CREATE TABLE live_ctf_builds (
    live_id TEXT PRIMARY KEY REFERENCES live_ctfs(id),
    stage TEXT NOT NULL, message TEXT NOT NULL, error TEXT,
    profile TEXT, started_at TEXT NOT NULL, updated_at TEXT NOT NULL,
    finished_at TEXT
);
PRAGMA user_version=6;
COMMIT;
"""
