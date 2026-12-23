# Conversational CTF discovery and CTFs live

## Product flow

Ask naturally: **“Hey, find me some new and interesting XSS CTFs.”**

Main can answer greetings directly and route CTF discovery to the Archivist.
The Archivist searches **https://github.com/sajjadium/ctf-archives**, examines
recent candidates and public writeup evidence, then recommends 2–4 challenges
with a reason each may be worth the learner's time. The learner picks a chat
card; NoeSIS then attempts to prepare a private local instance.

The fixed four-entry catalog is gone. Existing attempts and their frozen
historical snapshots remain readable.

## Discovery and “is this worth my time?”

Discovery uses a shallow, metadata-only Git index plus bounded raw README
reads. It does not run a repository checkout or any challenge code. Source
identity is pinned to a commit. For a request containing “new”, recent entries
are preferred.

The research service also reads public CTFtime writeup listings and available
writeup pages. It derives conservative signals:

- topic and technique terms;
- publication/archive year;
- writeup length and code-section count;
- whether a writeup was actually found;
- whether the writeup suggests multiple steps rather than a one-line dummy.

These signals are shown as **promising / worth a look / needs your judgment**,
with reasons and a link to the writeup when available. They are **not expert
review, calibrated difficulty, or proof that the challenge is good**. New
entries without a writeup are labeled unproven rather than bad.

Full writeup text is not returned to the agents, stored in recommendations, or
reused as hint context. Derived assessment metadata is stored. Agents use that
metadata to explain recommendations; they do not receive solution payloads
from the research service.

The Archivist must not claim a working host, verified exploit chain, difficulty
or educational quality without evidence. If research cannot find a writeup,
it says so.

## One-click prepare and run

The learner selects **Prepare & run** after an explicit authorization checkbox.
That consent covers:

- downloading the pinned source for the chosen challenge;
- generating a constrained Dockerfile from a known runtime template;
- a network-enabled build only when dependencies must be downloaded;
- running the generated image as an unprivileged user in an isolated container.

The service supports common **static, Node.js, Python and PHP** layouts,
including detection of common entrypoints and ports. It can unpack a single
bundled ZIP/TAR archive with traversal, symlink, file-count and size checks.

Repository `Dockerfile`, Compose files, shell commands and container options
are **not executed or trusted**. The service ignores them and writes its own
fixed Dockerfile. It does not support arbitrary archive builds.

Build progress is persisted and shown on the live card:

`queued → downloading → building → launching → ready/failed`

If a layout is unsupported, the failure is shown with a retry option. It does
not pretend that the challenge was hosted.

### Flag injection and browser bots

For supported layouts, NoeSIS uses a private generated `noesis{...}` flag:

- literal flag-shaped strings in text source are replaced with a runtime
  placeholder before the build;
- the flag is supplied only as a runtime environment variable and substituted
  into those placeholders by the fixed entrypoint;
- only its SHA-256 digest is stored for submission checks;
- the submitted flag is never sent to the AI;
- wrong guesses do not cost points.

If neither a supported placeholder nor recognizable `FLAG` / `NOESIS_FLAG`
environment access is found, preparation fails with a request for a dedicated
flag adapter. Detection is a compatibility heuristic, not proof that every
upstream flag path is reachable.

Common bot checks need two compatibility accommodations:

- offline labs may wait forever on `networkidle2`, so the builder changes that
  wait condition to `domcontentloaded`;
- browser-based profiles get enough memory (1 GiB) and a writable shm/cache.

These are lab-compatibility adaptations, not a solution or a claim that every
bot challenge works. Flag verification proves knowledge of the generated flag,
not independent mastery. Machines owners can inspect their own containers;
this is not an anti-cheating system.

## Isolation and runtime

Rootless Docker remains the preferred runtime. Rootful mode can be used only
when `NOESIS_ALLOW_ROOTFUL_LABS` permits it (the default) **and** the learner
explicitly acknowledges the trade-off in the UI. The card labels the runtime.

Every generated runtime:

- uses a local image ID or digest, never a model-provided image reference;
- runs as a numeric non-root user where supported;
- drops all capabilities, disables privilege escalation and uses seccomp;
- has bounded CPU, memory and PIDs;
- has no host filesystem mounts and no Docker socket;
- uses an `--internal` Docker network for the challenge, with no published
  external port;
- is reached through a loopback-only TCP relay in the NoeSIS process;
- receives a 30-minute lifetime with reaper and shutdown cleanup.

