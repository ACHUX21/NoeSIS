"""NoeSIS agent team.

    agents/
    ├── base.py       # deps, team container, shared types
    ├── specs.py      # agent/tool metadata + enablement helpers
    ├── main.py       # router (decides what happens next)
    ├── mentor.py     # teaches
    ├── examiner.py   # evaluates + tracks progress
    ├── archivist.py  # finds curated resources
    ├── resources.py  # the resource catalog
    └── team.py       # composition root
"""

from .archivist import build as build_archivist
from .base import (
    DELEGATION_TOOLS,
    AgentName,
    DelegationSession,
    DelegationStartedEvent,
    NoesisDeps,
    NoesisTeam,
    Skill,
)
from .examiner import build as build_examiner
from .main import build as build_main
from .mentor import build as build_mentor
from .specs import (
    AGENTS,
    TOOL_NAMES,
    AgentSpec,
    ToolSpec,
    default_tools,
    delegation_names,
    resolve_enabled_tools,
)
from .team import build_team

__all__ = [
    "AGENTS",
    "DELEGATION_TOOLS",
    "TOOL_NAMES",
    "AgentName",
    "AgentSpec",
    "DelegationSession",
    "DelegationStartedEvent",
    "NoesisDeps",
    "NoesisTeam",
    "Skill",
    "ToolSpec",
    "build_archivist",
    "build_examiner",
    "build_main",
    "build_mentor",
    "build_team",
    "default_tools",
    "delegation_names",
    "resolve_enabled_tools",
]
