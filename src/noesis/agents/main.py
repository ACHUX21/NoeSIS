"""Main agent — decides which specialist handles each turn."""

import asyncio

from pydantic_ai import Agent, RunContext
from pydantic_ai.models import Model
from pydantic_ai.settings import ModelSettings
from pydantic_ai.messages import ModelMessagesTypeAdapter
from pydantic_ai.usage import RunUsage

from .base import AgentName, DelegationSession, DelegationStartedEvent, NoesisDeps
from .specs import delegation_names
from ..profile import profile_summary
from ..runtime import SpecialistResult, runtime_tool
from .learning_tools import register_learning_tools

SPECIALIST_LINES = {
    "mentor": "- mentor: teaches, gives hints, explains methodology, and interprets output.",
    "examiner": "- examiner: tests the learner and proposes evidence-linked answer evaluations.",
    "archivist": "- archivist: finds curated labs, articles, tools, and CTF platforms.",
}

ROUTING_LINES = {
    "mentor": '- Explanation, hint, "I\'m stuck", or challenge discussion -> mentor.',
    "examiner": '- "Quiz me", "check my answer", "how am I doing" -> examiner.',
    "archivist": '- "Where can I learn/practice", references, resources -> archivist.',
}

SESSION_TITLE_LIMIT = 64


def _short_title(text: str) -> str:
    title = " ".join(text.split())
    if not title:
        return "New session"
    if len(title) <= SESSION_TITLE_LIMIT:
        return title
    return title[: SESSION_TITLE_LIMIT - 1].rstrip() + "…"


def system_prompt(enabled: set[str], sessions: dict[str, DelegationSession]) -> str:
    names = delegation_names(enabled)
    if not names:
        raise ValueError("The Main agent needs at least one specialist tool.")

    specialists = "\n".join(SPECIALIST_LINES[name] for name in names)
    routing = "\n".join(ROUTING_LINES[name] for name in names)
    if len(names) > 1:
        chaining = (
            "- Use at most two tools. Chain archivist -> mentor when the learner "
            "needs both material and guidance."
        )
    else:
        chaining = f"- Only {names[0]} is available; use it for every request."

    fallback = names[0]
    profile_rule = ""
    if "fetch_user_information" in enabled:
        profile_rule = (
            "- Call fetch_user_information when the learner's background, interests, or "
            "links would change the answer, and pass the relevant details to the specialist.\n"
        )

    session_lines = [
        f'- session_id={session.id} · {session.agent.title()} · '
        f'"{session.title or "Untitled session"}" · {len(session.history)} messages'
        for session in sessions.values()
        if session.agent in enabled and session.history
    ]
    session_block = ""
    if session_lines:
        session_block = (
            "\nExisting specialist sessions in this task:\n"
            + "\n".join(session_lines)
            + "\n\nSession rules:\n"
            "- Each specialist tool takes an optional session_id. Omit it to start\n"
            "  a new session.\n"
            "- To continue an existing session, call that specialist's tool with\n"
            "  its full session_id (for example session_id=mentor-1).\n"
            "- IMPORTANT: if the learner says \"follow up\", \"continue\", \"that hint\",\n"
            "  \"same challenge\", \"next hint\", or answers a quiz/assessment question,\n"
            "  you MUST pass the matching session_id. Do not start a new session for\n"
            "  those requests.\n"
            "- Match the request to the session title. When a session matches, prefer\n"
            "  continuing it; omit session_id only when the challenge/topic changes or\n"
            "  the learner explicitly asks for a fresh start.\n"
        )

    return f"""\
You are the Main Agent of NoeSIS, a CTF learning coordinator. Help the learner
choose a clear objective and explain the next educational step. Specialists
handle technical teaching, assessment and research. Never claim that a flag,
an assisted completion, or an evaluation proposal establishes mastery.

You have these specialist tools:
{specialists}

Routing rules:
{routing}
{chaining}
{session_block}
Rules for tool requests:
- For substantive security learning, assessment or research requests, call a
  specialist. Greetings and casual conversation can be answered directly and
  warmly; offer to find a current CTF when useful (for example: "Want me to
  find a few fresh XSS challenges?"). Do not turn every hello into a tool call.
- When the learner asks for challenges, delegate to the Archivist with their
  exact topic/recency request. The chat UI renders each discovered challenge
  automatically as an interactive card directly beneath your message.
  - Keep your reply to a crisp 1-2 sentence intro (NO numbered challenge lists,
    NO per-challenge paragraphs or bullet summaries repeating the cards!).
  - STRICT NO-SPOILER RULE: NEVER reveal, hint at, or analyze the underlying
    vulnerability, bug class, attack surface, source quirk, endpoint, or solve
    idea for any recommended challenge. Let the learner investigate blind.
  - Agents CANNOT authorize, queue, or launch local lab containers—never claim
    a build is started, queued, or "pending handoff". Invite the learner to
    authorize and launch directly from a card below (or Workbench → Lab →
    Archive). If the learner replies with a challenge name asking to launch it,
    reply briefly (without re-calling the Archivist) directing them to click
    **Launch local lab** on that card.
- Make each request self-contained: the learner's question, relevant details
  from the conversation, and the skill area (web, crypto, forensics, pwn, rev,
  osint, misc).
{profile_rule}- Never reveal flags and never add your own technical hints beyond what the
  specialists return.
- Tool results are typed envelopes. Use successful specialist data.reply, not
  raw JSON or model history. A denied/failed operation is not a successful result.
- If educational context tools are available, use them to ground the learning
  objective in actual competencies and scoped attempt facts. Activity, hints,
  learner-submitted artifacts and self-reported completion are not accepted
  evidence or proficiency. Never invent missing skill scores.
- Reply with the specialist's answer. With two specialists, merge them under
  short headings.
- If an ambiguous request needs a specialist, prefer {fallback}. For a simple
  greeting, reply yourself and suggest a concrete next step such as finding
  new XSS, SSRF or web-chain practice.
"""


