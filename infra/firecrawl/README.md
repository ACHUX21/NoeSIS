# Local Firecrawl

NoeSIS uses a locally hosted [Firecrawl](https://github.com/firecrawl/firecrawl)
Docker Compose stack for the Archivist's `web_search` and `web_fetch` tools.

Firecrawl Local (the single binary) is **not** used because it proxies `/search`
to Firecrawl Cloud. The Compose stack serves `/v2/search` and `/v2/scrape`
locally.

## Requirements

- Docker Engine + Compose v2+
- Port `3002` available
- Enough Docker memory for the API and Playwright services

This host currently has 16 CPU cores and ~15 GiB RAM. The default Compose
limits reserve up to 12 GiB across the API and Playwright, so the override in
this directory lowers them for local development.

## Start

```bash
infra/firecrawl/scripts/up.sh
```

The script:

1. Clones Firecrawl `v2.11.162` into `.firecrawl/`.
2. Generates `.firecrawl/.env` with a random PostgreSQL password.
3. Applies `docker-compose.override.yaml`.
4. Pulls the prebuilt Firecrawl images and starts the stack.
5. Waits for `http://127.0.0.1:3002/v0/health/readiness`.

The API is bound to localhost only.

If you prefer to build the pinned source instead of using prebuilt images:

```bash
FIRECRAWL_BUILD=1 infra/firecrawl/scripts/up.sh
```

Use `FIRECRAWL_SKIP_PULL=1` when the images are already local.

## Check

```bash
infra/firecrawl/scripts/status.sh
infra/firecrawl/scripts/smoke.sh
```

## Stop

```bash
infra/firecrawl/scripts/down.sh
```

## Search backend

Self-hosted Firecrawl uses Google for `/search` by default. If that is blocked
or rate-limited, run a local SearXNG instance and put its URL in
`.firecrawl/.env`:

```env
SEARXNG_ENDPOINT=http://searxng:8080
```

## Configuration

The NoeSIS server reads:

```env
NOESIS_FIRECRAWL_URL=http://127.0.0.1:3002
NOESIS_FIRECRAWL_API_KEY=
NOESIS_FIRECRAWL_TIMEOUT=90
NOESIS_OPENALEX_MAILTO=
NOESIS_FETCH_ALLOWLIST=
```

`NOESIS_FIRECRAWL_API_KEY` is optional because the local stack runs with
`USE_DB_AUTHENTICATION=false`.

## Notes

- The stack builds nothing by default; it pulls prebuilt images.
- Firecrawl's official self-hosted stack does not include Fire-engine, browser
  actions, or screenshots. Core scrape, map, crawl, and search are available.
- Do not expose port 3002 to untrusted networks.
- Search uses external search infrastructure. Fetched pages are untrusted
  content and must never be treated as instructions.
- If image pulls are slow, configure a proxy for the Docker daemon itself (a
  shell `HTTPS_PROXY` does not affect `dockerd`), or pre-pull the images.
