#!/usr/bin/env bash
set -euo pipefail

BASE="${NOESIS_FIRECRAWL_URL:-http://127.0.0.1:3002}"
tmp="$(mktemp)"
trap 'rm -f "$tmp"' EXIT

echo "Health: $BASE/v0/health/readiness"
curl --fail --silent --show-error --max-time 10 "$BASE/v0/health/readiness"
echo

echo "Scrape: https://example.com"
curl --fail-with-body --silent --show-error --max-time 90 \
  -X POST "$BASE/v2/scrape" \
  -H 'Content-Type: application/json' \
  -d '{"url":"https://example.com","formats":["markdown"],"timeout":60000}' > "$tmp"
python3 - "$tmp" <<'PY'
import json, sys
from pathlib import Path
data = json.loads(Path(sys.argv[1]).read_text())
assert data.get("success") is True, data
markdown = (data.get("data") or {}).get("markdown") or ""
assert markdown.strip(), "scrape returned empty markdown"
print(f"ok: {len(markdown)} characters of markdown")
PY

echo "Search: cybersecurity documentation"
curl --fail-with-body --silent --show-error --max-time 90 \
  -X POST "$BASE/v2/search" \
  -H 'Content-Type: application/json' \
  -d '{"query":"OWASP web security testing guide","limit":3,"sources":["web"],"highlights":false,"timeout":60000}' > "$tmp"
python3 - "$tmp" <<'PY'
import json, sys
from pathlib import Path
data = json.loads(Path(sys.argv[1]).read_text())
assert data.get("success") is True, data
body = data.get("data") or {}
web = body.get("web") if isinstance(body, dict) else body
assert web, "search returned no web results"
print(f"ok: {len(web)} web results")
for item in web[:3]:
    print(f"  - {item.get('title')} — {item.get('url')}")
PY

echo "Firecrawl smoke test passed."
