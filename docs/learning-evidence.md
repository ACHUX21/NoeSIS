# Milestone: learner activity and evidence tracking

## What is usable

Open **Learning record** in the chat header. You can create a learning session
without an AI call, start a guided attempt, select 1–5 observable competencies,
store reviewed text artifacts, disclose prior/outside assistance, and record a
reflection and outcome. The view restores from server storage after reload.

The initial `web-0.1` ontology covers HTTP, authentication, authorization, SQL
injection, XSS, SSRF, API authorization and source review. It has prerequisite
edges and observable criteria, but is provisional—not a calibrated grading
rubric or an accredited taxonomy. All proficiency stays **unassessed/null**,
not zero. Guided activity counts do not imply demonstrated competence.

## Separation of responsibilities

- `catalog/web_skills.json` and `skills.py`: versioned definitions and graph
  validation. Historical snapshots are immutable in learner storage.
- `evidence_contracts.py`: strict submission schemas and schema-v2 migration.
- `evidence.py`: deterministic attempt, exposure, artifact and assistance
  lifecycle. Learner mutations require API-installed capabilities; agents
  cannot close attempts, forge validation, or change provenance.
- `artifacts.py`: bounded, private UTF-8 blob storage with SHA-256 verification.
  It does not fetch host paths, render HTML, process PDFs, or execute commands.
- `agents/learning_tools.py`: one shared implementation of competency
  definitions, activity profile and runtime-bound attempt-context reads.
- `web.py`: records disclosures before SSE delivery; the learner projection
  remains separate from internal agent context.

There are still four agents. No Skill Calculator agent, scoring service, lab
runtime, archive downloader or qualification authority is introduced here.

## Challenge identity and exposure

For manual attempts, challenge keys, revisions, families and authorization are **learner-declared**.
They are not approved deployment manifests. No challenge is downloaded, launched,
or objective-validated by this milestone.

Attempt start preserves the declared prior-exposure statement separately from
the deterministic historical lookup. Existing exposure to the same key or a
declared family takes precedence over a new “no known exposure” statement.
Missing exposure/family information remains unknown. “No known exposure
reported” is not verified unseen status. Renamed or unrecognized challenge
families cannot be detected reliably. The follow-on [catalog milestone](ctf-catalog.md)
adds canonical metadata identities and conservative family warnings; it does not
validate actual lab versions or prove unseen status.

Starting an attempt is itself platform-recorded exposure. Writeup/solution
access and outside assistance can be disclosed by the learner, including after
closing an attempt. Platform and learner-reported provenance are distinct and
append-only. These records cannot establish absence of external assistance.

Only one attempt can be active per session. Starting another attempt archives
Main/specialist context before resetting their working threads, so prior shared
challenge artifacts do not silently carry forward. Learner-visible messages
and the archived source context are retained. A completed request from another
attempt cannot be replayed as a new attempt's stream.

The dedicated **Skills & evidence** workspace presents these records across
sessions as evidence coverage, not a proficiency score. See
[skills-workspace.md](skills-workspace.md). Unknown evidence is never treated
as a zero skill level.

## What counts as assistance

Every learner-visible Main text response and successful specialist reply during
an active attempt is conservatively classified as **unclassified guidance**.
It is not enough for a model to omit a hint tool, label its own reply “level 0,”
or claim the work was independent.

A durable assistance marker is committed before the first text chunk or
specialist reply is exposed. Complete content is recorded when available;
cancellation preserves partial content. A hard crash can leave only the initial
excerpt, explicitly marked `initial`. The ledger does not pretend to have the
missing content. Replayed responses use the original record rather than
creating duplicate assistance.

The system knows what it made available, not whether the human actually read
it. `receipt_verified=false` and `assistance_level=null` are intentional.
Specialist and Main disclosures from one task are correlated activity, not
independent performances or separately earned skill evidence.

Independent assessment remains unavailable, and every attempt has
`independent_evidence=false`. Preapproved hint levels/content review, exposure
similarity checks, exam isolation and validated completion are future work.

## Artifacts, privacy and provenance

Artifacts require explicit review-for-secrets confirmation and default to
private. Sharing is opt-in and warns that content may reach the configured
model provider. It is not automatic redaction, encryption, or proof that the
content contains no secrets.

Each artifact stores immutable provenance, a digest, exact UTF-8 size, and a
stable record ID; titles never become paths. Reads reject symlinks, nonregular
files, missing content and hash/size mismatches. API previews are plain text.
The body is never executed or treated as an agent instruction.

Only shared artifacts from the task-bound attempt can enter educational
context. That context has a 12,000-character combined content budget and at
most ten artifacts. Private titles, IDs and bodies are excluded. Current
exposure facts are included without private exposure notes. Archivist cannot
read learner attempt context. Examiner gets facts and shared evidence, not
earlier subjective evaluations.

Examiner proposals may cite verified-in-storage shared artifact references or
learner messages in scope. Linked proposals retain the attempt and ontology
version. Private, corrupt and out-of-attempt references are rejected. A valid
hash proves stored-content integrity, **not authentic performance**. Proposals
still remain unaccepted; no score or mastery state is changed.

Each artifact is at most 65,536 characters / 262,144 UTF-8 bytes, with at most
100 artifacts per attempt. API mutation bodies have a separate 512-KiB wire
limit, including chunked requests. No arbitrary files or binary uploads are
accepted.

## Transactions, migration and faults

Schema v1 migrates to v2 without replacing existing goals, messages, histories,
tasks or evaluations. Stop the old app before upgrading: the runtime lease
prevents migrating an active database. Reopening an upgraded database does not
rerun the migration.

Attempt, outcome, exposure, artifact-reference and assistance events commit
with their SQL state changes. Mutation request keys provide replay safety and
reject conflicting input. Artifact blobs are atomically published before the
database reference is committed. A database failure may leave an orphan blob,
but cannot reference a half-written blob. The integrity endpoint reports
unreferenced and missing/corrupt content; it never automatically deletes it.

Outcomes include self-reported completion, stopped work, infrastructure failure
and invalid lab. They are immutable activity outcomes, never accepted practical
evidence. Lab faults and artifact-storage faults do not lower a learner score.

Still missing: privacy export/deletion/retention UX, consent revocation and
cloud-provider redaction workflows, full projection rebuilds, automated orphan
reconciliation and reviewed assessment policies.

## Verification

The offline suite covers migration preservation/locking, graph validation,
immutable snapshots, unknown-vs-zero proficiency, idempotency, forged writes,
context rotation, exposure history, exact/private/shared artifacts, corruption,
symlinks, storage/SQL partial failure, context budgets, actual registered agent
tools, before-SSE assistance capture, duplicate replay, cancellation, and body
limits.

Frontend tests cover session restoration, privacy flags, request construction
and mutation keys. Browser smoke testing uses a separate temporary data root
and no model requests: create session → start attempt → save a private artifact
→ close as a lab fault → reload and recover the record.

Tests do not validate live teaching quality, scoring, archive compatibility,
container isolation or the completeness of external-assistance telemetry.

## Follow-on milestone

The small [curated CTF catalog](ctf-catalog.md) now connects pinned source
metadata to this guided tracking workflow. No deployment/import is automated;
independent exams remain unavailable.