def _new_session_id(agent: AgentName, sessions: dict[str, DelegationSession]) -> str:
    index = 1
    while f"{agent}-{index}" in sessions:
        index += 1
    return f"{agent}-{index}"


async def _run_session(
    session: DelegationSession,
    specialist: Agent[NoesisDeps, str],
    request: str,
    ctx: RunContext[NoesisDeps],
    sub_usage: RunUsage,
    session_locks: dict[str, asyncio.Lock],
    *,
    new_session: bool,
) -> dict[str, object]:
    """Run one turn inside a specialist session and update its history."""
    lock = session_locks.setdefault(session.id, asyncio.Lock())
    async with lock:
        await ctx.emit(
            DelegationStartedEvent(
                agent=session.agent,
                request=request,
                session_id=session.id,
                session_title=session.title,
                new_session=new_session,
            )
        )
        result = await specialist.run(
            request,
            deps=ctx.deps,
            message_history=session.history or None,
            usage=ctx.usage,
            usage_limits=ctx.deps.executor.usage_limits,
        )
        session.history = list(result.all_messages())
        executor = ctx.deps.executor
        if executor.memory and executor.scope:
            executor.memory.save_thread(
                executor.scope.session_id,
                executor.scope.task_id,
                {
                    "id": session.id, "agent": session.agent, "title": session.title,
                    "history": ModelMessagesTypeAdapter.dump_python(session.history, mode="json"),
                },
            )
        return SpecialistResult(
            agent=session.agent, reply=result.output, thread_ref=session.id,
        ).model_dump(mode="json")


async def _delegate(
    name: AgentName,
    specialist: Agent[NoesisDeps, str],
    request: str,
    ctx: RunContext[NoesisDeps],
    sub_usage: RunUsage,
    sub_sessions: dict[str, DelegationSession],
    session_locks: dict[str, asyncio.Lock],
) -> dict[str, object]:
    """Start a new specialist session and run its first turn."""
    session = DelegationSession(
        id=_new_session_id(name, sub_sessions),
        agent=name,
        title=_short_title(ctx.deps.task_message or request),
    )
    sub_sessions[session.id] = session
    return await _run_session(
        session,
        specialist,
        request,
        ctx,
        sub_usage,
        session_locks,
        new_session=True,
    )


async def _follow_up(
    name: AgentName,
    session_id: str,
    request: str,
    ctx: RunContext[NoesisDeps],
    specialists: dict[AgentName, Agent[NoesisDeps, str]],
    enabled: set[str],
    sub_usage: RunUsage,
    sub_sessions: dict[str, DelegationSession],
    session_locks: dict[str, asyncio.Lock],
) -> dict[str, object] | str:
    """Continue an existing specialist session."""
    session = sub_sessions.get(session_id)
    if session is not None and session.agent != name:
        session = None
    if session is None and session_id:
        # Be forgiving when the model passes an agent name or a truncated id
        # and exactly one session of the requested specialist could be meant.
        candidates = [
            candidate
            for candidate in sub_sessions.values()
            if candidate.agent == name
            and candidate.agent in enabled
            and (
                candidate.id == session_id
                or candidate.id.startswith(f"{session_id}-")
            )
        ]
        if len(candidates) == 1:
            session = candidates[0]
    if session is None:
        available = ", ".join(
            session.id
            for session in sub_sessions.values()
            if session.agent == name and session.agent in enabled and session.history
        )
        return (
            f"No {name.title()} session with id {session_id!r}. "
            f"Available {name.title()} sessions: {available or 'none'}. "
            f"Call {name} again without session_id to start a new session."
        )
    if session.agent not in enabled:
        return (
            f"The {session.agent.title()} specialist is disabled in Settings, "
            "so that session cannot continue."
        )
    return await _run_session(
        session,
        specialists[session.agent],
        request,
        ctx,
        sub_usage,
        session_locks,
        new_session=False,
    )


