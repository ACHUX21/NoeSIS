# Milestone: versioned formative rubrics and deterministic feedback

## Completed scope

An attempt's **Learning record → Formative rubric feedback** now supports:

1. Read the provisional rubric and explicitly attach its immutable version.
2. Ask the Examiner to propose criterion judgments grounded in cited learner
   messages or explicitly shared artifacts.
3. Inspect the cited evidence and accept it **for guided feedback only**, or
   reject the proposal, with a rationale and self-review acknowledgment.
4. Inspect deterministic theory/methodology feedback values, unknown dimensions,
   calculation references and append-only review history.
5. Explicitly supersede a review without changing the original record.

This is the smallest scoring-policy slice that the current evidence can
support. It is **not** an independent assessment engine, expert-grade acceptance
workflow, or a proficiency calculator. The skill profile, ranks and mastery
remain unassessed. No challenge execution, provisioning or validation was added.

## Policy and review status

`src/noesis/catalog/guided_feedback.json` defines `guided-feedback-0.1`,
mapped to competency ontology `web-0.1`.

The criteria and arithmetic underwent **AI-assisted developer review** on
2026-12-09. They are provisional: not independently reviewed by an educator,
not calibrated against expert grading, and not a validated learning-outcome
measure. The UI and API preserve these limitations.

The same three solution-free criteria apply within each attempt's selected
competencies, anchored to their frozen observable definitions:

- `conceptual_model` — theory, using relevant mechanisms and trust boundaries.
- `investigation_plan` — methodology, using hypotheses, controlled comparisons,
  expected observations and authorized scope.
- `evidence_interpretation` — methodology, separating observations, alternatives
  and limitations from unverified runtime claims.

No answer key, payload, flag, solution, protected interview item or privileged
instructor material is included. Attaching a rubric alone sends nothing to an
LLM. Explicitly shared material still follows the existing provider boundary.

## Acceptance is limited to formative use

The Examiner can submit **proposals only**. Main and Mentor can read the attached
rubric; Archivist cannot access the learner's review workflow. The rubric read
tool deliberately excludes previous judgments and self-review rationales to
avoid anchoring.

Only a runtime-scoped learner operation can attach a rubric or review a proposal.
The learner confirms that their decision is self-review. The deterministic
service checks admissibility, not the truth of an explanation:

- The task must belong to a running guided session and a bound active attempt.
- Rubric hash, competency and criterion IDs must match server-controlled state.
- Each judgment has a rationale, explicit uncertainty and distinct evidence
  references.
- References must identify learner messages or explicitly shared artifacts from
  this exact attempt, never assistant hints, another attempt or private material.
- Evidence content hashes, byte sizes and artifact integrity are checked when
  proposed, before acceptance, and when calculating current values.
- Existing waiting/paused/running/completed mutation rules remain in force.
- Missing, changed, broken, ambiguous or high-uncertainty evidence cannot become
  an observed learner failure.

Records are labeled `learner_self_review` / `learner_reviewed_guided_feedback`,
`correctness_verified=false`, `independent_evidence=false` and
`proficiency_changed=false`. “Accepted for guided feedback” does **not** mean
accepted evidence of proficiency, verified practical success or expert agreement.
Legacy free-form evaluation proposals remain proposals; none are automatically
converted or accepted.

The new rubric-proposal tool inherits an existing evaluation-recording opt-out
unless the learner explicitly overrides it in settings.

## Deterministic calculation

Judgment values are fixed by the frozen policy, not supplied by a client or LLM:

| Judgment | Formative value |
|---|---:|
| Demonstrated | 100 |
| Partial | 50 |
| Not demonstrated by specifically cited reasoning | 0 |
| Insufficient evidence | Unknown |

Rejected and high-uncertainty ratings are unknown. Explicitly observed failure
is distinct from unknown; it is not inferred from absent material.

A dimension receives an equal-criterion mean only when **all** its rubric
criteria have known values. Otherwise its dimension value is unknown, even if
one of its criteria was reviewed. Decimal arithmetic is rounded half-up to one
decimal place.

The initial policy retains the handoff's proposed six dimension weights:
theory 15%, practical 25%, independence 20%, methodology 15%, transfer 15%,
retention 10%. These are engineering hypotheses, not empirical norms.

Only theory and methodology have formative criteria here, so feedback coverage
is at most **30% of policy weight**. Coverage is not a probability or a claim
about competency breadth. Practical, independence, transfer and retention stay
unknown. The composite is suppressed until all dimensions can be assessed;
this guided-only implementation therefore always returns `composite=null`.
Confidence is explicitly uncalibrated. Promotion is disabled regardless of
numeric values.

