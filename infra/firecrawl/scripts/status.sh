#!/usr/bin/env bash
set -euo pipefail

SCRIPT_DIR="$(cd "$(dirname "${BASH_SOURCE[0]}")" && pwd)"
INFRA_DIR="$(cd "$SCRIPT_DIR/.." && pwd)"
SOURCE_DIR="${FIRECRAWL_SOURCE_DIR:-$INFRA_DIR/.firecrawl}"

if [ ! -d "$SOURCE_DIR" ]; then
  echo "Firecrawl has not been started from this directory."
  exit 1
fi

cd "$SOURCE_DIR"
docker compose -f docker-compose.yaml -f docker-compose.override.yaml ps --all
echo
curl --fail --silent --show-error http://127.0.0.1:3002/v0/health/readiness || true
echo
