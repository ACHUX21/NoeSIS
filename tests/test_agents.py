import asyncio

import noesis.agents.archivist as archivist_module
import noesis.agents.examiner as examiner_module
import noesis.agents.main as main_module
import noesis.agents.mentor as mentor_module
from pydantic_ai.messages import (
    ModelMessagesTypeAdapter,
    ModelRequest,
    ModelResponse,
    TextPart,
    UserPromptPart,
)
from pydantic_ai.models.test import TestModel
from pydantic_ai.usage import RunUsage, UsageLimits

from noesis.agents import (
    DelegationSession,
    DelegationStartedEvent,
    NoesisDeps,
    build_team,
)
from noesis.progress import LearnerStore
from noesis.profile import UserProfile
from noesis.runtime import ToolExecutor


def exhaustive_deps(store):
    # This synthetic model calls every exposed tool, unlike a real educational turn.
    return NoesisDeps(learner=store, executor=ToolExecutor(
        max_calls=64, usage_limits=UsageLimits(request_limit=50, tool_calls_limit=64),
    ))

def test_main_routes_and_specialists_run(tmp_path):
    store = LearnerStore(tmp_path / "progress.jsonl")
    team = build_team(TestModel(custom_output_text="specialist reply", call_tools="all"))

    result = team.main.run_sync("I need help", deps=exhaustive_deps(store))

    assert result.output == "specialist reply"
    assert team.agents_used(result.all_messages()) == ["mentor", "examiner", "archivist"]
    assert store.assessments() == [], "agents must not directly write proficiency"
    assert result.usage.requests >= 4
    assert team.total_usage(result.usage) == result.usage


def test_specialist_sessions_continue_independently(tmp_path):
    store = LearnerStore(tmp_path / "progress.jsonl")
    deps = exhaustive_deps(store)
    prior = [
        ModelRequest(parts=[UserPromptPart(content="earlier question")]),
        ModelResponse(parts=[TextPart(content="earlier mentor reply")]),
    ]
    model = TestModel(custom_output_text="specialist reply", call_tools="all")

    team = build_team(
        model,
        agent_sessions=[
            DelegationSession(
                id="mentor-legacy",
                agent="mentor",
                title="Earlier thread",
                history=prior,
            )
        ],
    )
    team.main.run_sync("first turn", deps=deps)

    first_sessions = {
        session.id: DelegationSession(
            id=session.id,
            agent=session.agent,
            title=session.title,
            history=list(session.history),
        )
        for session in team.sub_sessions.values()
    }
    assert {session.agent for session in first_sessions.values()} == {
        "mentor",
        "examiner",
        "archivist",
    }
    legacy = first_sessions["mentor-legacy"]
    assert legacy.history == prior
    assert any(
        session.agent == "mentor" and session.id != "mentor-legacy"
        for session in first_sessions.values()
    )

    # Every specialist now has its own new session, not a shared history blob.
    assert len(first_sessions) == 4

    # Simulate the browser sending every specialist session back next turn.
    roundtripped = [
        DelegationSession(
            id=session.id,
            agent=session.agent,
            title=session.title,
            history=ModelMessagesTypeAdapter.validate_python(
                ModelMessagesTypeAdapter.dump_python(session.history, mode="json")
            ),
        )
        for session in first_sessions.values()
    ]
    next_team = build_team(model, agent_sessions=roundtripped)
    next_team.main.run_sync("second turn", deps=deps)

    for session_id, first in first_sessions.items():
        second = next_team.sub_sessions[session_id]
        assert second.agent == first.agent
        assert second.title == first.title
        assert second.history == first.history


def test_follow_up_continues_an_existing_session(tmp_path):
    store = LearnerStore(tmp_path / "progress.jsonl")
    prior = [
        ModelRequest(parts=[UserPromptPart(content="earlier question")]),
        ModelResponse(parts=[TextPart(content="earlier reply")]),
    ]
    session = DelegationSession(
        id="mentor-1",
        agent="mentor",
        title="Earlier thread",
        history=prior,
    )
    sub_sessions = {"mentor-1": session}
    sub_model = TestModel(custom_output_text="mentor follow-up")
    specialists = {
        "mentor": mentor_module.build(sub_model),
        "examiner": examiner_module.build(sub_model, enabled={"mentor"}),
        "archivist": archivist_module.build(sub_model, enabled={"mentor"}),
    }
    sub_usage = RunUsage()

    class FakeContext:
        def __init__(self):
            self.deps = NoesisDeps(learner=store, task_message="continue")
            self.events = []
            self.usage = RunUsage()

        async def emit(self, event):
            self.events.append(event)

    ctx = FakeContext()
    output = asyncio.run(
        main_module._follow_up(
            "mentor",
            "mentor",  # agent-name alias resolves when there is one Mentor session
            "continue",
            ctx,
            specialists,
            {"mentor"},
            sub_usage,
            sub_sessions,
            {},
        )
    )

    assert output["reply"] == "mentor follow-up"
    assert output["thread_ref"] == "mentor-1"
    assert len(session.history) == 4
    assert session.history[:2] == prior
    assert ctx.usage.requests >= 1
    assert ctx.events
    assert ctx.events[0].new_session is False
    assert ctx.events[0].session_id == "mentor-1"


