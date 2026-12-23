# Milestone: curated CTF catalog and guided selection

> Historical milestone, retired at the learner's request. The fixed catalog UI,
> tools and production metadata pack are removed. Existing attempt snapshots
> remain readable. See [archive discovery and live CTFs](live-ctfs.md) for the
> replacement workflow and its hosting limits.

## Completed scope

**Learning record → Choose from CTF catalog** provides search, competency,
estimated-difficulty and metadata-review filters. The initial pack contains
four OWASP Juice Shop challenges: Admin Section, View Basket, DOM XSS and
Login Admin.

Selecting an entry shows its original NoeSIS educational summary, learning
objectives, prerequisites, estimated difficulty, conservative family, source
commit, licensing and review limitations. Starting an attempt binds these
fields on the server, then uses the existing artifact/assistance/exposure and
reflection workflow. Manual tracking remains available as a separate option.

This is a focused metadata pack, **not a working general-purpose archive
adapter or a provisioned lab collection**. No challenge implementation,
payload, flag, solver or reference solution is bundled. No challenge code is
downloaded or executed by application catalog operations.

## Source review and limits

Source: <https://github.com/juice-shop/juice-shop>

- Pinned revision: `bbcf269708853b5b0456566e66f812e9104117cc`.
- `package.json` at that revision reports version `20.5.0`.
- Reviewed upstream metadata: `data/static/challenges.yml`, SHA-256
  `09e98ee2b10d10cc7ec3e749c4e251928f935db51dd6fc9e94fe40f8ce012c92`.
- Reviewed MIT license: `LICENSE`, SHA-256
  `fa4ca6d61009e537c953f1c0b8455dd66d69f810888546c48db8ea05f0713093`.
- Review date: 2026-12-07. Method: **AI-assisted developer source inspection**,
  not an independent human qualification or an executed lab test.
- Upstream titles, identifiers, categories and difficulty metadata were
  inspected; the catalog's descriptions/objectives are original educational
  summaries, not copies of upstream hints.
- Attribution and the MIT notice are bundled in
  `src/noesis/catalog/NOTICE-juice-shop.txt`, including in the Python wheel.

The official project documentation warns that its public demo is not for
learners' hacking attempts. The catalog therefore does not link to it as a
target and requires the learner to confirm an already-authorized lab.

**Reviewed metadata does not imply:** safe archived code, valid rehosting,
working dependencies, verified isolation, a running lab, validated completion,
calibrated difficulty, or independent assessment suitability. All entries
remain `qualification=not_qualified`. The pinned revision is a **catalog source
reference**; the version running in a learner's lab is unverified.

## Architectural boundaries

- `challenges.py` validates a bounded, source-controlled metadata pack. It
  normalizes public projections and applies deterministic filters without
  network requests or LLM ranking.
- `catalog_contracts.py` defines learner selection/inspection contracts and
  the non-destructive schema-v3 migration.
- `catalog_service.py` stores immutable snapshots, checks role/session state,
  derives canonical identities, tracks explicit material availability, and
  atomically binds selected metadata to existing attempts.
- `evidence.py` shares the same transaction and attempt state machine for
  manual and catalog-guided attempts. It preserves prior context archiving,
  privacy controls, guidance recording and unvalidated outcomes.
- Main and Archivist receive read-only `ctf_catalog_search` and `ctf_inspect`
  tools. They cannot import, select, deploy, qualify or score a challenge.
  These tools return public metadata, not private learner history.
- The frontend renders text, validated pinned HTTPS references and learner
  controls; it cannot supply authoritative skills, family, objectives, source
  revision, qualification, or scores.

The schema rejects execution/deployment fields and unknown source references.
Repository URLs must be canonical public HTTPS GitHub URLs, source revisions
must be full commit hashes, and source paths must be relative/traversal-free.
These checks constrain metadata; they are not a sandbox for repository code.

No reorganization, extra agent, distributed database or orchestration framework
was introduced. This small catalog stays source-controlled; immutable selected
snapshots live in the existing learner database. A shared system catalog/import
database is deferred until real multi-source acquisition justifies it.

## Identity, history and replay

Each catalog entry has a stable ID, an entry version, a SHA-256 definition
revision, a pinned upstream source and a conservative family. Any definition or
review change requires a new entry version. Existing entry versions cannot be
silently overwritten. Upstream identities and families cannot be silently
reassigned; future reclassification needs explicit alias/history handling.