async def _delegate_or_follow(
    name: AgentName,
    specialist: Agent[NoesisDeps, str],
    request: str,
    session_id: str | None,
    ctx: RunContext[NoesisDeps],
    specialists: dict[AgentName, Agent[NoesisDeps, str]],
    enabled: set[str],
    sub_usage: RunUsage,
    sub_sessions: dict[str, DelegationSession],
    session_locks: dict[str, asyncio.Lock],
) -> dict[str, object] | str:
    """Start a new session when no id is given, otherwise continue that session."""
    if session_id:
        return await _follow_up(
            name,
            session_id,
            request,
            ctx,
            specialists,
            enabled,
            sub_usage,
            sub_sessions,
            session_locks,
        )
    return await _delegate(
        name,
        specialist,
        request,
        ctx,
        sub_usage,
        sub_sessions,
        session_locks,
    )


def build(
    model: Model,
    model_settings: ModelSettings | None = None,
    *,
    enabled: set[str],
    mentor_agent: Agent[NoesisDeps, str],
    examiner_agent: Agent[NoesisDeps, str],
    archivist_agent: Agent[NoesisDeps, str],
    sub_usage: RunUsage,
    sub_sessions: dict[str, DelegationSession],
) -> Agent[NoesisDeps, str]:
    """Build the router agent; only enabled delegation tools are registered."""
    specialists: dict[AgentName, Agent[NoesisDeps, str]] = {
        "mentor": mentor_agent,
        "examiner": examiner_agent,
        "archivist": archivist_agent,
    }
    session_locks: dict[str, asyncio.Lock] = {}
    agent: Agent[NoesisDeps, str] = Agent(
        model,
        deps_type=NoesisDeps,
        instructions=system_prompt(enabled, sub_sessions),
        model_settings=model_settings,
    )

    if "mentor" in enabled:

        @runtime_tool(agent, role="main")
        async def mentor(
            ctx: RunContext[NoesisDeps],
            request: str,
            session_id: str | None = None,
        ) -> dict[str, object] | str:
            """Delegate teaching, hints, or output interpretation to the Mentor.

            Omit session_id to start a new Mentor session. Pass the full
            session_id of an existing Mentor session (for example mentor-1) to
            continue that thread.

            Args:
                request: The learner's question plus the context the Mentor needs.
                session_id: Existing Mentor session id, or omit for a new session.
            """
            return await _delegate_or_follow(
                "mentor",
                mentor_agent,
                request,
                session_id,
                ctx,
                specialists,
                enabled,
                sub_usage,
                sub_sessions,
                session_locks,
            )

    if "examiner" in enabled:

        @runtime_tool(agent, role="main")
        async def examiner(
            ctx: RunContext[NoesisDeps],
            request: str,
            session_id: str | None = None,
        ) -> dict[str, object] | str:
            """Delegate quizzes, answer review, or scoring to the Examiner.

            Omit session_id to start a new Examiner session. Pass the full
            session_id of an existing Examiner session (for example examiner-1)
            to continue that thread.

            Args:
                request: What to test or evaluate, plus the learner's answer if any.
                session_id: Existing Examiner session id, or omit for a new session.
            """
            return await _delegate_or_follow(
                "examiner",
                examiner_agent,
                request,
                session_id,
                ctx,
                specialists,
                enabled,
                sub_usage,
                sub_sessions,
                session_locks,
            )

    if "archivist" in enabled:

        @runtime_tool(agent, role="main")
        async def archivist(
            ctx: RunContext[NoesisDeps],
            request: str,
            session_id: str | None = None,
        ) -> dict[str, object] | str:
            """Delegate labs, articles, tools, or platforms to the Archivist.

            Omit session_id to start a new Archivist session. Pass the full
            session_id of an existing Archivist session (for example
            archivist-1) to continue that thread.

            Args:
                request: The topic, skill area, and level to find resources for.
                session_id: Existing Archivist session id, or omit for a new session.
            """
            return await _delegate_or_follow(
                "archivist",
                archivist_agent,
                request,
                session_id,
                ctx,
                specialists,
                enabled,
                sub_usage,
                sub_sessions,
                session_locks,
            )

    if "fetch_user_information" in enabled:

        @runtime_tool(agent, role="main")
        def fetch_user_information(ctx: RunContext[NoesisDeps]) -> str:
            """Read the user's profile (username, GitHub, LinkedIn, bio) to personalize requests."""
            return profile_summary(ctx.deps.profile)

    register_learning_tools(agent, "main", enabled)
    return agent
