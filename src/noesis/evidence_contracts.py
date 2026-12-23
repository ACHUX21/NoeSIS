"""Learner submissions and facts, separate from judgments and skill calculations."""

from typing import Annotated, Literal

from pydantic import BaseModel, ConfigDict, Field, StringConstraints, field_validator

Ref = Annotated[str, Field(min_length=1, max_length=160)]


class Submission(BaseModel):
    model_config = ConfigDict(extra="forbid", str_strip_whitespace=True)
    request_id: str = Field(min_length=1, max_length=128)


class AttemptStart(Submission):
    title: str = Field(min_length=1, max_length=200)
    challenge_key: str = Field(pattern=r"^[a-zA-Z0-9][a-zA-Z0-9._:/-]{0,159}$")
    challenge_version: str | None = Field(default=None, min_length=1, max_length=128)
    family_key: str | None = Field(default=None, pattern=r"^[a-zA-Z0-9][a-zA-Z0-9._:/-]{0,159}$")
    objective: str = Field(min_length=1, max_length=2000)
    skill_ids: list[Ref] = Field(min_length=1, max_length=5)
    prior_exposure: Literal["unknown", "no_known_exposure", "known_exposure"] = "unknown"
    authorized: Literal[True]

    @field_validator("authorized", mode="before")
    @classmethod
    def explicit_consent(cls, value):
        if value is not True:
            raise ValueError("Explicit authorization confirmation is required.")
        return value


class AttemptClose(Submission):
    outcome: Literal["self_reported_complete", "stopped", "infrastructure_failure", "invalid_lab"]
    reflection: str = Field(default="", max_length=2000)


class ArtifactSubmission(Submission):
    title: str = Field(min_length=1, max_length=200)
    kind: Literal["note", "observation", "command_output", "http_exchange", "reflection"]
    content: Annotated[str, StringConstraints(strip_whitespace=False, min_length=1, max_length=65536)]
    reviewed_for_secrets: Literal[True]
    share_with_agents: bool = Field(default=False, strict=True)

    @field_validator("reviewed_for_secrets", mode="before")
    @classmethod
    def explicit_review(cls, value):
        if value is not True:
            raise ValueError("Explicit content review confirmation is required.")
        return value


class ExposureSubmission(Submission):
    kind: Literal["prior_attempt", "read_writeup", "viewed_solution", "external_assistance", "seen_description"]
    notes: str = Field(default="", max_length=1000)


MIGRATION_2 = """
BEGIN IMMEDIATE;
CREATE TABLE ontology_snapshots (
    version TEXT PRIMARY KEY, content_hash TEXT NOT NULL, payload TEXT NOT NULL
);
CREATE TABLE context_archives (
    id TEXT PRIMARY KEY, session_id TEXT NOT NULL REFERENCES sessions(id),
    before_attempt_id TEXT NOT NULL, payload TEXT NOT NULL, created_at TEXT NOT NULL
);
CREATE TABLE challenge_attempts (
    id TEXT PRIMARY KEY, session_id TEXT NOT NULL REFERENCES sessions(id),
    request_id TEXT NOT NULL, input_hash TEXT NOT NULL,
    title TEXT NOT NULL, challenge_key TEXT NOT NULL, challenge_version TEXT, family_key TEXT,
    objective TEXT NOT NULL, skill_ids TEXT NOT NULL, ontology_version TEXT NOT NULL
        REFERENCES ontology_snapshots(version),
    status TEXT NOT NULL CHECK(status IN ('active', 'closed')), mode TEXT NOT NULL CHECK(mode='guided'),
    prior_exposure TEXT NOT NULL, prior_exposure_snapshot TEXT NOT NULL,
    outcome TEXT, reflection TEXT, close_request_id TEXT, close_input_hash TEXT,
    created_at TEXT NOT NULL, closed_at TEXT, UNIQUE(session_id, request_id)
);
CREATE UNIQUE INDEX one_active_attempt ON challenge_attempts(session_id) WHERE status='active';
ALTER TABLE tasks ADD COLUMN attempt_id TEXT REFERENCES challenge_attempts(id);
CREATE TABLE artifacts (
    id TEXT PRIMARY KEY, session_id TEXT NOT NULL REFERENCES sessions(id),
    attempt_id TEXT NOT NULL REFERENCES challenge_attempts(id),
    request_id TEXT NOT NULL, input_hash TEXT NOT NULL, title TEXT NOT NULL, kind TEXT NOT NULL,
    digest TEXT NOT NULL, size INTEGER NOT NULL, share_with_agents INTEGER NOT NULL,
    provenance TEXT NOT NULL CHECK(provenance='learner_submitted'),
    created_at TEXT NOT NULL, UNIQUE(attempt_id, request_id)
);
CREATE TABLE challenge_exposure (
    id TEXT PRIMARY KEY, session_id TEXT NOT NULL REFERENCES sessions(id),
    attempt_id TEXT NOT NULL REFERENCES challenge_attempts(id),
    challenge_key TEXT NOT NULL, challenge_version TEXT, family_key TEXT,
    request_id TEXT NOT NULL, input_hash TEXT NOT NULL, kind TEXT NOT NULL,
    provenance TEXT NOT NULL, notes TEXT NOT NULL, created_at TEXT NOT NULL,
    UNIQUE(attempt_id, request_id)
);
CREATE INDEX exposure_identity ON challenge_exposure(challenge_key, family_key);
CREATE TABLE hint_events (
    id TEXT PRIMARY KEY, session_id TEXT NOT NULL REFERENCES sessions(id),
    task_id TEXT NOT NULL REFERENCES tasks(id), attempt_id TEXT NOT NULL REFERENCES challenge_attempts(id),
    delivery_key TEXT NOT NULL, channel TEXT NOT NULL, initial_excerpt TEXT NOT NULL,
    content TEXT, content_hash TEXT, content_status TEXT NOT NULL,
    assistance_level INTEGER CHECK(assistance_level IS NULL),
    created_at TEXT NOT NULL, UNIQUE(task_id, delivery_key)
);
PRAGMA user_version=2;
COMMIT;
"""
