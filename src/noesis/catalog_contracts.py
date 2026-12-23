"""Catalog selection is learner-authorized metadata binding, not lab execution."""

from typing import Literal

from pydantic import Field, field_validator

from .evidence_contracts import Submission


class CatalogSelection(Submission):
    entry_id: str = Field(pattern=r"^[a-z0-9][a-z0-9.-]{0,99}$")
    revision_hash: str = Field(pattern=r"^[a-f0-9]{64}$")
    prior_exposure: Literal["unknown", "no_known_exposure", "known_exposure"] = "unknown"
    authorized: Literal[True]
    linked_only_acknowledged: Literal[True]

    @field_validator("authorized", "linked_only_acknowledged", mode="before")
    @classmethod
    def explicit_acknowledgment(cls, value):
        if value is not True:
            raise ValueError("Explicit learner acknowledgment is required.")
        return value


class CatalogInspection(Submission):
    entry_id: str = Field(pattern=r"^[a-z0-9][a-z0-9.-]{0,99}$")
    revision_hash: str = Field(pattern=r"^[a-f0-9]{64}$")
    action: Literal["view_description", "open_source"]
    acknowledge_spoilers: bool = Field(default=False, strict=True)


MIGRATION_3 = """
BEGIN IMMEDIATE;
CREATE TABLE challenge_snapshots (
    revision_hash TEXT PRIMARY KEY, entry_id TEXT NOT NULL, entry_version TEXT NOT NULL,
    payload TEXT NOT NULL, UNIQUE(entry_id, entry_version)
);
CREATE TABLE catalog_attempt_links (
    attempt_id TEXT PRIMARY KEY REFERENCES challenge_attempts(id),
    revision_hash TEXT NOT NULL REFERENCES challenge_snapshots(revision_hash),
    request_hash TEXT NOT NULL
);
CREATE TABLE catalog_views (
    id TEXT PRIMARY KEY, session_id TEXT NOT NULL REFERENCES sessions(id),
    revision_hash TEXT NOT NULL REFERENCES challenge_snapshots(revision_hash),
    challenge_key TEXT NOT NULL, family_key TEXT NOT NULL,
    request_id TEXT NOT NULL, input_hash TEXT NOT NULL,
    kind TEXT NOT NULL CHECK(kind IN ('description_view', 'potential_solution_exposure')),
    provenance TEXT NOT NULL CHECK(provenance='platform_made_available'),
    created_at TEXT NOT NULL, UNIQUE(session_id, request_id)
);
CREATE INDEX catalog_views_identity ON catalog_views(challenge_key, family_key);
PRAGMA user_version=3;
COMMIT;
"""