Dependencies may be fetched during the build. The runtime network is isolated,
but this is not a kernel-proof sandbox or a guarantee against container
exploits. A dedicated VM remains the stronger boundary for hostile code.
Dependency installation can execute untrusted package hooks. Build output and
duration are bounded, but the runtime's CPU/RAM limits are not build limits:
Docker/BuildKit work can outlive a cancelled CLI. Use a disposable VM for code
you do not trust.

Some challenges require unsupported machinery, such as a setuid root flag
helper, multiple databases/services, a custom browser installation or a
specific kernel. The builder rejects what it cannot model safely. Real
hosting was verified for a representative Node/Puppeteer XSS archive entry,
not for arbitrary archive contents.

## CTFs live UI

The chat contains three views:

- **Discover** — search or ask the agent, compare recent/XSS badges, read
  writeup-derived reasons, and prepare a challenge.
- **Live** — challenge description, preparation state, local link, private flag
  input, points, hints and source/spoiler controls.
- **History** — stopped and solved challenges with year/topic, points, hints,
  educational assessment and completion time.

The sidebar's **Lab workspace** brings active and historical runs together
across chat sessions, with literal text search, status filters, cursor
pagination, conversation reopening, and safety-stop controls. The per-chat
History tab remains scoped to its conversation. See [lab-workspace.md](lab-workspace.md).

A completed or stopped CTF remains in history. Starting another requires
stopping the current active attempt, which also prevents ambiguous hint
charges or lab ownership.

## Hints and points

Each challenge starts with **100 challenge points**. The **Short hint** button
or a message beginning with **`/hint`** explicitly requests a short Mentor hint
costing **5 points**, never a proficiency change. This hint route has no
research/delegation/shell tools and does not load ordinary conversation history.
Ordinary chat and discovery remain available while a CTF is active and do not
deduct challenge points. The normal agent is instructed to redirect help with
the active challenge to the paid hint route; this is not an anti-cheating boundary.

Hints are buffered, flag-shaped text is redacted, and at most 500 characters
are delivered. The assistance record and unique `-5` point event commit before
delivery. A failed generation is free, and replay does not charge twice.
Stopping a CTF cancels its background preparation before cleaning up its lab.

## Persistence and API

Schema v6 adds automatic build state/batch identity to the v5 archive/live
records:

- session-scoped recommendations, preserving the latest search's ranking;
- live attempts and completion timestamps (history is scoped to each chat session);
- build stage/progress/error;
- private flag digests/checks;
- append-only point events.

Under `/api/sessions/{id}/ctfs`:

- `GET /` — current recommendations plus live and historical cards.
- `POST /search` — bounded archive + public-writeup research.
- `POST /select` — candidate reference and explicit authorization/build/runtime
  acknowledgments; may schedule automatic preparation.
- `POST /{live_id}/launch` — retry preparation or a reviewed recipe.
- `POST /{live_id}/stop` — lifecycle stop/cleanup.
- `POST /{live_id}/flags` — private deterministic flag check.
- `POST /{live_id}/source` — explicitly acknowledged source attachment.

The model never supplies authoritative points, expected flags, image names,
container commands, mount points, isolation flags or proficiency.

## Verification and limits

Automated tests cover stopword/recency ranking, writeup-derived signals without
persisted writeup text, batch ordering, safe archive extraction, fixed
Dockerfile generation, offline bot compatibility, runtime command constraints,
private flags, points, lifecycle/replay, batch metadata, migration
preservation and the actual registered archive tool.

Manual integration checks on 2026-12-09 used the real archive and Docker:

- discovery found 1,863 web challenge folders at a pinned revision;
- real `free_xss` source was materialized from raw pinned files, built through
  the generated Node/Puppeteer profile, launched on an isolated network with a
  loopback relay, and its admin-bot endpoint returned success;
- the browser UI was exercised through search → prepare/build → running card →
  wrong-flag response → stop → history.

Follow-up verification on 2026-12-10 repeated the full pinned `free_xss`
download/build/launch path on isolated test data: HTTP and the real Puppeteer
admin bot both returned 200; runtime placeholder substitution, generated flag
verification, solved state, and owned-resource/staging cleanup passed.
The real learner database passed integrity/foreign-key checks at schema v6,
with backed-up attempts, artifacts and archive recommendations retained.
The Python wheel and source package include the new services and built UI;
the retired catalog pack is not in the wheel (its attribution notice remains).

No arbitrary Dockerfile/Compose support is claimed. One pinned three-service
adapter is now supported for LA CTF 2025's `cache_it_to_win_iti`; other
multi-service or privileged-helper layouts still need dedicated adapters.
Adapter details, compatibility changes, and verification are documented in
[lab-workspace.md](lab-workspace.md).
