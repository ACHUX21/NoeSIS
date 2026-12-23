# Trusted learning-session foundation

This slice implements the first milestone from the NoeSIS handoff review. It
does not implement the entire proposed platform or claim educational validation.

## Boundaries

| Component | Owns | Does not own |
|---|---|---|
| Agents | Educational dialogue, specialist requests, qualitative evaluation proposals | Proficiency, accepted evidence, authorization, arbitrary execution |
| `runtime.py` | Canonical tool contracts, application-bound roles, current-mode policy, execution bounds, audit | Skill scoring or lab deployment |
| `memory.py` | Learner-scoped records, transactional events and projections, task/session lifecycle, durable histories | AI judgment, qualification, or mastery |
| `contracts.py` | Strict evidence-linked proposal schema | Rubric validation or final assessment decisions |
| API/UI | Learner input and safe presentation | Authoritative model transcripts or restricted evaluation context |

The existing four-agent composition, provider interface, research service,
settings, themes, and streaming chat remain in use. Research errors now cross
the shared executor as sanitized failures rather than successful text results.

## Persistence and recovery

`<data-root>/learners/learner_001/learner.db` contains sessions, tasks, messages,
Main histories, specialist threads, evaluation proposals, and an ordered domain
event log. The database is created with mode `0600`; the learner directory is
created with mode `0700`. SQLite uses WAL, foreign keys, a schema version, and
explicit write transactions.

Task creation records learner input before model dispatch. A unique per-session
request key prevents repeated dispatch; conflicting reuse is rejected. Only one
task per session can be pending/running. Event writes and their corresponding
state changes commit together.

The app holds a POSIX advisory runtime lease during its lifespan. A second
worker using the same learner database fails instead of recovering a live
runtime's tasks. On restart, pending/running tasks become `interrupted`; their
input and completed specialist results remain available. They are never
automatically replayed. The learner can explicitly send a new turn.

This is intentionally a **single-worker, local, single-learner** deployment.
Do not run it with multiple Uvicorn workers or expose it as an authenticated
multi-user service. Local Host/Origin checks reduce browser-origin and DNS
rebinding risk; they are not authentication against other programs on the host.

## Tool execution

Every registered tool has a canonical name, Pydantic input model, allowed roles
and modes, side-effect category, timeout, output bound, and audit policy. The
shared result envelope is `{status, data, error_code}`. Runtime code binds caller
roles; arguments cannot supply a role or override learner/task scope.

Production execution also checks the active durable task and reads its session
mode from storage. Request/token usage is shared by Main and nested specialists,
not counted twice. The executor separately bounds tool calls and sanitizes
errors. These are per-turn limits, not a lifetime learner budget.

Current tools are allowed only in guided mode. Independent session creation is
rejected, and the executor denies existing tools in independent mode. This is a
fail-closed placeholder, **not an implemented independent exam**.

The browser receives safe specialist replies and generic utility activity,
never raw model histories or arbitrary tool arguments. There is no instructor
vault in this slice, and no claim that a solution vault has been isolated.

## Evaluation is not proficiency

The old `record_assessment` tool is removed. `submit_answer_evaluation` can store
only a qualitative proposal with a rationale and real learner-message references
from the same session. The service independently validates its schema and
references, records evaluator/model provenance, and deduplicates identical
submissions within a task.

Every proposal remains `validation_status=proposed`; it cannot write accepted
skill evidence, scores, ranks, or mastery. An agent-generated skill mapping is
also only a proposal until an ontology and rubric policy exist.

Existing JSONL ratings are preserved, labeled unvalidated, and never promoted
to mastery. The former recording opt-out maps to the new proposal tool unless
the user has explicitly set its new preference.

## Compatibility and UI

The chat API now requires `session_id` and `request_id`. It rejects extra fields,
including client-provided `history`, `agent_sessions`, role, or learner identity.
`done` returns IDs rather than model transcripts.

On startup the frontend restores server-owned session messages. It displays the
learning goal, guided/unassessed status, pause/resume controls, and interrupted
task outcomes. Older local chats remain readable; their model histories are
not imported. The next turn creates a separate trusted session, leaving the
original local transcript intact.

The sidebar's delete action only removes a local presentation cache, with an
explicit confirmation explaining that server records remain. It is **not**
privacy deletion. Export, retention, deletion, and full backup/restore UX remain
to be implemented. Back up SQLite using its backup mechanism or stop the app
before copying the database; copying only the live database file can omit WAL
transactions.

## Verified acceptance cases

- Existing provider/settings/research behavior and frontend compilation.
- Durable goals, messages, histories, proposals, tasks, and ordered events.
- Transaction rollback when event persistence fails.
- Reopened storage and real application restart recovery without model dispatch.
- Exclusive runtime ownership and one active task per session.
- Idempotent completed-result replay, conflicting-key rejection, no duplicate usage.
- Forged history, role, and scope rejection; out-of-session evidence rejection.
- All existing tools denied in independent mode.
- Shared team request budgets, bounded timeout, durable explicit cancellation.
- Sanitized errors and learner-safe API projections.
- Frontend recovery, legacy-context exclusion, and API request construction.

Run:

```bash
uv run pytest
cd frontend
npm test
npm run build
```

Tests use simulated models and HTTP fixtures. They do not establish live model
teaching quality, grading reliability, current third-party API availability,
SSRF containment in Firecrawl, or container/VM isolation.

## Follow-on milestone

The next slice is implemented in [learning-evidence.md](learning-evidence.md):
versioned web competencies, guided attempts, private/shared artifacts, assistance
and exposure records. The original foundation behavior above remains in place.

## Remaining slices

The [catalog slice](ctf-catalog.md) now supplies a small reviewed metadata pack
and catalog-guided tracking without deployment.

1. Reviewed rubric criteria, evidence acceptance, deterministic scoring with
   explicit unknown/coverage behavior, and reproducible calculations.
2. Independently qualified labs and isolation tests before enabling exams or
   automated archive imports.

Still missing: full task scheduling/outbox reconciliation, hint-content review
gates, complete scoped context retrieval, event-projection rebuilds, privacy
workflows, and assessment calibration. No archive code is downloaded or executed
by this milestone.
