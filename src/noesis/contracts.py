"""Evidence proposals are judgments to review, never authoritative skill state."""

from typing import Annotated, Literal
from contextvars import ContextVar
from dataclasses import dataclass

from pydantic import BaseModel, ConfigDict, Field


@dataclass(frozen=True)
class ExecutionIdentity:
    """Installed only by the runtime; never deserialized from model arguments."""

    role: str
    tool: str
    learner_id: str
    session_id: str
    task_id: str


execution_identity: ContextVar[ExecutionIdentity | None] = ContextVar(
    "noesis_execution_identity", default=None,
)


class EvaluationSubmission(BaseModel):
    model_config = ConfigDict(extra="forbid", str_strip_whitespace=True)

    skill: str = Field(min_length=1, max_length=120)
    judgment: Literal["demonstrated", "partial", "not_demonstrated", "insufficient_evidence"]
    rationale: str = Field(min_length=1, max_length=2000)
    evidence_refs: list[Annotated[str, Field(min_length=1, max_length=128)]] = Field(
        min_length=1, max_length=10,
    )
