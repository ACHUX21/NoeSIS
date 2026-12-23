"""Composition root: assemble the four agents into a team."""

from pydantic_ai.models import Model
from pydantic_ai.settings import ModelSettings
from pydantic_ai.usage import RunUsage

from . import archivist, examiner, main, mentor
from .base import DELEGATION_TOOLS, DelegationSession, NoesisTeam
from .specs import TOOL_NAMES, delegation_names


def build_team(
    model: Model,
    model_settings: ModelSettings | None = None,
    *,
    enabled_tools: set[str] | None = None,
    agent_sessions: list[DelegationSession] | None = None,
    agent_models: dict[str, tuple[Model, ModelSettings | None]] | None = None,
) -> NoesisTeam:
    """Build Main, Mentor, Examiner, and Archivist on a shared or per-agent model.

    Only tools in `enabled_tools` are registered; prompts adapt to the subset.
    `agent_sessions` continues specialist conversations from earlier turns in
    the same task. Each session is an independent Main ↔ specialist thread.
    `agent_models` optionally overrides `(model, model_settings)` per agent id
    (`main`, `mentor`, `examiner`, `archivist`).
    """
    enabled = set(TOOL_NAMES) if enabled_tools is None else set(enabled_tools)
    if not delegation_names(enabled):
        raise ValueError("At least one specialist delegation tool must be enabled.")

    overrides = agent_models or {}

    def resolved(name: str) -> tuple[Model, ModelSettings | None]:
        return overrides.get(name, (model, model_settings))

    sub_usage = RunUsage()
    sub_sessions: dict[str, DelegationSession] = {
        session.id: DelegationSession(
            id=session.id,
            agent=session.agent,
            title=session.title,
            history=list(session.history),
        )
        for session in (agent_sessions or [])
        if session.id
        and session.agent in DELEGATION_TOOLS
        and session.history
    }

    mentor_model, mentor_settings = resolved("mentor")
    examiner_model, examiner_settings = resolved("examiner")
    archivist_model, archivist_settings = resolved("archivist")
    main_model, main_settings = resolved("main")

    mentor_agent = mentor.build(mentor_model, mentor_settings, enabled=enabled)
    examiner_agent = examiner.build(examiner_model, examiner_settings, enabled=enabled)
    archivist_agent = archivist.build(archivist_model, archivist_settings, enabled=enabled)
    main_agent = main.build(
        main_model,
        main_settings,
        enabled=enabled,
        mentor_agent=mentor_agent,
        examiner_agent=examiner_agent,
        archivist_agent=archivist_agent,
        sub_usage=sub_usage,
        sub_sessions=sub_sessions,
    )

    return NoesisTeam(
        main=main_agent,
        mentor=mentor_agent,
        examiner=examiner_agent,
        archivist=archivist_agent,
        sub_usage=sub_usage,
        sub_sessions=sub_sessions,
    )
