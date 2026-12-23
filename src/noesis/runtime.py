"""Common tool contracts and execution policy, independent of agent prompts."""

import asyncio
import inspect
import json
from dataclasses import dataclass, field
from functools import wraps
from typing import Literal

from pydantic import BaseModel, ConfigDict, Field, JsonValue, ValidationError
from pydantic_ai.usage import UsageLimits
from pydantic_ai.exceptions import RunCancelled, UsageLimitExceeded

from .memory import MemoryConflict, MemoryGateway
from .contracts import EvaluationSubmission as EvaluationInput, ExecutionIdentity, execution_identity
from .formative_contracts import RubricEvaluation
from .live_contracts import ArchiveSearch, CandidateInput

Role = Literal["main", "mentor", "examiner", "archivist"]
Mode = Literal["guided", "independent"]


class ToolInput(BaseModel):
    model_config = ConfigDict(extra="forbid", str_strip_whitespace=True)


class DelegateInput(ToolInput):
    request: str = Field(min_length=1, max_length=12000)
    session_id: str | None = Field(default=None, max_length=128)


class QueryInput(ToolInput):
    query: str = Field(min_length=1, max_length=500)


class WebSearchInput(QueryInput):
    limit: int = Field(default=5, ge=1, le=10)


class WebFetchInput(ToolInput):
    url: str = Field(min_length=1, max_length=2048)
    max_chars: int = Field(default=20000, ge=1000, le=50000)


class PaperInput(WebSearchInput):
    year_from: int | None = Field(default=None, ge=1900, le=2100)


class SkillInput(ToolInput):
    skill_id: str = Field(min_length=1, max_length=120)


class ToolResult(BaseModel):
    status: Literal["ok", "denied", "invalid", "failed"]
    data: JsonValue = None
    error_code: str | None = None


class SpecialistResult(BaseModel):
    agent: Role
    status: Literal["completed"] = "completed"
    reply: str = Field(max_length=50000)
    thread_ref: str
    # No restricted solutions, hidden reasoning, or raw model history.


@dataclass(frozen=True)
class ToolDefinition:
    name: str
    input_type: type[BaseModel]
    roles: frozenset[str]
    modes: frozenset[str] = frozenset({"guided"})
    side_effect: Literal["read", "research", "proposal", "delegation"] = "read"
    timeout: float = 120
    max_output_bytes: int = 250000
    audit: bool = True
    learner_visible: bool = False


REGISTRY: dict[str, ToolDefinition] = {
    name: ToolDefinition(name, DelegateInput, frozenset({"main"}), side_effect="delegation",
                         timeout=180, learner_visible=True)
    for name in ("mentor", "examiner", "archivist")
}
REGISTRY.update({
    "get_assessment_rubric": ToolDefinition(
        "get_assessment_rubric", ToolInput, frozenset({"main", "mentor", "examiner"}),
    ),
    "submit_rubric_evaluation": ToolDefinition(
        "submit_rubric_evaluation", RubricEvaluation, frozenset({"examiner"}), side_effect="proposal",
    ),
    "ctf_archive_search": ToolDefinition(
        "ctf_archive_search", ArchiveSearch, frozenset({"main", "archivist"}), side_effect="research",
        timeout=180, max_output_bytes=400000,
    ),
    "ctf_archive_inspect": ToolDefinition(
        "ctf_archive_inspect", CandidateInput, frozenset({"main", "archivist"}),
    ),
    "get_skill_definition": ToolDefinition(
        "get_skill_definition", SkillInput, frozenset({"main", "mentor", "examiner", "archivist"}),
    ),
    "get_skill_profile": ToolDefinition("get_skill_profile", ToolInput, frozenset({"main"})),
    "get_attempt_context": ToolDefinition(
        "get_attempt_context", ToolInput, frozenset({"main", "mentor", "examiner"}),
    ),
    "fetch_user_information": ToolDefinition("fetch_user_information", ToolInput, frozenset({"main"})),
    "learner_profile": ToolDefinition("learner_profile", ToolInput, frozenset({"examiner"})),
    "submit_answer_evaluation": ToolDefinition(
        "submit_answer_evaluation", EvaluationInput, frozenset({"examiner"}), side_effect="proposal",
    ),
    "search_resources": ToolDefinition("search_resources", QueryInput, frozenset({"archivist"})),
    "web_search": ToolDefinition(
        "web_search", WebSearchInput, frozenset({"archivist"}), side_effect="research",
    ),
    "web_fetch": ToolDefinition(
        "web_fetch", WebFetchInput, frozenset({"archivist"}), side_effect="research",
    ),
    "search_papers": ToolDefinition(
        "search_papers", PaperInput, frozenset({"archivist"}), side_effect="research",
    ),
})


