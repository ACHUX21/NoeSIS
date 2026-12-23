# Lab workspace and pinned multi-service hosting

## Daily workflow

The sidebar's **Lab workspace** is a single-learner view across all conversations:

- active, solved and stopped counts, plus instances that may need cleanup;
- title, archive path and learning-goal search (literal text, not SQL patterns);
- All / Active / History filters and stable cursor pagination;
- reopen the originating conversation, including older chats not cached locally;
- open only a validated loopback lab link;
- stop a lab while keeping its learning history, even if its chat is paused;
- recover a solved instance whose automatic cleanup failed.

Correct flag checks remain successful even if Docker cleanup temporarily
fails. The response explicitly reports `cleanup_pending`; the workspace keeps
the solved run visible with a stop control. It never converts a cleanup fault
into a wrong answer or a proficiency penalty.

Retrying or manually launching a lab now requires a visible execution-consent
checkbox. Normal conversation and discovery still do not deduct challenge
points; explicit `/hint` requests cost five.

The workspace reads the same SQLite records as chat. **No schema migration or
duplicate learner store is required**. Recommendations remain frozen snapshots;
old records do not have to be rewritten to show the current adapter topology.

## Real multi-service adapter

Supported source:

- Repository: `https://github.com/sajjadium/ctf-archives`
- Path: `ctfs/LA/2025/web/cache_it_to_win_iti`
- Commit: `6267f61925fb631caf2d51ed7b3d614a39ec1561`
- Adapter: `lactf-2025-cache-it-v1`

This is the upstream Flask/cache/database challenge, not a replacement dummy
exercise. It creates a private three-service topology:

| Component | Role | RAM / PID bounds | Exposure |
|---|---|---|---|
| Web | Original Flask application | 384 MiB / 128 | Host-loopback relay only |
| Redis | Cache | 128 MiB / 64 | Internal network only |
| MariaDB | Database | 512 MiB / 128 | Internal network only |

Every component runs as UID/GID `10000:10000`, with a read-only root filesystem,
dropped capabilities, no-new-privileges, seccomp, bounded CPU, no restart policy
and no container logs. Database/cache directories are bounded tmpfs mounts.
There are no bind mounts, named volumes, anonymous persistent volumes, Docker
socket mounts or published container ports. Only the web service receives the
generated flag. The database gets a random per-instance password that is never
saved in learner records or returned to the browser.

Redis PING and MariaDB's initialization/connectivity checks must pass before
the web relay is exposed. The whole topology is checked for owned labels,
running containers and tmpfs-only data mounts. HTTP readiness is then checked
before the live card becomes ready.

The topology badge says **Startup checks passed**, not continuously monitored.
Three services describe architecture, not calibrated difficulty or quality.

### What is trusted and what changed

The adapter is application-owned Python code with a closed topology, not
archive-supplied runtime configuration. It verifies SHA-256 hashes for all five
reviewed source files before building. Different revisions, modified files,
extra files, symlinks and unsupported topology options fail closed.

The upstream Dockerfile and Compose file are checked for identity but **never
executed or imported**. Only the known app, requirements and initialization SQL
are copied into fixed build contexts.

Compatibility changes are explicit:

- generated Python 3.12, Redis 7.4 and MariaDB 11.4 image templates;
- a non-root database account scoped to the challenge database, instead of the
  upstream root account;
- bounded ephemeral data instead of persistent volumes;
- no automatic restart or host source bind mount;
- only local web access, with private dependencies.

This is a runtime/flag-path adapter review, not a licensing approval, formal
security audit, calibrated difficulty rating or guarantee of exploit parity.
The original dependencies are installed from the reviewed requirements file;
their transitive versions and base tags are not fully reproducible lockfiles.
Final runtime images are pinned to local content IDs.

Build-time package hooks remain untrusted and may need network access. CPU/RAM
bounds above are runtime bounds, not guarantees for Docker/BuildKit builds.
Use a disposable VM for hostile archives.

### Cleanup and restart recovery

All resources carry the exact generated `noesis.live` label. Stopping removes
the web relay, all three owned container names, their network and generated
images. No Docker prune is used. Names derive from the live-run ID, so startup
and shutdown reconciliation can clean up even when the in-memory plan was lost.
Cancellation and partially started dependencies use the same cleanup path.

## API

- `GET /api/labs?status=all|active|history&q=literal-text&limit=20&before=row-cursor`
  returns public cards with originating session IDs/goals, counts, runtime
  socket availability and a next-page cursor. Page size is capped at 50.
- Existing scoped `/api/sessions/{id}/ctfs/{live_id}/stop` performs safety stops.
- `GET /health` returns a cheap database-backed liveness response without
  settings, credentials or host paths. It is not an LLM/Docker readiness probe.

## Verification

On 2026-12-11 the real pinned archive was downloaded and built into three
containers on disposable learner data. Verified:

- all three non-root/read-only containers and tmpfs-only data mounts;
- private Docker network and no published container ports;
- real Flask → MariaDB account creation;
- real Redis cache MISS then HIT for the same request;
- runtime flag delivery and private flag verification using an **admin test
  fixture**, not an automated challenge exploit;
- three-service shutdown and staging cleanup.

The browser was also exercised against isolated test data through authorization
→ actual three-service prepare/build → running topology → wrong flag (no point
deduction) → global workspace → history/search/empty states → resume the correct
conversation → pause → safety-stop from the workspace. Both run histories were
retained and the final managed-instance count was zero.

To repeat the real source/container test explicitly:

```bash
uv run python tests/integration/check_multiservice_lab.py --allow-untrusted-build --allow-rootful
```

Omit `--allow-rootful` when using rootless Docker. This opt-in test creates
disposable learner data, requires explicit build consent and verifies that its
owned containers, network and images are actually removed. It is not part of
the default offline unit suite.

Unit/API tests cover source/hash rejection, fixed build contexts, dependency
isolation, partial-start cancellation, restart-safe ownership cleanup,
cross-session history, literal search, stable pagination, input validation,
secret exclusion and successful flag checks during cleanup failures.

Independent proficiency assessment remains unavailable. This milestone makes
guided practice more usable; it does not certify production-grade containment.