Only entries currently reviewed for guided metadata use, with reviewed
licensing and an available versioned competency ontology, can start a new
attempt. Stale revision hashes, withdrawn entries and unknown mappings are
rejected. Clients send references and acknowledgments, not copies of catalog
fields. The `catalog:` identity namespace is reserved from manual submissions.

The source revision, family, competency version and objectives remain frozen on
the attempt after a catalog update or withdrawal. Snapshots are checked for
storage corruption; hashes are not administrator-proof signatures.

Assignment, its snapshot reference and corresponding domain events commit in
one learner-database transaction. Conflicting request-key reuse is rejected;
identical completed selections return the original record without creating a
new attempt. A historical replay does not revive permission to start a new
withdrawn or stale entry.

Schema v2 migrates to v3 without replacing prior attempts, artifacts, messages,
goals, evaluations or events. The existing runtime lease prevents migration
underneath an active old worker. Back up and stop the app before upgrading.

## Exposure and material access

Catalog list views and read-only agent recommendations are not proof that a
challenge is unseen. Absence of recorded history remains **unknown**.

Explicit UI description inspections are recorded before returning detailed
metadata. Source access requires acknowledgment that repositories/metadata may
contain solutions. The app records `potential_solution_exposure` before making
a source link available, then requires a separate ordinary link click. It does
not fetch the source, verify human receipt, or falsely record that a solution
was actually read.

Warnings combine prior attempts and positive exposure for the same challenge
or conservatively grouped family, across versions and sessions. A learner's
new “no known exposure” statement cannot erase that history. Inspecting a
description itself creates metadata-exposure history; this is distinct from
solution or writeup exposure.

The attempt preserves its prior-exposure snapshot at start. Its displayed
**current** catalog history can subsequently include this attempt and later
disclosures. Agent context gets these objective exposure facts without private
learner notes or subjective historical grades.

The catalog cannot observe arbitrary external browsing, copied links, renamed
manual challenges or outside assistance. Family groupings and difficulty are
estimates, not calibrated transfer-test equivalence. Every attempt still has
`independent_evidence=false` and `proficiency=null`.

## API

- `GET /api/challenges?query=&skill_id=&difficulty=&review_status=&limit=`
- `GET /api/challenges/{entry_id}` — public metadata, no remote fetch/mutation.
- `POST /api/sessions/{id}/catalog/inspect` — request key, entry ID, revision
  hash, `view_description` / `open_source`, and explicit spoiler acknowledgment
  for source access.
- `POST /api/sessions/{id}/catalog/attempts` — request key, entry ID, revision
  hash, prior-exposure statement, authorization and linked-only acknowledgment.

All mutations use runtime-installed learner identities, not model-supplied
roles. Existing session pause/running/completion restrictions and body limits
continue to apply.

## Verification and known limitations

Offline tests cover source/schema validation, filters, blocked review/license
states, scope/role checks, client-forgery rejection, immutable binding, stale
selections, idempotency, source-exposure acknowledgment, family/history
warnings, snapshot updates/withdrawals/corruption, atomic rollback, schema-v2
preservation and actual registered agent tools. Catalog tests prohibit new
upstream HTTP clients. Frontend tests cover safe URLs, request keys, search
encoding, reference-only selection and no automatic external fetch.

Browser smoke testing uses a separate temporary data root and no model calls:
create session → search → inspect → acknowledge source exposure → select a
guided attempt → reload → recover pinned identity and objectives.

Verified on 2026-12-07:

- **198 backend tests** and **14 frontend tests** pass.
- Frontend typecheck/build and Python source/wheel builds pass; the wheel
  includes catalog metadata, attribution/license notice and built UI.
- Browser selection, source gating, exposure warnings and reload recovery pass,
  with no browser console errors.
- A copy of the real schema-v2 learner database migrates with every existing
  table row preserved. The live upgrade was preceded by a private, integrity-
  checked SQLite backup, and its preexisting rows were compared after restart.

This does not verify lab deployment/isolation, objective checks, live grading,
all archive licenses or compatibility with arbitrary historical challenges.

## Next milestone

The follow-on [formative feedback milestone](formative-feedback.md) adds
provisional rubric criteria, explicit learner self-review and deterministic
guided-feedback calculations. This is not accepted proficiency evidence.
Practical validation and independent exams remain blocked until independent
review, a qualified lab lifecycle and isolation tests exist.
