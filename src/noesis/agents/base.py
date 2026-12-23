"""Shared types and state for the NoeSIS agent team."""

from dataclasses import dataclass, field
from typing import TYPE_CHECKING, Literal

from pydantic_ai import Agent, CustomEvent
from pydantic_ai.messages import ModelMessage
from pydantic_ai.usage import RunUsage

from ..progress import LearnerStore
from ..profile import UserProfile
from ..runtime import ToolExecutor

if TYPE_CHECKING:
    from ..research.service import ResearchService
    from ..evidence import LearningEvidence

AgentName = Literal["mentor", "examiner", "archivist"]
"""The specialists the Main agent can delegate to."""


@dataclass(kw_only=True)
class DelegationStartedEvent(CustomEvent):
    """Emitted inside Main's delegation tools with the exact request text.

    The model streams tool arguments asynchronously, so the generic tool-call
    event can arrive before the arguments are assembled. This carries the
    request and session identity reliably for the UI.
    """

    agent: AgentName
    request: str
    session_id: str
    session_title: str
    new_session: bool


@dataclass
class DelegationSession:
    """One Main ↔ specialist conversation inside a learner task."""

    id: str
    agent: AgentName
    title: str = ""
    history: list[ModelMessage] = field(default_factory=list)

Skill = Literal["web", "crypto", "forensics", "pwn", "rev", "osint", "misc"]
"""Skill areas the Examiner tracks."""

DELEGATION_TOOLS: tuple[AgentName, ...] = ("mentor", "examiner", "archivist")


@dataclass
class NoesisDeps:
    """Shared state available to tools across the team."""

    learner: LearnerStore
    profile: UserProfile = field(default_factory=UserProfile)
    task_message: str = ""
    research: "ResearchService | None" = None
    executor: ToolExecutor = field(default_factory=ToolExecutor)
    evidence_message_ref: str = ""
    learning: "LearningEvidence | None" = None


@dataclass
class NoesisTeam:
    """The four built agents plus delegated usage and specialist sessions."""

    main: Agent[NoesisDeps, str]
    mentor: Agent[NoesisDeps, str]
    examiner: Agent[NoesisDeps, str]
    archivist: Agent[NoesisDeps, str]
    sub_usage: RunUsage = field(default_factory=RunUsage)
    sub_sessions: dict[str, DelegationSession] = field(default_factory=dict)
    """Specialist sessions in this task, keyed by session id."""

    def agents_used(self, messages: list[ModelMessage]) -> list[str]:
        """Specialist agents involved in this run, in routing order."""
        found: list[str] = []
        for message in messages:
            for part in getattr(message, "parts", ()):
                name = getattr(part, "tool_name", None)
                if name in DELEGATION_TOOLS and name not in found:
                    found.append(name)
        return found

    def total_usage(self, main_usage: RunUsage) -> RunUsage:
        """Specialists share Main's run usage and budget; never count it twice."""
        return main_usage
