"""Display metadata and enablement rules for the agent team's tools."""

from pydantic import BaseModel

from .base import DELEGATION_TOOLS


class ToolSpec(BaseModel):
    name: str
    label: str
    description: str
    delegation: bool = False


class AgentSpec(BaseModel):
    id: str
    name: str
    role: str
    description: str
    tools: list[ToolSpec]


MAIN_TOOLS = [
    ToolSpec(
        name="mentor",
        label="Mentor delegation",
        description="Hand teaching, hints, and methodology to the Mentor.",
        delegation=True,
    ),
    ToolSpec(
        name="examiner",
        label="Examiner delegation",
        description="Hand questions and evidence-linked evaluation proposals to the Examiner.",
        delegation=True,
    ),
    ToolSpec(
        name="archivist",
        label="Archivist delegation",
        description="Hand resource discovery to the Archivist.",
        delegation=True,
    ),
    ToolSpec(
        name="fetch_user_information",
        label="Fetch user profile",
        description="Read the user's profile so specialist requests can be personalized.",
    ),
]

EXAMINER_TOOLS = [
    ToolSpec(
        name="submit_answer_evaluation",
        label="Submit answer evaluation",
        description="Persist an unvalidated evidence-linked proposal; never writes proficiency.",
    ),
    ToolSpec(
        name="learner_profile",
        label="Learner profile",
        description="Review unvalidated legacy assessment history, not a proficiency profile.",
    ),
]

ARCHIVIST_TOOLS = [
    ToolSpec(
        name="search_resources",
        label="Search curated resources",
        description="Search the built-in, pre-vetted cybersecurity resource catalog.",
    ),
    ToolSpec(
        name="web_search",
        label="Web search",
        description="Discover current documentation and articles through local Firecrawl.",
    ),
    ToolSpec(
        name="web_fetch",
        label="Web fetch",
        description="Read and extract a public page through local Firecrawl.",
    ),
    ToolSpec(
        name="search_papers",
        label="Search papers",
        description="Find academic cybersecurity research through OpenAlex.",
    ),
]

SKILL_DEFINITION = ToolSpec(
    name="get_skill_definition", label="Competency definition",
    description="Read provisional versioned competencies and observable criteria.",
)
ATTEMPT_CONTEXT = ToolSpec(
    name="get_attempt_context", label="Learning attempt context",
    description="Read only this attempt's facts and explicitly shared artifacts.",
)
MAIN_TOOLS.extend([
    SKILL_DEFINITION, ATTEMPT_CONTEXT,
    ToolSpec(name="get_skill_profile", label="Skill activity",
             description="Read guided activity counts; unknown proficiency is never zero."),
])
EXAMINER_TOOLS.extend([SKILL_DEFINITION, ATTEMPT_CONTEXT])
ARCHIVIST_TOOLS.append(SKILL_DEFINITION)
ARCHIVE_TOOLS = [
    ToolSpec(name="ctf_archive_search", label="Research CTF Archive",
             description="Find recent web challenges, read public writeups for educational value, and offer chat cards."),
    ToolSpec(name="ctf_archive_inspect", label="Inspect archive challenge",
             description="Read a discovered challenge's description and source file names; never execute source."),
]
MAIN_TOOLS.extend(ARCHIVE_TOOLS)
ARCHIVIST_TOOLS.extend(ARCHIVE_TOOLS)
FORMATIVE_RUBRIC = ToolSpec(
    name="get_assessment_rubric", label="Formative rubric",
    description="Read a learner-attached, provisional rubric; no prior subjective grades.",
)
MAIN_TOOLS.append(FORMATIVE_RUBRIC)
EXAMINER_TOOLS.extend([
    FORMATIVE_RUBRIC,
    ToolSpec(name="submit_rubric_evaluation", label="Propose rubric feedback",
             description="Submit cited criterion judgments for learner review; never accepts evidence or awards proficiency."),
])

AGENTS: tuple[AgentSpec, ...] = (
    AgentSpec(
        id="main",
        name="Main",
        role="Decides what happens next",
        description="Routes every turn to a specialist and returns their answer.",
        tools=MAIN_TOOLS,
    ),
    AgentSpec(
        id="mentor",
        name="Mentor",
        role="Teaches you",
        description="Socratic teaching with scoped attempt context and competency definitions.",
        tools=[SKILL_DEFINITION, ATTEMPT_CONTEXT, FORMATIVE_RUBRIC],
    ),
    AgentSpec(
        id="examiner",
        name="Examiner",
        role="Evaluates you",
        description="Reviews answers and submits evidence-linked evaluation proposals, not scores.",
        tools=EXAMINER_TOOLS,
    ),
    AgentSpec(
        id="archivist",
        name="Archivist",
        role="Finds resources",
        description="Researches current docs and papers, and maintains the curated resource catalog.",
        tools=ARCHIVIST_TOOLS,
    ),
)

TOOL_NAMES: tuple[str, ...] = tuple(dict.fromkeys(
    tool.name for agent in AGENTS for tool in agent.tools
))


def default_tools() -> dict[str, bool]:
    return {name: True for name in TOOL_NAMES}


def resolve_enabled_tools(overrides: dict[str, bool] | None = None) -> set[str]:
    """Tool names that should be registered, honoring saved overrides."""
    overrides = dict(overrides or {})
    # Preserve the user's previous opt-out, without retaining the unsafe tool.
    if "record_assessment" in overrides and "submit_answer_evaluation" not in overrides:
        overrides["submit_answer_evaluation"] = overrides["record_assessment"]
    if "submit_answer_evaluation" in overrides and "submit_rubric_evaluation" not in overrides:
        # A new proposal format must not silently undo a recording opt-out.
        overrides["submit_rubric_evaluation"] = overrides["submit_answer_evaluation"]
    return {name for name in TOOL_NAMES if overrides.get(name, True)}


def delegation_names(enabled: set[str]) -> list[str]:
    return [name for name in DELEGATION_TOOLS if name in enabled]