@dataclass(frozen=True)
class Scope:
    session_id: str
    task_id: str
    learner_id: str = "learner_001"


@dataclass
class ToolExecutor:
    memory: MemoryGateway | None = None
    scope: Scope | None = None
    mode: Mode = "guided"
    max_calls: int = 16
    model_id: str | None = None
    calls: int = 0
    audit: list[dict] = field(default_factory=list)
    usage_limits: UsageLimits = field(default_factory=lambda: UsageLimits(
        request_limit=12, tool_calls_limit=16, input_tokens_limit=100000, output_tokens_limit=16000,
    ))

    def _audit(self, name: str, role: str, status: str):
        self.audit.append({"tool": name, "role": role, "status": status})
        if self.memory and self.scope:
            self.memory.audit_tool(self.scope.session_id, self.scope.task_id, name, role, status)

    async def execute(self, name: str, role: str, arguments: dict, operation) -> ToolResult:
        """Identity is bound by application code, never supplied by tool arguments."""
        definition = REGISTRY.get(name)
        mode = self.mode
        try:
            if self.memory:
                if not self.scope or self.scope.learner_id != self.memory.learner_id:
                    raise MemoryConflict("Invalid runtime scope.")
                mode = self.memory.require_active(
                    self.scope.session_id, self.scope.task_id,
                )["mode"]
            if not definition or role not in definition.roles or mode not in definition.modes:
                raise MemoryConflict("Tool is not permitted.")
        except (MemoryConflict, KeyError):
            self._audit(name, role, "denied")
            return ToolResult(status="denied", error_code="policy_denied")
        try:
            if len(json.dumps(arguments)) > 60000:
                raise ValueError("Input too large.")
            definition.input_type.model_validate(arguments)
        except (ValidationError, ValueError, TypeError):
            self._audit(name, role, "invalid")
            return ToolResult(status="invalid", error_code="invalid_tool_input")
        if self.calls >= self.max_calls:
            self._audit(name, role, "denied")
            return ToolResult(status="denied", error_code="tool_budget_exhausted")
        self.calls += 1
        self._audit(name, role, "started")
        identity_token = execution_identity.set(ExecutionIdentity(
            role=role, tool=name,
            learner_id=self.scope.learner_id if self.scope else "",
            session_id=self.scope.session_id if self.scope else "",
            task_id=self.scope.task_id if self.scope else "",
        ))
        try:
            async with asyncio.timeout(definition.timeout):
                value = operation()
                if inspect.isawaitable(value):
                    value = await value
                if isinstance(value, BaseModel):
                    value = value.model_dump(mode="json")
                result = ToolResult(status="ok", data=value)
                if len(result.model_dump_json().encode()) > definition.max_output_bytes:
                    raise ValueError("Output too large.")
            self._audit(name, role, "completed")
            return result
        except asyncio.CancelledError:
            self._audit(name, role, "cancelled")
            raise
        except (RunCancelled, UsageLimitExceeded):
            self._audit(name, role, "stopped")
            raise
        except MemoryConflict:
            self._audit(name, role, "denied")
            return ToolResult(status="denied", error_code="policy_denied")
        except Exception:
            # Raw provider errors, paths, and credentials never enter tool output.
            self._audit(name, role, "failed")
            return ToolResult(status="failed", error_code="tool_execution_failed")
        finally:
            execution_identity.reset(identity_token)


def runtime_tool(agent, *, role: Role):
    """Bind the registered function to an application-owned role and executor."""
    def register(function):
        if function.__name__ not in REGISTRY:
            raise ValueError("Tool has no canonical registry definition.")
        signature = inspect.signature(function)

        @wraps(function)
        async def guarded(*args, **kwargs):
            bound = signature.bind(*args, **kwargs)
            bound.apply_defaults()
            ctx = bound.arguments["ctx"]
            arguments = {key: value for key, value in bound.arguments.items() if key != "ctx"}
            # PydanticAI supplies typed nested criterion ratings. Serialize them
            # before the executor's common JSON size/contract checks.
            arguments = json.loads(json.dumps(arguments, default=lambda value: value.model_dump(mode="json")))
            result = await ctx.deps.executor.execute(
                function.__name__, role, arguments, lambda: function(*args, **kwargs),
            )
            return result.model_dump_json()

        # The original signature supplies PydanticAI's typed tool schema.
        agent.tool(guarded)
        return guarded
    return register