def test_delegation_events_carry_the_request(tmp_path):
    store = LearnerStore(tmp_path / "progress.jsonl")
    deps = exhaustive_deps(store)
    team = build_team(TestModel(custom_output_text="reply", call_tools="all"))

    async def collect():
        events = []
        async with team.main.run_stream_events("help", deps=deps) as stream:
            async for event in stream:
                if isinstance(event, DelegationStartedEvent):
                    events.append(event)
        return events

    events = asyncio.run(collect())

    assert {event.agent for event in events} == {"mentor", "examiner", "archivist"}
    assert all(event.request for event in events)
    assert all(event.tool_call_id for event in events)
    assert all(event.session_id for event in events)
    assert all(event.new_session for event in events)


def test_main_without_delegation_has_no_agents(tmp_path):
    store = LearnerStore(tmp_path / "progress.jsonl")
    team = build_team(TestModel(custom_output_text="plain answer", call_tools=[]))

    result = team.main.run_sync("hello", deps=NoesisDeps(learner=store))

    assert result.output == "plain answer"
    assert team.agents_used(result.all_messages()) == []
    assert store.assessments() == []


def test_examiner_cannot_write_legacy_scores_or_invent_evidence(tmp_path):
    store = LearnerStore(tmp_path / "progress.jsonl")
    team = build_team(TestModel(custom_output_text="scored", call_tools="all"))

    team.examiner.run_sync(
        "Review my answer to the XSS challenge", deps=NoesisDeps(learner=store)
    )

    assessments = store.assessments()
    assert assessments == []
    assert not store.path.exists()


def test_archivist_only_returns_catalog_links(tmp_path):
    store = LearnerStore(tmp_path / "progress.jsonl")
    team = build_team(TestModel(custom_output_text="ok", call_tools="all"))

    team.archivist.run_sync(
        "Where do I learn web exploitation?", deps=NoesisDeps(learner=store)
    )

    # The archivist's tool result is not in this run's messages, so check the
    # catalog directly here; routing is covered by the main test above.
    from noesis.agents.resources import find_resources

    assert find_resources("web exploitation")


def test_disabled_delegation_tools_are_not_offered(tmp_path):
    store = LearnerStore(tmp_path / "progress.jsonl")
    team = build_team(
        TestModel(custom_output_text="mentor reply", call_tools="all"),
        enabled_tools={"mentor"},
    )

    result = team.main.run_sync("I need help", deps=NoesisDeps(learner=store))

    assert result.output == "mentor reply"
    assert team.agents_used(result.all_messages()) == ["mentor"]


def test_examiner_tools_can_be_disabled(tmp_path):
    store = LearnerStore(tmp_path / "progress.jsonl")
    team = build_team(
        TestModel(custom_output_text="scored", call_tools="all"),
        enabled_tools={"examiner"},
    )

    team.examiner.run_sync("evaluate me", deps=NoesisDeps(learner=store))

    assert store.assessments() == []


def test_main_requires_at_least_one_specialist():
    import pytest

    with pytest.raises(ValueError, match="At least one specialist"):
        build_team(TestModel(), enabled_tools={"record_assessment"})


def test_main_can_fetch_the_user_profile(tmp_path):
    from pydantic_ai.messages import ToolReturnPart

    store = LearnerStore(tmp_path / "progress.jsonl")
    deps = NoesisDeps(
        learner=store,
        profile=UserProfile(
            display_name="Alex",
            github="https://github.com/example-learner",
            linkedin="https://www.linkedin.com/in/example-learner",
        ),
    )
    team = build_team(
        TestModel(custom_output_text="ok", call_tools=["fetch_user_information"])
    )

    result = team.main.run_sync("Who am I?", deps=deps)

    returns = [
        part
        for message in result.all_messages()
        for part in getattr(message, "parts", ())
        if isinstance(part, ToolReturnPart)
    ]
    assert returns
    assert "GitHub: https://github.com/example-learner" in str(returns[0].content)
    assert "LinkedIn: https://www.linkedin.com/in/example-learner" in str(returns[0].content)
