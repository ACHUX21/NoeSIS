# Skills & evidence workspace

## Where to find it

Open the sidebar's **Skills & evidence** view, or use the **Skills** button in a
chat header. The older per-session **Learning record → Web competency definitions**
list remains available, but the dedicated workspace is the primary place to see:

- what each observable competency asks you to demonstrate;
- which guided attempts, assisted CTF completions, artifacts, exposure records,
  formative rubrics and learner-reviewed feedback are linked to it;
- which evidence is still unknown;
- a deterministic suggested next practice step.

## What “what do I lack?” means here

NoeSIS does **not** claim that you lack a skill when evidence is missing. It
shows **evidence gaps**:

- no guided attempt recorded;
- no learner-visible artifact attached;
- no reproducible formative rubric bound to an attempt;
- no learner-reviewed feedback;
- prerequisite evidence not linked;
- assisted completion or guidance not counted as independent evidence.

These are statements about the learning ledger. **Unknown is not zero, weak or
failed.** A verified generated flag, a self-reported completion, a hinted run,
an artifact and a learner self-review are all recorded separately from
independent evidence.

## What the workspace deliberately does not show

- No proficiency percentage, level, rank or mastery badge.
- No calibrated difficulty or readiness score.
- No composite score, dimension weights or aggregate across attempts.
- No private attempt objectives, artifact contents, exposure notes, model
  histories, tool arguments, flags or review rationales.
- No claim that Examiner feedback is correctness-verified.
- No independent assessment result: that feature is not implemented.

Every competency is `unassessed`. The API returns `proficiency: null`,
`independent_evidence: false`, `correctness_verified: false` and
`score_kind: evidence_coverage_not_skill_score`.

## Evidence classes

The backend assigns one conservative class per competency:

| Class | Meaning |
|---|---|
| `no_evidence_recorded` | No guided attempt linked to this competency. |
| `guided_practice_recorded` | At least one guided attempt exists. |
| `assisted_challenge_completion` | An assisted/solved generated-flag CTF exists. |
| `formative_rubric_bound` | A frozen rubric was attached to an attempt. |
| `learner_reviewed_guided_feedback` | The learner explicitly reviewed guided feedback. |

These classes describe the newest *kind* of evidence present. They are not an
ordinal skill scale and do not replace one another as verified achievement.

## Suggested next evidence

The workspace suggests up to three competencies using a deterministic
priority: missing guided evidence, prerequisite evidence gaps, then missing
rubric/review evidence. This is an **evidence path**, not a difficulty ranking
or a claim about what the learner should be able to do.

“Practice this” opens a fresh chat with a draft prompt; it does not send a
model request until the learner presses Send. “Open evidence conversation”
restores the server-side conversation that contains the linked records. From
there, the learner can use **Learning record** to attach a rubric, artifact or
review.

## Backend API

`GET /api/skills/overview` is a read-only, deterministic projection of:

- the versioned web competency ontology;
- `challenge_attempts`;
- `live_ctfs` (assisted completions only);
- `artifacts`, `challenge_exposure` and `hint_events` as counts only;
- `attempt_rubrics`, `rubric_proposals` and `formative_reviews` with sealed
  record-hash verification.

Attempts from a different ontology version are reported as incompatible and
not counted toward current competencies. Corrupt sealed formative records make
the overview fail closed with HTTP 409. No schema migration is required.

The response never includes model history, tool arguments, session goals,
artifact text, exposure notes, review rationales, flags, image names or host
paths. It also reports platform limits: independent exams unavailable,
proficiency not implemented, difficulty uncalibrated, and infrastructure
failures excluded from learner judgments.

## Verification

Backend tests cover an empty ledger, a rich learner ledger, private-text
exclusion, API read-only behavior, unassessed proficiency, evidence gap
classification, sealed-record tamper detection and recommended evidence paths.
Frontend tests cover the read-only API request, literal search and filters that
separate unknown evidence from practiced/reviewed records. The production UI
is also checked in a browser.

## Next missing capability

A true “what do I know / how good am I / how can I prove it?” assessment still
requires independent, protected exams, delayed retention checks, validated
rubric items and human/technical integrity controls. Until those exist, this
workspace is the honest replacement: **evidence coverage, not a skill score**.
