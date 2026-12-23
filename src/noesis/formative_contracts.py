"""Formative judgments are not verified performance or proficiency writes."""

from typing import Annotated, Literal

from pydantic import BaseModel, ConfigDict, Field, field_validator, model_validator

from .evidence_contracts import Submission

Judgment = Literal["demonstrated", "partial", "not_demonstrated", "insufficient_evidence"]
Reference = Annotated[str, Field(min_length=1, max_length=128)]


class CriterionRating(BaseModel):
    model_config = ConfigDict(extra="forbid", str_strip_whitespace=True)
    criterion_id: str = Field(min_length=1, max_length=80)
    judgment: Judgment
    rationale: str = Field(min_length=1, max_length=2000)
    evidence_refs: list[Reference] = Field(min_length=1, max_length=10)
    uncertainty: Literal["low", "medium", "high"]

    @field_validator("evidence_refs")
    @classmethod
    def distinct_refs(cls, values):
        if len(set(values)) != len(values):
            raise ValueError("Evidence references must be distinct.")
        return values


class RubricEvaluation(BaseModel):
    model_config = ConfigDict(extra="forbid", str_strip_whitespace=True)
    rubric_hash: str = Field(pattern=r"^[a-f0-9]{64}$")
    skill_id: str = Field(min_length=1, max_length=120)
    ratings: list[CriterionRating] = Field(min_length=1, max_length=3)

    @model_validator(mode="after")
    def distinct_criteria(self):
        if len({r.criterion_id for r in self.ratings}) != len(self.ratings):
            raise ValueError("A criterion can be rated only once per proposal.")
        return self


class RubricBinding(Submission):
    rubric_hash: str = Field(pattern=r"^[a-f0-9]{64}$")


class FormativeReview(Submission):
    proposal_id: Reference
    decision: Literal["accept_guided_feedback", "reject"]
    rationale: str = Field(min_length=1, max_length=2000)
    supersedes: Reference | None = None
    acknowledge_self_review: Literal[True]

    @field_validator("acknowledge_self_review", mode="before")
    @classmethod
    def explicit_ack(cls, value):
        if value is not True:
            raise ValueError("Explicit acknowledgment of self-review limitations is required.")
        return value


MIGRATION_4 = """
BEGIN IMMEDIATE;
CREATE TABLE rubric_snapshots (
    revision_hash TEXT PRIMARY KEY, version TEXT NOT NULL UNIQUE, payload TEXT NOT NULL
);
CREATE TABLE attempt_rubrics (
    attempt_id TEXT PRIMARY KEY REFERENCES challenge_attempts(id),
    revision_hash TEXT NOT NULL REFERENCES rubric_snapshots(revision_hash),
    request_id TEXT NOT NULL, input_hash TEXT NOT NULL, created_at TEXT NOT NULL
);
CREATE TABLE rubric_proposals (
    id TEXT PRIMARY KEY, session_id TEXT NOT NULL REFERENCES sessions(id),
    attempt_id TEXT NOT NULL REFERENCES challenge_attempts(id),
    task_id TEXT NOT NULL REFERENCES tasks(id), input_hash TEXT NOT NULL,
    payload TEXT NOT NULL, created_at TEXT NOT NULL, UNIQUE(task_id, input_hash)
);
CREATE TABLE formative_reviews (
    id TEXT PRIMARY KEY, session_id TEXT NOT NULL REFERENCES sessions(id),
    attempt_id TEXT NOT NULL REFERENCES challenge_attempts(id),
    proposal_id TEXT NOT NULL REFERENCES rubric_proposals(id),
    request_id TEXT NOT NULL, input_hash TEXT NOT NULL, payload TEXT NOT NULL,
    created_at TEXT NOT NULL, UNIQUE(session_id, request_id)
);
CREATE INDEX formative_reviews_attempt ON formative_reviews(attempt_id);
PRAGMA user_version=4;
COMMIT;
"""
