#!/usr/bin/env bash
set -euo pipefail

SCRIPT_DIR="$(cd "$(dirname "${BASH_SOURCE[0]}")" && pwd)"
INFRA_DIR="$(cd "$SCRIPT_DIR/.." && pwd)"
SOURCE_DIR="${FIRECRAWL_SOURCE_DIR:-$INFRA_DIR/.firecrawl}"
FIRECRAWL_VERSION="${FIRECRAWL_VERSION:-v2.11.162}"
COMPOSE=(docker compose -f docker-compose.yaml -f docker-compose.override.yaml)

if ! command -v docker >/dev/null 2>&1; then
  echo "Docker is required." >&2
  exit 1
fi

if [ -r /proc/meminfo ]; then
  available_mb=$(awk '/MemAvailable:/ {print int($2 / 1024)}' /proc/meminfo)
  if [ "${available_mb:-0}" -lt 5000 ]; then
    echo "Warning: only ${available_mb} MiB RAM is currently available." >&2
    echo "The local Firecrawl stack needs several GiB; free memory if it restarts." >&2
  fi
fi

if [ ! -d "$SOURCE_DIR/.git" ]; then
  echo "Cloning Firecrawl $FIRECRAWL_VERSION into $SOURCE_DIR"
  git clone --depth 1 --branch "$FIRECRAWL_VERSION" \
    https://github.com/firecrawl/firecrawl.git "$SOURCE_DIR"
fi

if [ ! -f "$SOURCE_DIR/.env" ]; then
  echo "Creating $SOURCE_DIR/.env"
  umask 077
  password="$(openssl rand -hex 24 2>/dev/null || python3 -c 'import secrets; print(secrets.token_hex(24))')"
  cat > "$SOURCE_DIR/.env" <<EOF
USE_DB_AUTHENTICATION=false
POSTGRES_USER=postgres
POSTGRES_PASSWORD=$password
POSTGRES_DB=postgres
NUM_WORKERS_PER_QUEUE=1
MAX_CONCURRENT_JOBS=1
BROWSER_POOL_SIZE=1
CRAWL_CONCURRENT_REQUESTS=2
EOF
  if [ -n "${SEARXNG_ENDPOINT:-}" ]; then
    printf 'SEARXNG_ENDPOINT=%s\n' "$SEARXNG_ENDPOINT" >> "$SOURCE_DIR/.env"
  fi
fi

cp "$INFRA_DIR/docker-compose.override.yaml" "$SOURCE_DIR/docker-compose.override.yaml"

echo "Pulling Firecrawl images..."
if [ "${FIRECRAWL_BUILD:-0}" = "1" ]; then
  echo "Building Firecrawl from pinned source (this can take several minutes)..."
  (cd "$SOURCE_DIR" && "${COMPOSE[@]}" pull redis rabbitmq)
  (cd "$SOURCE_DIR" && "${COMPOSE[@]}" build api playwright-service nuq-postgres)
elif [ "${FIRECRAWL_SKIP_PULL:-0}" != "1" ]; then
  (cd "$SOURCE_DIR" && "${COMPOSE[@]}" pull api playwright-service nuq-postgres redis rabbitmq)
fi

echo "Starting Firecrawl..."
(cd "$SOURCE_DIR" && "${COMPOSE[@]}" up -d --no-build \
  api playwright-service nuq-postgres redis rabbitmq)

echo "Waiting for Firecrawl at http://127.0.0.1:3002 ..."
for _ in $(seq 1 90); do
  if curl --fail --silent --show-error --max-time 3 \
      http://127.0.0.1:3002/v0/health/readiness >/dev/null 2>&1; then
    echo "Firecrawl is ready."
    echo "Set NOESIS_FIRECRAWL_URL=http://127.0.0.1:3002 for NoeSIS."
    exit 0
  fi
  sleep 2
done

echo "Firecrawl did not become ready. Inspect logs with:" >&2
echo "  cd $SOURCE_DIR && ${COMPOSE[*]} logs --tail=200" >&2
exit 1
