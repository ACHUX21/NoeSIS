<div align="center">

# NoeSIS

**Guide, not solve.** A local-first cybersecurity and CTF learning companion that coaches, evaluates evidence, and sharpens human skill rather than solving challenges on your behalf.

[![License: MIT](https://img.shields.io/badge/License-MIT-blue.svg)](LICENSE)
[![Python 3.11+](https://img.shields.io/badge/Python-3.11%2B-3776AB.svg)](pyproject.toml)
[![React 19 + TypeScript](https://img.shields.io/badge/Frontend-React%2019%20%2B%20TS-61DAFB.svg)](frontend/package.json)
[![Local-First](https://img.shields.io/badge/Storage-Local--First%20SQLite-2E7D32.svg)](#architecture)

[Overview](#overview) · [Screenshots](#screenshots) · [Features](#features) · [Quickstart](#quickstart) · [Architecture](#architecture) · [Configuration](#configuration) · [API](#http-api-reference) · [Docs](#design-documentation) · [Development](#development--tests) · [License](#license)

</div>

---

## Overview

NoeSIS pairs a [PydanticAI](https://ai.pydantic.dev/) multi-agent coaching team and pluggable LLM provider layer with a clean conversational workspace, spoiler-free interactive challenge cards, instant loopback web security drills, isolated local Docker CTF labs with verified post-challenge teardown, a built-in HTTP Repeater and Source Explorer, an interactive zoomable Skill Graph & Scaled Radar, and a private SQLite learning-evidence ledger.

> [!NOTE]
> **Honest Assessment Boundary:** NoeSIS is a guided-learning workspace, **not a validated competency assessment system**. Examiner outputs are evidence-linked feedback proposals, challenge points are a game mechanic rather than proficiency, unknown skill evidence is never displayed as zero, and independent exams remain intentionally unavailable. Review local Docker trust boundaries before authorizing untrusted archive builds (rootless Docker is preferred).

---

## Screenshots

### Mission Control & Instant Loopback Drills
![NoeSIS Mission Control and Instant Loopback Drills](docs/images/mission-control.png)

### Conversational Challenge Cards & Live Workbench
![NoeSIS Chat with Spoiler-Free Interactive Challenge Cards and Live Workbench](docs/images/chat-challenge-cards.png)

### Interactive Skill Graph & Lab Ops
| Zoomable Skill Graph & Evidence Dossier | Lab Ops & Managed Instances |
| --- | --- |
| ![NoeSIS Skill Map with Interactive Skill Graph](docs/images/skill-map.png) | ![NoeSIS Lab Ops](docs/images/lab-ops.png) |

---

## Features

### Coaching & Challenge Discovery
- **Four-agent coaching team** — **Main** routes each turn across **Mentor** (Socratic guidance & methodology), **Examiner** (evidence-linked rubric feedback proposals), and **Archivist** (curated catalog, local Firecrawl web search, OpenAlex papers, and `sajjadium/ctf-archives` discovery).
- **Spoiler-free challenge cards in chat** — Asking for challenges renders interactive 2-column cards inside the conversation (event/year, topic, white-box/black-box source badge, spoiler-free premise, and inline **Launch local lab** consent) without revealing bug classes or attack paths.
- **White-box vs. black-box indicators** — Every web challenge (built-in drills and archive CTFs) indicates whether reading source code is required, not required, or unclear from metadata/writeup signals, with filter pills in chat and the Archive tab plus guidance in Source Explorer.

### Hands-On Labs & Verified Teardown
- **6 built-in instant drills (no Docker required)** — Self-contained `127.0.0.1` web security labs (`http-methods-headers`, `session-cookie-design`, `api-access-boundaries`, `parameterized-queries`, `output-context-encoding`, `outbound-url-validation`) booting in milliseconds with randomized per-instance flags.
- **Local Docker CTF harness with verified teardown** — Discover recent web challenges from `sajjadium/ctf-archives`, explicitly authorize build/launch, verify flags privately (never sent to the AI), and request bounded `/hint` nudges (`-5` game points). Solving a challenge, stopping a lab, closing/archiving a session, or shutting down the server removes containers/networks/volumes and verifies via Docker + TCP probes that apps and ports are actually down.
- **Built-in HTTP Repeater & Source Explorer** — Send bounded HTTP requests strictly to your active loopback lab, save raw exchanges directly into your Notebook, and browse spoiler-gated, redacted challenge source inline.

### Honest Evidence & Visual Skill Map
- **Zoomable Skill Graph & Scaled Radar** — Switch between a 4-tier layered **Skill Graph (DAG)** (with upstream prerequisite / downstream unlocked path tracing), a concentric **Scaled Radar** (`0 = unexplored` through `3 = learner-reviewed`), and a filterable **Cards** view—all with zoom scale controls (`−`, `%`, `+`, `Reset`, `Ctrl+Scroll`).
- **Private SQLite evidence ledger (`0600`)** — Server-owned sessions, task states, attempts, SHA-256-addressed private artifacts, assistance ledgers, frozen formative rubrics, and self-reviewed Examiner proposals stay strictly on your machine.

### Local-First Workspace & Ergonomics
- **Pluggable multi-provider LLM routing** — Built-in connectors for **Ollama Cloud / local Ollama**, **OpenAI**, **OpenRouter**, and any **OpenAI-Compatible** endpoint (LM Studio, llama.cpp, vLLM), with per-model reasoning effort controls and optional per-agent overrides (`Main`, `Mentor`, `Examiner`, `Archivist`).
- **Learner profile & local avatar** — Dedicated sidebar **Profile** button (`#/settings/profile`) with click/drag-and-drop PNG/JPEG/WebP avatar upload (client-side square resize, magic-byte validation, `0600` local storage, never injected into LLM prompts).
- **Local research pipeline & UI polish** — Optional local Firecrawl stack (`web_search`/`web_fetch`) + OpenAlex (`search_papers`), collapsible reasoning/tool pills, `Ctrl/Cmd+K` Command Palette, hash URL routing, live token/cache/quota bars, and **11 color palettes** (Tokyo Night, Catppuccin, Rosé Pine).

---

## Quickstart

**Prerequisites:** [uv](https://docs.astral.sh/uv/) and Python **3.11+**. The built frontend bundle is committed under `src/noesis/static/`, so Node.js is only required for frontend development.

### 1. Install and launch

```bash
uv sync
uv run noesis
```

Open **`http://127.0.0.1:8000`** in your browser.

### 2. Configure an LLM provider

Open **Settings → LLM Provider**, choose a provider (`Ollama Cloud`, `OpenAI`, `OpenRouter`, or `OpenAI-Compatible`), enter your API key or local base URL, click **Test connection**, refresh models, pick a default model, and save.

For local servers (no API key required on localhost):

```text
http://localhost:11434        # local Ollama
http://localhost:1234/v1      # LM Studio / llama.cpp / vLLM
```

Or seed first-run settings from environment variables when no `config.json` exists yet (see [`.env.example`](.env.example)):

```bash
NOESIS_PROVIDER=ollama NOESIS_API_KEY=... NOESIS_MODEL=gpt-oss:120b uv run noesis
```

### 3. Optional: Local Firecrawl stack (for `web_search` / `web_fetch`)

```bash
infra/firecrawl/scripts/up.sh
infra/firecrawl/scripts/smoke.sh
```

Binds locally at `http://127.0.0.1:3002` (see [`infra/firecrawl/README.md`](infra/firecrawl/README.md)). `search_papers` (OpenAlex) and `ctf_archive_search` work without Firecrawl.

---

## Architecture

```text
                 ┌──────────────┐
                 │  MAIN AGENT  │  routes each turn & delegates
                 └──────┬───────┘
        ┌───────────────┼───────────────┐
   ┌────▼────┐     ┌────▼─────┐    ┌────▼──────┐
   │ MENTOR  │     │ EXAMINER │    │ ARCHIVIST │
   │ teaches │     │ evaluates│    │ discovery │
   └─────────┘     └──────────┘    └───────────┘
```

### Repository Layout

```text
NoeSIS/
├── src/noesis/
│   ├── web.py                 # FastAPI app, SSE chat stream, and API routes
│   ├── memory.py              # Private SQLite store, task/session state, event log
│   ├── runtime.py             # Policy-checked, session-scoped tool executor
│   ├── profile.py             # Learner profile & local raster avatar store (0600)
│   ├── agents/                # Main, Mentor, Examiner, and Archivist agents
│   ├── providers/             # Ollama, OpenAI, OpenRouter, and OpenAI-Compatible connectors
│   ├── research/              # Local Firecrawl client, OpenAlex papers, web cache
│   ├── builtin_labs.py        # 6 instant loopback web drills (no Docker)
│   ├── archive.py / ctf_research.py  # Archive index, source-policy & writeup signals
│   ├── labs.py / live_ctfs.py / ai_lab_*.py  # Docker runners & verified teardown harness
│   ├── evidence.py / artifacts.py / formative.py / skill_workspace.py
│   └── static/                # Pre-built production SPA bundle
├── frontend/                  # React 19 + TypeScript + Tailwind CSS v4 + Vite 8 SPA
├── infra/firecrawl/           # Optional local Firecrawl Docker Compose setup
├── docs/                      # Architecture notes, policy specs, and README screenshots
└── tests/                     # Offline pytest suite (harness, API, evidence, agents)
```

### Adding an LLM Provider

Registered providers live in [`src/noesis/providers/__init__.py`](src/noesis/providers/__init__.py). Implement the `Provider` interface (`list_models`, `build_model`, optional `balance`/`validate`) and register it—settings, model pickers, and reasoning-effort controls adapt automatically from `ModelInfo`.

---

## Configuration

| Variable | Default | Purpose |
| --- | --- | --- |
| `NOESIS_HOST` | `127.0.0.1` | HTTP server bind host |
| `NOESIS_PORT` | `8000` | HTTP server bind port |
| `NOESIS_DATA_DIR` | `$XDG_CONFIG_HOME/noesis` | Local directory for `config.json`, `models.json`, `profile.json`, `avatar.*`, cache, and SQLite DB |
| `NOESIS_PROVIDER` | `ollama` | First-run provider ID (`ollama`, `openai`, `openrouter`, `openai_compat`) |
| `NOESIS_API_KEY` | — | First-run provider API key (stored `0600`, never sent to the browser) |
| `NOESIS_BASE_URL` | — | First-run provider base URL |
| `NOESIS_MODEL` | — | First-run default model ID |
| `NOESIS_FIRECRAWL_URL` | `http://127.0.0.1:3002` | Local Firecrawl API endpoint |
| `NOESIS_FIRECRAWL_API_KEY` | — | Optional Firecrawl API key |
| `NOESIS_FIRECRAWL_TIMEOUT` | `90` | Firecrawl request timeout in seconds |
| `NOESIS_OPENALEX_MAILTO` | — | Politeness contact email for OpenAlex requests |
| `NOESIS_FETCH_ALLOWLIST` | — | Optional comma-separated domain allowlist for `web_fetch` |
| `NOESIS_ALLOW_ROOTFUL_LABS` | `true` | Allow rootful Docker fallback (with explicit user consent); set `false` to require rootless Docker |
| `NOESIS_RUN_TIMEOUT` | `180` | Max seconds for a full multi-agent turn |
| `NOESIS_REQUEST_LIMIT` | `24` | Shared model-request cap per turn |
| `NOESIS_TOOL_CALL_LIMIT` | `24` | Shared tool-call cap per turn |
| `NOESIS_INPUT_TOKEN_LIMIT` | `200000` | Shared input-token budget per turn |
| `NOESIS_OUTPUT_TOKEN_LIMIT` | `48000` | Shared output-token budget per turn |

All secrets, learner databases, and uploaded avatars are stored locally with `0600` permissions inside `NOESIS_DATA_DIR`—never inside the repository.

---

## HTTP API Reference

| Group | Endpoints |
| --- | --- |
| **Health, Settings & Profile** | `GET /health`, `GET /api/health`, `GET/PUT /api/settings`, `GET/PUT /api/profile`, `GET/PUT/DELETE /api/profile/avatar`, `GET /api/usage`, `GET /api/providers/{id}/models`, `POST /api/providers/{id}/test` |
| **Sessions & Streaming Chat** | `POST/GET /api/sessions`, `GET /api/sessions/{id}`, `POST /api/sessions/{id}/transition`, `POST /api/sessions/{id}/archive`, `GET /api/sessions/{id}/events`, `GET /api/tasks/{id}`, `POST /api/tasks/{id}/cancel`, `POST /api/chat` *(SSE: `task`, `meta`, `delta`, `tool_call`, `tool_result`, `agents`, `challenges`, `usage`, `done`, `error`)* |
| **Instant Drills & Live CTFs** | `GET /api/drills`, `POST /api/sessions/{id}/drills/launch`, `GET /api/labs`, `GET /api/sessions/{id}/ctfs`, `POST /api/sessions/{id}/ctfs/search`, `POST /api/sessions/{id}/ctfs/select`, `POST /api/sessions/{id}/ctfs/{live_id}/launch`, `POST /api/sessions/{id}/ctfs/{live_id}/stop`, `POST /api/sessions/{id}/ctfs/{live_id}/flags`, `POST /api/sessions/{id}/ctfs/{live_id}/probe`, `POST /api/sessions/{id}/ctfs/{live_id}/source`, `POST /api/sessions/{id}/ctfs/{live_id}/source/preview` |
| **Skills, Evidence & Rubrics** | `GET /api/skills`, `GET /api/skills/profile`, `GET /api/skills/overview`, `GET /api/artifacts/integrity`, `GET /api/sessions/{id}/learning`, `POST /api/sessions/{id}/attempts`, `POST /api/sessions/{id}/attempts/{attempt}/close`, `POST /api/sessions/{id}/attempts/{attempt}/artifacts`, `POST /api/sessions/{id}/attempts/{attempt}/exposures`, `GET /api/sessions/{id}/artifacts/{artifact}`, `GET /api/sessions/{id}/attempts/{attempt}/formative`, `POST .../formative/rubric`, `POST .../formative/reviews` |

API mutation bodies are capped at **512 KiB** before parsing.

---

## Design Documentation

| Document | Topic |
| --- | --- |
| [docs/foundation.md](docs/foundation.md) | Trust boundaries, server-owned sessions, and architectural invariants |
| [docs/live-ctfs.md](docs/live-ctfs.md) | Local Docker CTF execution, consent gates, and teardown verification |
| [docs/lab-workspace.md](docs/lab-workspace.md) | Lab Ops console, loopback HTTP Repeater, and Source Explorer |
| [docs/ctf-catalog.md](docs/ctf-catalog.md) | Curated catalog, archive discovery, and writeup/source metadata |
| [docs/learning-evidence.md](docs/learning-evidence.md) | Evidence ledger, content-addressed artifacts, and honesty guarantees |
| [docs/formative-feedback.md](docs/formative-feedback.md) | Frozen rubrics, Examiner proposals, and learner self-review workflow |
| [docs/skills-workspace.md](docs/skills-workspace.md) | Web competency ontology, coverage visualization, and evidence gaps |

---

## Development & Tests

**Frontend** (requires Node.js **20.19+**):

```bash
cd frontend
npm install
npm run dev          # Vite dev server proxying /api to http://127.0.0.1:8000
npm test             # Unit & session-state boundary tests
npm run build        # TypeScript check + production bundle into src/noesis/static/
```

**Backend** (offline suite, including teardown-verification harness tests):

```bash
uv run pytest
```

---

## License

Released under the [MIT License](LICENSE).
