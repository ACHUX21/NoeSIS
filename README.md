# NoeSIS

> **Guide, not solve.** A local-first cybersecurity and CTF learning companion that evaluates, coaches, and sharpens human skills rather than solving challenges on your behalf.

NoeSIS pairs a [PydanticAI](https://ai.pydantic.dev/) multi-agent coaching team and pluggable LLM provider layer with a clean conversational chat interface, spoiler-free interactive challenge cards, instant loopback web security drills, isolated local Docker CTF labs with verified post-challenge teardown, a built-in HTTP Repeater and Source Explorer, and a private SQLite learning-evidence ledger.

---

## Screenshots

### Mission Control & Instant Practice Labs
![NoeSIS Mission Control and Instant Loopback Drills](docs/images/mission-control.png)

### Conversational Challenge Cards & Live Workbench
![NoeSIS Chat with Spoiler-Free Interactive Challenge Cards and Live Workbench](docs/images/chat-challenge-cards.png)

### Skill Map & Lab Ops
| Skill Map & Evidence Coverage | Lab Ops & Managed Instances |
| --- | --- |
| ![NoeSIS Skill Map](docs/images/skill-map.png) | ![NoeSIS Lab Ops](docs/images/lab-ops.png) |

---

## Key Features

- **Four-agent coaching team** — **Main** routes each turn across **Mentor** (Socratic hints & methodology), **Examiner** (evidence-linked rubric feedback proposals), and **Archivist** (curated catalog, local Firecrawl web research, OpenAlex papers, and `sajjadium/ctf-archives` discovery).
- **Interactive, spoiler-free challenge cards in chat** — Asking for CTF challenges renders clean 2-column interactive cards directly inside the conversation (event/year, topic, white-box/black-box source badge, spoiler-free premise, and inline **Launch local lab** authorization) without wall-of-text paragraphs or leaking bug classes/attack surfaces.
- **White-box vs. black-box source indicators** — Every web challenge (built-in drills and archive CTFs) reports whether inspecting source code is required, not required, or unclear from metadata/writeup signals, with filter pills in chat and the Archive tab plus contextual guidance in Source Explorer.
- **Built-in instant practice labs (no Docker required)** — 6 self-contained loopback (`127.0.0.1`) web security drills (`http-methods-headers`, `session-cookie-design`, `api-access-boundaries`, `parameterized-queries`, `output-context-encoding`, `outbound-url-validation`) that boot in milliseconds with randomized per-instance flags.
- **Local Docker CTF labs & verified teardown harness** — Discover recent web challenges from `sajjadium/ctf-archives`, explicitly authorize local Docker preparation/launch, submit flags privately (never sent to the AI), and request bounded `/hint` nudges (`-5` game points, not proficiency). Solving a challenge, stopping a lab, completing/archiving a session, or shutting down the server tears down containers/networks/volumes and verifies via Docker + TCP probe that both containers and local app ports are actually down.
- **Built-in HTTP Repeater & Source Explorer** — Send bounded HTTP requests strictly to your active loopback lab, inspect raw headers/bodies, save exchanges directly into your Notebook, and inspect spoiler-gated, redacted source files inline.
- **Multi-provider LLM engine & per-agent routing** — Built-in connectors for **Ollama Cloud / local Ollama**, **OpenAI**, **OpenRouter**, and any **OpenAI-Compatible** endpoint (LM Studio, llama.cpp, vLLM, etc.), with per-model reasoning effort controls and optional per-agent model overrides (`Main`, `Mentor`, `Examiner`, `Archivist`).
- **Local research pipeline** — Archivist searches and reads external documentation through a locally hosted Firecrawl Docker Compose stack and searches academic papers via OpenAlex, treating fetched text as untrusted data and caching results under the NoeSIS data directory.
- **Server-owned sessions & evidence workspace** — Conversations, task states, attempts, SHA-256-addressed private artifacts, assistance ledgers, frozen formative rubrics, and self-reviewed Examiner proposals live in a private SQLite database (`0600`). **Skill Map** shows observable coverage and explicit evidence gaps—unknown is never shown as zero, and neither AI proposals nor game points award proficiency.
- **Modern UI & ergonomics** — Collapsible reasoning/tool activity pills, `Ctrl/Cmd+K` Command Palette, hash URL routing (`#/chat/:id`, `#/skills`, `#/labs`, `#/settings`), server-side session archiving, live token/cache/quota bars, and **11 color palettes** (Tokyo Night, Catppuccin, Rosé Pine) with theme-aware brand icons.

> [!NOTE]
> NoeSIS is a guided-learning foundation, **not a validated competency assessment system**. Examiner evaluations are evidence-linked proposals, challenge points are a game mechanic rather than proficiency, and independent exams remain intentionally unavailable. Review local Docker trust boundaries before authorizing untrusted archive challenge builds (rootless Docker is preferred). See [docs/live-ctfs.md](docs/live-ctfs.md), [docs/learning-evidence.md](docs/learning-evidence.md), and [docs/formative-feedback.md](docs/formative-feedback.md).

---

## Quickstart

Requires [uv](https://docs.astral.sh/uv/) (Python 3.11+). The built frontend is included under `src/noesis/static/`, so Node.js is only needed for frontend development.

```bash
uv sync
uv run noesis            # open http://127.0.0.1:8000
```

Open **Settings → LLM Provider**, choose a provider (`Ollama Cloud`, `OpenAI`, `OpenRouter`, or `OpenAI-Compatible`), configure your API key or local base URL, click **Test connection**, refresh models, pick a default model, and save.

### Local Ollama or Custom OpenAI-Compatible Endpoint

Point **Base URL** in **Settings → LLM Provider** at your local server (no API key required on localhost):

```text
http://localhost:11434        # local Ollama
http://localhost:1234/v1      # LM Studio / llama.cpp / vLLM
```

### Local Firecrawl Stack (Optional — for `web_search` / `web_fetch`)

```bash
infra/firecrawl/scripts/up.sh
infra/firecrawl/scripts/smoke.sh
```

Binds locally at `http://127.0.0.1:3002`; see [`infra/firecrawl/README.md`](infra/firecrawl/README.md). `search_papers` (OpenAlex) and `ctf_archive_search` do not require Firecrawl.

### Optional Headless First-Run Seeding

If no `config.json` exists yet, NoeSIS seeds initial LLM settings from environment variables (see `.env.example`):

```bash
NOESIS_PROVIDER=ollama NOESIS_API_KEY=... NOESIS_MODEL=gpt-oss:120b uv run noesis
```

---

## Configuration

| Variable | Default | Description |
| --- | --- | --- |
| `NOESIS_HOST` | `127.0.0.1` | Bind host |
| `NOESIS_PORT` | `8000` | Bind port |
| `NOESIS_DATA_DIR` | `$XDG_CONFIG_HOME/noesis` | Root directory for `config.json`, `models.json`, `profile.json`, cache, and SQLite learner DB |
| `NOESIS_PROVIDER` | `ollama` | First-run provider ID (`ollama`, `openai`, `openrouter`, `openai_compat`) |
| `NOESIS_API_KEY` | — | First-run provider API key (never exposed to the browser) |
| `NOESIS_BASE_URL` | — | First-run provider base URL |
| `NOESIS_MODEL` | — | First-run default model ID |
| `NOESIS_FIRECRAWL_URL` | `http://127.0.0.1:3002` | Local Firecrawl API endpoint |
| `NOESIS_FIRECRAWL_API_KEY` | — | Optional Firecrawl API key |
| `NOESIS_FIRECRAWL_TIMEOUT` | `90` | Firecrawl request timeout (seconds) |
| `NOESIS_OPENALEX_MAILTO` | — | Politeness contact email for OpenAlex |
| `NOESIS_FETCH_ALLOWLIST` | — | Optional comma-separated domain allowlist for `web_fetch` |
| `NOESIS_ALLOW_ROOTFUL_LABS` | `true` | Allow rootful Docker fallback (with explicit consent); set `false` to require rootless Docker |
| `NOESIS_RUN_TIMEOUT` | `180` | Maximum seconds for a full agent team turn |
| `NOESIS_REQUEST_LIMIT` | `24` | Shared model-request limit per turn |
| `NOESIS_TOOL_CALL_LIMIT` | `24` | Shared tool-call limit per turn |
| `NOESIS_INPUT_TOKEN_LIMIT` | `200000` | Shared input-token budget per turn |
| `NOESIS_OUTPUT_TOKEN_LIMIT` | `48000` | Shared output-token budget per turn |

Secrets and learner databases are stored with `0600` permissions in the NoeSIS data directory (never in the repository).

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

- **Backend (`src/noesis/`)**: FastAPI server (`web.py`), SQLite persistence & event log (`memory.py`), scoped policy-checked tool executor (`runtime.py`), four-agent team (`agents/`), pluggable LLM connectors (`providers/ollama.py`, `providers/openai_compat.py`), research pipeline (`research/`), instant loopback drills (`builtin_labs.py`), archive discovery & writeup signals (`archive.py`, `ctf_research.py`), Docker lab runners & verified teardown (`labs.py`, `auto_labs.py`, `ai_lab_planner.py`, `ai_lab_runner.py`, `lab_adapters.py`, `live_ctfs.py`), and evidence/formative/skills engines (`evidence.py`, `artifacts.py`, `formative.py`, `skill_workspace.py`).
- **Frontend (`frontend/`)**: React 19 + TypeScript + Tailwind CSS v4 + Vite 8 SPA (`App.tsx`, `ChatView.tsx`, `MessageBubble.tsx`, `ChatChallengeCards.tsx`, `WorkbenchDock.tsx`, `LiveCtfPanel.tsx`, `LabWorkspace.tsx`, `SkillWorkspace.tsx`, `FormativePanel.tsx`, `SettingsView.tsx`, `CommandPalette.tsx`, and `workbench/` tools).

### Adding a Provider

Registered providers live in `src/noesis/providers/__init__.py` (`ollama`, `openai`, `openrouter`, `openai_compat`). Adding another provider requires implementing `Provider` (`list_models`, `build_model`, optional `balance`/`validate`) and registering it—settings, model pickers, and reasoning-effort controls adapt automatically from `ModelInfo`.

---

## HTTP API Overview

- **Health & Config:** `GET /health`, `GET /api/health`, `GET/PUT /api/settings`, `GET/PUT /api/profile`, `GET /api/usage`, `GET /api/providers/{id}/models`, `POST /api/providers/{id}/test`
- **Sessions & Chat:** `POST/GET /api/sessions`, `GET /api/sessions/{id}` (includes `task_challenges`), `POST /api/sessions/{id}/transition`, `POST /api/sessions/{id}/archive`, `GET /api/sessions/{id}/events`, `GET /api/tasks/{id}`, `POST /api/tasks/{id}/cancel`, `POST /api/chat` (SSE stream: `task`, `meta`, `delta`, `tool_call`, `tool_result`, `agents`, `challenges`, `usage`, `done`, `error`)
- **Drills & Live CTFs:** `GET /api/drills`, `POST /api/sessions/{id}/drills/launch`, `GET /api/labs`, `GET /api/sessions/{id}/ctfs`, `POST /api/sessions/{id}/ctfs/search`, `POST /api/sessions/{id}/ctfs/select`, `POST /api/sessions/{id}/ctfs/{live_id}/launch`, `POST /api/sessions/{id}/ctfs/{live_id}/stop`, `POST /api/sessions/{id}/ctfs/{live_id}/flags`, `POST /api/sessions/{id}/ctfs/{live_id}/probe`, `POST /api/sessions/{id}/ctfs/{live_id}/source`, `POST /api/sessions/{id}/ctfs/{live_id}/source/preview`
- **Learning Evidence, Rubrics & Skills:** `GET /api/skills`, `GET /api/skills/profile`, `GET /api/skills/overview`, `GET /api/artifacts/integrity`, `GET /api/sessions/{id}/learning`, `POST /api/sessions/{id}/attempts`, `POST /api/sessions/{id}/attempts/{attempt}/close`, `POST /api/sessions/{id}/attempts/{attempt}/artifacts`, `POST /api/sessions/{id}/attempts/{attempt}/exposures`, `GET /api/sessions/{id}/artifacts/{artifact}`, `GET /api/sessions/{id}/attempts/{attempt}/formative`, `POST .../formative/rubric`, `POST .../formative/reviews`

API mutation bodies are bounded to 512 KiB before JSON parsing.

---

## Development & Tests

Frontend development requires Node.js 20.19+:

```bash
cd frontend
npm install
npm run dev          # proxies /api to http://127.0.0.1:8000
npm test             # unit & session-state boundary tests
npm run build        # type-check + build into src/noesis/static/
```

Backend offline tests (including foundation & teardown-verification harness):

```bash
uv run pytest
```