For each **attempt × competency × criterion**, the most recent explicit review
wins, including a rejection. Additional proposals, repeated references and
corrections do not create extra independent samples or boost an average.
Distinct criteria can use the same evidence without counting that evidence as
several independent performances. There is no cross-attempt skill aggregation
or parent-domain promotion.

The calculator preserves exact effective judgments, reference manifests,
review/proposal references, policy/rubric hash, outcome and exclusion reason in
its inputs, plus a deterministic input hash. Historical review decisions remain
in the ledger; calculations need not copy every superseded input.

If an attempt later closes as `infrastructure_failure` or `invalid_lab`, current
values are withheld as unknown, not zero. If an effective evidence reference
changes or becomes unavailable, current values are also withheld. The original
calculation at review time remains available for audit; it is labeled historical,
not used as a current verified score.

## Persistence and boundaries

- `formative_contracts.py`: strict proposal/review contracts and schema v4.
- `formative_policy.py`: validated policy, immutable snapshot contracts and a
  pure calculator with no database, network or model calls.
- `formative.py`: scoped admissibility, binding, proposals, learner review,
  integrity checks and historical calculation snapshots.
- `runtime.py`: common registry, typed nested tool arguments, role/mode checks,
  existing budgets and auditing.
- `FormativePanel.tsx`: explicit attachment/review, source inspection, unknown
  values, superseding decisions and saved-calculation access.

Schema v4 adds rubric snapshots, attempt-rubric links, rubric proposals and
formative reviews without replacing existing data. A rubric version cannot
silently change. A bound attempt keeps its exact policy and ontology after an
update. Existing attempts are **not** silently retrofitted; attaching a rubric
is explicit and stale hashes are rejected.

Review insertion and its domain event commit atomically. Identical completed
requests replay without new rows or recalculation; conflicting request-key
reuse is rejected. A correction must explicitly name the latest review it
supersedes, so stale browser state cannot overwrite it.

Hashes detect corruption; they are not signatures against a machine
administrator. Semantic grading errors remain possible, even if all
admissibility checks pass.

## API and agent tools

Learner API, under `/api/sessions/{id}/attempts/{attempt_id}/formative`:

- `GET /` — rubric availability/binding, proposals, review summary and current
  deterministic calculation. Does not bind or accept anything.
- `POST /rubric` — request key and currently available rubric hash.
- `POST /reviews` — request key, proposal ID, accept/reject, rationale,
  superseded review reference and strict self-review acknowledgment.
- `GET /evidence/{ref}` — cited text with integrity and exact-attempt checks.
- `GET /reviews/{review_id}` — complete saved calculation, effective inputs
  and original review. Overview responses omit repeated historical inputs.

Agent tools:

- `get_assessment_rubric`: Main, Mentor and Examiner; read-only, no prior grades.
- `submit_rubric_evaluation`: Examiner only; evidence-linked proposals, not
  acceptance, scores or proficiency.

There is no public proposal POST, acceptance tool, score-write tool or exam
endpoint. No additional agent was introduced.

## Verification and remaining work

Automated tests cover deterministic arithmetic/replay, zero versus unknown,
incomplete dimensions, uncertainty, duplicate/correlated representations,
superseding reviews, immutable policies, evidence hashes, shared/private scope,
assistant-evidence rejection, forged numbers/provenance, lifecycle/role guards,
atomic rollback, migration locking/preservation and the actual registered
Examiner tool with typed nested ratings. Frontend tests check mutation contracts,
reference encoding and unknown/zero rendering.

Browser smoke tests use an isolated temporary learner database and explicitly
synthetic Examiner fixture proposals, **not live model grading**:
attach → inspect cited reasoning → self-review → verify formative arithmetic →
reload → explicitly withdraw → retain both review records. No real learner
records are seeded with these synthetic examples.

Verified on 2026-12-09:

- **245 backend tests** and **17 frontend tests** pass.
- Frontend typecheck/build and Python source/wheel builds pass; the wheel
  contains the frozen policy and lazy-loaded feedback UI.
- The browser flow above passes, including zero-versus-unknown display and
  reload recovery, with no browser console errors.
- A real database copy migrates from v3 to v4 with every existing table row
  preserved. A private, integrity-checked SQLite backup precedes the live
  upgrade; a post-restart comparison confirms the same preservation.
- The live learner database contains no synthetic rubric proposals/reviews;
  every skill's proficiency remains unknown.

Next: build an expert-reviewed rubric/reference-answer test set and measure
grading agreement and false acceptance. Add an independent review/validation
boundary before accepting proficiency evidence. Practical, independence,
transfer and retention calculations still require appropriately qualified
tasks, objective validation and isolation; independent exams remain blocked.
