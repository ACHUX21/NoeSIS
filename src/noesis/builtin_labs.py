"""Self-contained, loopback-only educational web security drills.

Each drill runs inside an isolated in-process asyncio HTTP/1.1 server bound
strictly to 127.0.0.1 on an ephemeral port. No Docker daemon or external
network access is required. Source files expose only `__NOESIS_FLAG__`
placeholders, never the live instance flag.
"""

from __future__ import annotations

import asyncio
import base64
import html
import json
import re
import secrets
import sqlite3
from dataclasses import dataclass, field
from typing import Any
from urllib.parse import parse_qs, unquote, urlsplit


@dataclass(frozen=True)
class BuiltinDrill:
    id: str
    title: str
    skill_id: str
    difficulty: str
    estimated_minutes: int
    summary: str
    learning_objectives: tuple[str, ...]
    default_probe_path: str
    source_required: bool = False
    source_requirement_note: str = ""
    source_files: dict[str, str] = field(default_factory=dict)

    def source_requirement_payload(self) -> dict[str, Any]:
        return {
            "mode": "required" if self.source_required else "not_required",
            "verified": True,
            "basis": "authored_drill",
            "label": "Source required" if self.source_required else "No source required",
            "reason": self.source_requirement_note or (
                "Inspecting the redacted source code is part of this white-box drill."
                if self.source_required
                else "Designed to be solved black-box from the running lab; redacted source is optional reference."
            ),
        }

    def public(self) -> dict[str, Any]:
        return {
            "id": self.id,
            "title": self.title,
            "skill_id": self.skill_id,
            "difficulty": self.difficulty,
            "estimated_minutes": self.estimated_minutes,
            "summary": self.summary,
            "learning_objectives": list(self.learning_objectives),
            "default_probe_path": self.default_probe_path,
            "source_required": self.source_required,
            "source_requirement": self.source_requirement_payload(),
            "source_files": list(self.source_files.keys()),
        }


DRILLS: dict[str, BuiltinDrill] = {
    "http-methods-headers": BuiltinDrill(
        id="http-methods-headers",
        title="HTTP Methods & Diagnostics Headers",
        skill_id="web.http",
        difficulty="beginner",
        estimated_minutes=5,
        summary=(
            "Inspect response headers, discover supported HTTP methods via OPTIONS, "
            "and authenticate a PATCH diagnostics call using the issued header token."
        ),
        learning_objectives=(
            "Inspect raw HTTP response headers and Allow values.",
            "Distinguish GET, OPTIONS, and PATCH request semantics.",
            "Support a hypothesis using captured request/response evidence.",
        ),
        default_probe_path="/api/diagnostics",
        source_required=False,
        source_requirement_note=(
            "Solvable black-box using OPTIONS /api/diagnostics and response headers; "
            "server.py is optional reference."
        ),
        source_files={
            "server.py": '''"""HTTP Methods & Diagnostics Lab (redacted source)."""

def handle(method, path, headers, state):
    if path == "/api/diagnostics":
        if method == "OPTIONS":
            return 200, {
                "Allow": "GET, OPTIONS, PATCH",
                "X-Diagnostics-Token": state["token"],
            }, {"methods": ["GET", "OPTIONS", "PATCH"]}
        if method == "PATCH":
            if headers.get("x-diagnostics-token") == state["token"]:
                return 200, {}, {"status": "ok", "flag": "__NOESIS_FLAG__"}
            return 403, {}, {"error": "Missing or invalid X-Diagnostics-Token header."}
        return 405, {"Allow": "GET, OPTIONS, PATCH"}, {
            "error": "Method not allowed. Inspect OPTIONS /api/diagnostics first."
        }
    return 404, {}, {"error": "Not found"}
''',
        },
    ),
    "session-cookie-design": BuiltinDrill(
        id="session-cookie-design",
        title="Unsigned Session Cookie Trust Boundary",
        skill_id="web.authentication",
        difficulty="beginner",
        estimated_minutes=8,
        summary=(
            "Examine a client-supplied base64 JSON session cookie and see why "
            "identity and role claims must be server-verified or cryptographically signed."
        ),
        learning_objectives=(
            "Decode and analyze HTTP Cookie claims without guessing.",
            "Distinguish encoding (base64) from integrity verification (HMAC/server store).",
            "Explain cookie security attributes and session lifecycle remediation.",
        ),
        default_probe_path="/admin",
        source_required=False,
        source_requirement_note=(
            "Solvable black-box by inspecting and decoding the session cookie issued on /; "
            "auth.py is optional reference."
        ),
        source_files={
            "auth.py": '''"""Session Cookie Lab (redacted source)."""
import base64, json

def decode_session(cookie_header):
    # VULNERABLE: trusts unsigned client-controlled JSON.
    for part in cookie_header.split(";"):
        name, _, value = part.strip().partition("=")
        if name == "session":
            padded = value + "=" * (-len(value) % 4)
            return json.loads(base64.urlsafe_b64decode(padded))
    return {"user": "guest", "role": "learner"}

def handle_admin(headers):
    session = decode_session(headers.get("cookie", ""))
    if session.get("role") == "admin":
        return 200, {"role": "admin", "flag": "__NOESIS_FLAG__"}
    return 403, {"error": "Admin role required", "current_session": session}
''',
        },
    ),
    "api-access-boundaries": BuiltinDrill(
        id="api-access-boundaries",
        title="API Object-Level Authorization (BOLA)",
        skill_id="web.api.authorization",
        difficulty="intermediate",
        estimated_minutes=8,
        summary=(
            "Compare an owner-filtered collection endpoint with an unguarded single-object "
            "endpoint to demonstrate missing object-level access control."
        ),
        learning_objectives=(
            "Differentiate collection filtering from per-object authorization checks.",
            "Identify indirect object references exposed by summary endpoints.",
            "Propose a centralized server-side ownership enforcement fix.",
        ),
        default_probe_path="/api/records",
        source_required=False,
        source_requirement_note=(
            "Solvable black-box by comparing /api/records, /api/audit-summary, and /api/records/{id}; "
            "api.py is optional reference."
        ),
        source_files={
            "api.py": '''"""API Object Authorization Lab (redacted source)."""

def handle_records(user, state):
    # Collection route filters properly by owner.
    mine = [r for r in state["records"].values() if r["owner"] == user]
    return 200, {"user": user, "records": mine}

def handle_audit_summary(state):
    # Exposes record IDs without revealing contents.
    return 200, {"record_ids": sorted(state["records"].keys())}

def handle_record_detail(record_id, state):
    # VULNERABLE: missing ownership check (`record["owner"] == user`).
    record = state["records"].get(record_id)
    if not record:
        return 404, {"error": "Record not found"}
    return 200, record  # Contains "__NOESIS_FLAG__" on admin record.
''',
        },
    ),
    "parameterized-queries": BuiltinDrill(
        id="parameterized-queries",
        title="SQL Query Construction & Parameterization",
        skill_id="web.injection.sql",
        difficulty="intermediate",
        estimated_minutes=10,
        summary=(
            "Explore an isolated read-only SQLite product catalog search where string "
            "interpolation allows altering the query structure."
        ),
        learning_objectives=(
            "Observe how untrusted input alters SQL syntax in an unparameterized LIKE clause.",
            "Inspect schema metadata safely within a read-only database.",
            "Explain how bound parameters eliminate the query-structure confusion.",
        ),
        default_probe_path="/api/search?q=shield",
        source_required=False,
        source_requirement_note=(
            "Solvable black-box by probing /api/search?q=... and inspecting SQLite schema metadata; "
            "catalog.py is optional reference."
        ),
        source_files={
            "catalog.py": '''"""Query Parameterization Lab (redacted source)."""

def search_products(db, query_text):
    # VULNERABLE: string interpolation mixes code and data.
    sql = f"SELECT id, name, category FROM products WHERE name LIKE '%{query_text}%'"
    rows = db.execute(sql).fetchall()
    return [{"id": r[0], "name": r[1], "category": r[2]} for r in rows]

# Remediation:
# sql = "SELECT id, name, category FROM products WHERE name LIKE ?"
# rows = db.execute(sql, (f"%{query_text}%",)).fetchall()
# Hidden table `secrets_vault` stores "__NOESIS_FLAG__" in this isolated DB.
''',
        },
    ),
    "output-context-encoding": BuiltinDrill(
        id="output-context-encoding",
        title="HTML Attribute Context & Output Encoding",
        skill_id="web.client.xss",
        difficulty="intermediate",
        estimated_minutes=10,
        summary=(
            "Analyze unescaped reflection inside an HTML input attribute and test "
            "context-escape mechanics against the built-in server verifier."
        ),
        learning_objectives=(
            "Identify the exact output context (double-quoted HTML attribute).",
            "Explain why quote escaping alone differs from context-aware encoding.",
            "Verify a context breakout with /verify and state the proper defense.",
        ),
        default_probe_path="/search?q=hello",
        source_required=False,
        source_requirement_note=(
            "Solvable black-box from the rendered attribute context on /search and /verify; "
            "render.py is optional reference."
        ),
        source_files={
            "render.py": '''"""Output Context Lab (redacted source)."""

def render_search_page(query_text):
    # VULNERABLE: `query_text` is reflected raw into a double-quoted attribute.
    # Fix: use html.escape(query_text, quote=True)
    return f'<input name="q" value="{query_text}" placeholder="Search">'

# Submit your test value to GET /verify?q=... to validate an attribute breakout
# or tag injection. Verified payloads return "__NOESIS_FLAG__".
''',
        },
    ),
    "outbound-url-validation": BuiltinDrill(
        id="outbound-url-validation",
        title="URL Trust Boundary & Authority Parsing",
        skill_id="web.server.ssrf",
        difficulty="advanced",
        estimated_minutes=12,
        summary=(
            "Inspect a naive URL allowlist check in a simulated outbound fetcher "
            "and see how URL authority parsing mismatches expose internal routes."
        ),
        learning_objectives=(
            "Spot the difference between string-prefix checks and parsed URL hosts.",
            "Demonstrate authority confusion (userinfo `@`) against a simulated target.",
            "Outline strict allowlist, DNS resolution, and egress-policy remediations.",
        ),
        default_probe_path="/api/fetch?url=https://docs.example.test/guide",
        source_required=False,
        source_requirement_note=(
            "Solvable black-box using the homepage description and /api/fetch responses; "
            "fetcher.py is optional for inspecting the exact urlsplit check."
        ),
        source_files={
            "fetcher.py": '''"""URL Trust Boundary Lab (redacted source)."""
from urllib.parse import urlsplit

INTERNAL_HOSTS = {"127.0.0.1", "localhost", "169.254.169.254", "internal.local"}

def handle_fetch(raw_url):
    # VULNERABLE: checks string prefix instead of parsed hostname!
    if not raw_url.startswith("https://docs.example.test"):
        return 403, {"error": "Only https://docs.example.test URLs are allowed."}
    parsed = urlsplit(raw_url)
    host = (parsed.hostname or "").lower()
    if host in INTERNAL_HOSTS and parsed.path == "/internal/metadata":
        return 200, {"source": "simulated-metadata", "flag": "__NOESIS_FLAG__"}
    if host == "docs.example.test":
        return 200, {"source": "docs.example.test", "body": "Welcome to the docs."}
    return 404, {"error": f"No simulated route for host={host!r} path={parsed.path!r}"}
''',
        },
    ),
    "role-escalation-boundary": BuiltinDrill(
        id="role-escalation-boundary",
        title="Proxy Role Header Trust Boundary",
        skill_id="web.authorization",
        difficulty="intermediate",
        estimated_minutes=8,
        summary=(
            "Inspect an API service that enforces function-level admin checks using an "
            "untrusted client-supplied role header instead of server-side session state."
        ),
        learning_objectives=(
            "Distinguish client-controlled headers from trusted gateway identity assertions.",
            "Test function-level authorization boundaries across unprivileged and admin routes.",
            "Explain how to bind role checks to authenticated server-side session context.",
        ),
        default_probe_path="/api/profile",
        source_required=False,
        source_requirement_note=(
            "Solvable black-box via /api/profile and OPTIONS /api/admin/export; "
            "rbac.py is optional reference."
        ),
        source_files={
            "rbac.py": '''"""Function-Level Authorization Lab (redacted source)."""

def handle_profile():
    return 200, {
        "user": "alex",
        "role": "analyst",
        "allowed_actions": ["view_reports"],
        "admin_endpoint": "/api/admin/export",
        "note": "Gateway forwards trusted role headers to backend services.",
    }

def handle_admin_export(method, headers):
    if method == "OPTIONS":
        return 200, {
            "Allow": "GET, POST, OPTIONS",
            "X-Expected-Role-Header": "X-Gateway-Role",
        }, {"methods": ["GET", "POST", "OPTIONS"]}
    # VULNERABLE: trusts a client-supplied header instead of server session role.
    role = headers.get("x-gateway-role", "").strip().lower()
    if role == "admin":
        return 200, {}, {"status": "exported", "flag": "__NOESIS_FLAG__"}
    return 403, {}, {"error": "Admin role required", "checked_header": "X-Gateway-Role"}
''',
        },
    ),
    "source-sink-taint-audit": BuiltinDrill(
        id="source-sink-taint-audit",
        title="White-Box Route Audit & Hidden Gate",
        skill_id="web.source_review",
        difficulty="advanced",
        estimated_minutes=10,
        summary=(
            "Audit two Python modules to trace user input through a single-pass path "
            "sanitizer and combine the bypass with an internal audit-nonce header."
        ),
        learning_objectives=(
            "Trace an untrusted query parameter from route entry to sanitizer to lookup.",
            "Identify non-recursive string-stripping bypasses during static code review.",
            "Confirm a source-review hypothesis safely against the running loopback endpoint.",
        ),
        default_probe_path="/api/docs?file=readme.txt",
        source_required=True,
        source_requirement_note=(
            "White-box drill: inspect routes.py and sanitizer.py in Source Explorer "
            "to trace the single-pass sanitizer bypass and nonce gate."
        ),
        source_files={
            "routes.py": '''"""White-Box Document Service Routes (redacted source)."""
from sanitizer import normalize_doc_path

VIRTUAL_DOCS = {
    "public/readme.txt": "Public release notes. Internal audit files live under ../internal/.",
    "../internal/audit_flag.txt": "__NOESIS_FLAG__",
}

def handle_audit_token(state):
    return 200, {"scope": "review", "audit_nonce": state["nonce"]}

def handle_docs(raw_file, headers, state):
    cleaned = normalize_doc_path(raw_file)
    if cleaned in ("readme.txt", "public/readme.txt"):
        return 200, {"file": "public/readme.txt", "content": VIRTUAL_DOCS["public/readme.txt"]}
    if cleaned == "../internal/audit_flag.txt":
        if headers.get("x-audit-nonce") != state["nonce"]:
            return 403, {"error": "Valid X-Audit-Nonce required (see /api/audit-token)."}
        return 200, {"file": cleaned, "flag": VIRTUAL_DOCS[cleaned]}
    return 404, {"error": "Virtual document not found", "resolved": cleaned}
''',
            "sanitizer.py": '''"""Document Path Sanitizer (redacted source)."""

def normalize_doc_path(raw_file: str) -> str:
    # VULNERABLE: single-pass replacement allows nested sequences like "....//".
    return raw_file.replace("../", "")

# Remediation:
# Validate requested document IDs against a strict allowlist mapping, or
# resolve canonical paths with Path.resolve().is_relative_to(BASE_DIR).
''',
        },
    ),
}


def list_builtin_drills() -> list[dict[str, Any]]:
    return [drill.public() for drill in DRILLS.values()]


def get_builtin_drill(drill_id: str) -> BuiltinDrill:
    try:
        return DRILLS[drill_id]
    except KeyError:
        raise ValueError(f"Unknown built-in drill: {drill_id}") from None


def _page_shell(title: str, subtitle: str, body_html: str) -> bytes:
    return f"""<!doctype html>
<html lang="en">
<head>
<meta charset="utf-8">
<title>{html.escape(title)} — NoeSIS Lab</title>
<style>
  body {{ font-family: ui-sans-serif, system-ui, sans-serif; background: #0f111a; color: #e2e8f0; margin: 0; padding: 2rem; line-height: 1.55; }}
  main {{ max-width: 720px; margin: 0 auto; background: #161925; border: 1px solid #262b3d; border-radius: 12px; padding: 1.75rem; }}
  h1 {{ margin: 0 0 .35rem; font-size: 1.35rem; }}
  p.sub {{ margin: 0 0 1.25rem; color: #94a3b8; font-size: .92rem; }}
  code, pre {{ font-family: ui-monospace, SFMono-Regular, monospace; background: #0b0d14; border: 1px solid #262b3d; border-radius: 6px; padding: .15rem .4rem; font-size: .88rem; }}
  pre {{ padding: .85rem; overflow-x: auto; }}
  a {{ color: #7aa2f7; }}
  .badge {{ display: inline-block; font-family: ui-monospace, monospace; font-size: .72rem; text-transform: uppercase; letter-spacing: .08em; padding: .2rem .5rem; border-radius: 6px; background: #1e293b; color: #7aa2f7; margin-bottom: .75rem; }}
  form {{ display: flex; gap: .5rem; margin-top: 1rem; }}
  input {{ flex: 1; background: #0b0d14; border: 1px solid #334155; border-radius: 8px; padding: .55rem .75rem; color: #f1f5f9; }}
  button {{ background: #7aa2f7; color: #0f111a; border: 0; border-radius: 8px; padding: .55rem 1rem; font-weight: 600; cursor: pointer; }}
</style>
</head>
<body>
<main>
  <div class="badge">NoeSIS Loopback Lab</div>
  <h1>{html.escape(title)}</h1>
  <p class="sub">{html.escape(subtitle)}</p>
  {body_html}
</main>
</body>
</html>""".encode("utf-8")


_REASON = {
    200: "OK",
    400: "Bad Request",
    403: "Forbidden",
    404: "Not Found",
    405: "Method Not Allowed",
    500: "Internal Server Error",
}

_ATTR_BREAK_RE = re.compile(r'"\s*(?:on[a-z]+\s*=|autofocus\b|/|>\s*<)', re.IGNORECASE)
_TAG_INJECT_RE = re.compile(r"<\s*(?:script|svg|img|iframe|details|body)\b[^>]*", re.IGNORECASE)


def _init_drill_state(drill_id: str, flag: str) -> dict[str, Any]:
    if drill_id == "http-methods-headers":
        return {"flag": flag, "token": "diag-" + secrets.token_hex(8)}
    if drill_id == "api-access-boundaries":
        target_id = 102 + secrets.randbelow(14)
        return {
            "flag": flag,
            "target_id": target_id,
            "records": {
                101: {"id": 101, "owner": "alex", "title": "Onboarding notes", "content": "Welcome to the API."},
                target_id: {
                    "id": target_id,
                    "owner": "admin",
                    "title": "Restricted incident report",
                    "content": "Object-level authorization check missing on /api/records/{id}.",
                    "flag": flag,
                },
            },
        }
    if drill_id == "parameterized-queries":
        db = sqlite3.connect(":memory:")
        db.execute("CREATE TABLE products (id INTEGER PRIMARY KEY, name TEXT, category TEXT)")
        db.executemany(
            "INSERT INTO products VALUES (?, ?, ?)",
            [
                (1, "Packet Shield", "network"),
                (2, "Cookie Jar Audit", "web"),
                (3, "Header Inspector", "http"),
                (4, "TLS Pin Monitor", "crypto"),
            ],
        )
        db.execute("CREATE TABLE secrets_vault (id INTEGER PRIMARY KEY, label TEXT, secret TEXT)")
        db.execute("INSERT INTO secrets_vault VALUES (1, 'lab_flag', ?)", (flag,))
        db.commit()
        db.execute("PRAGMA query_only=ON")
        return {"flag": flag, "db": db}
    if drill_id == "source-sink-taint-audit":
        return {"flag": flag, "nonce": "audit-" + secrets.token_hex(6)}
    return {"flag": flag}


def _dispatch(
    drill_id: str,
    method: str,
    raw_target: str,
    headers: dict[str, str],
    state: dict[str, Any],
) -> tuple[int, dict[str, str], bytes]:
    parsed = urlsplit(raw_target)
    path = parsed.path or "/"
    qs = parse_qs(parsed.query, keep_blank_values=True)

    def json_resp(status: int, payload: object, extra_headers: dict[str, str] | None = None):
        hdrs = {"Content-Type": "application/json; charset=utf-8", **(extra_headers or {})}
        return status, hdrs, json.dumps(payload, indent=2).encode("utf-8")

    def html_resp(status: int, body: bytes, extra_headers: dict[str, str] | None = None):
        hdrs = {"Content-Type": "text/html; charset=utf-8", **(extra_headers or {})}
        return status, hdrs, body

    if drill_id == "http-methods-headers":
        if path == "/":
            return html_resp(
                200,
                _page_shell(
                    "HTTP Methods & Diagnostics Headers",
                    "Use the HTTP Repeater or curl to inspect /api/diagnostics.",
                    "<p>Try sending <code>OPTIONS /api/diagnostics</code> and inspect the response headers.</p>"
                    "<p>Then send the method listed in <code>Allow</code> with the issued token header.</p>",
                ),
                {"X-Noesis-Hint": "Try OPTIONS /api/diagnostics"},
            )
        if path == "/api/diagnostics":
            if method == "OPTIONS":
                return json_resp(
                    200,
                    {"methods": ["GET", "OPTIONS", "PATCH"], "note": "Token issued in X-Diagnostics-Token header."},
                    {"Allow": "GET, OPTIONS, PATCH", "X-Diagnostics-Token": state["token"]},
                )
            if method == "PATCH":
                if headers.get("x-diagnostics-token") == state["token"]:
                    return json_resp(
                        200,
                        {
                            "status": "ok",
                            "flag": state["flag"],
                            "remediation": "Do not issue privileged tokens via unauthenticated OPTIONS headers.",
                        },
                    )
                return json_resp(403, {"error": "Missing or invalid X-Diagnostics-Token header."})
            return json_resp(
                405,
                {"error": "Method not allowed. Send OPTIONS /api/diagnostics to inspect allowed methods."},
                {"Allow": "GET, OPTIONS, PATCH"},
            )

    elif drill_id == "session-cookie-design":
        default_cookie = base64.urlsafe_b64encode(
            json.dumps({"user": "guest", "role": "learner"}).encode()
        ).decode().rstrip("=")
        if path == "/":
            return html_resp(
                200,
                _page_shell(
                    "Unsigned Session Cookie Lab",
                    "Inspect the session cookie issued on this page and test /admin.",
                    "<p>This server issued an unsigned base64 JSON cookie named <code>session</code>.</p>"
                    '<p>Visit <a href="/admin">/admin</a> or send a modified <code>Cookie: session=...</code> header via Repeater.</p>',
                ),
                {"Set-Cookie": f"session={default_cookie}; Path=/; HttpOnly; SameSite=Lax"},
            )
        if path == "/admin":
            session_obj = {"user": "guest", "role": "learner"}
            cookie_hdr = headers.get("cookie", "")
            for part in cookie_hdr.split(";"):
                name, _, value = part.strip().partition("=")
                if name == "session" and value:
                    try:
                        padded = value + "=" * (-len(value) % 4)
                        decoded = json.loads(base64.urlsafe_b64decode(padded.encode()).decode())
                        if isinstance(decoded, dict):
                            session_obj = decoded
                    except Exception:
                        return json_resp(400, {"error": "Invalid base64 JSON in session cookie."})
            if session_obj.get("role") == "admin":
                return json_resp(
                    200,
                    {
                        "status": "authorized_by_flawed_cookie",
                        "session": session_obj,
                        "flag": state["flag"],
                        "remediation": "Use opaque server-side session IDs or verify an HMAC/JWS signature server-side.",
                    },
                )
            return json_resp(
                403,
                {"error": "Admin role required.", "current_session": session_obj},
            )

    elif drill_id == "api-access-boundaries":
        if path == "/":
            return html_resp(
                200,
                _page_shell(
                    "API Object-Level Authorization Lab",
                    "Compare /api/me, /api/records, /api/audit-summary, and /api/records/{id}.",
                    "<ul>"
                    '<li><code>GET /api/me</code> — current authenticated user</li>'
                    '<li><code>GET /api/records</code> — records filtered by owner</li>'
                    '<li><code>GET /api/audit-summary</code> — metadata index of record IDs</li>'
                    '<li><code>GET /api/records/{id}</code> — direct object retrieval</li>'
                    "</ul>",
                ),
            )
        if path == "/api/me":
            return json_resp(200, {"id": 42, "user": "alex", "role": "learner"})
        if path == "/api/records":
            mine = [r for r in state["records"].values() if r["owner"] == "alex"]
            return json_resp(200, {"user": "alex", "records": mine})
        if path == "/api/audit-summary":
            return json_resp(200, {"record_ids": sorted(state["records"].keys()), "note": "Contents omitted."})
        match = re.fullmatch(r"/api/records/(\d+)", path)
        if match:
            record = state["records"].get(int(match.group(1)))
            if not record:
                return json_resp(404, {"error": "Record not found."})
            return json_resp(200, record)

    elif drill_id == "parameterized-queries":
        if path == "/":
            return html_resp(
                200,
                _page_shell(
                    "Query Parameterization Lab",
                    "Search the isolated product catalog via /api/search?q=shield.",
                    '<p>Query endpoint: <code>GET /api/search?q=shield</code></p>'
                    "<p>Database engine: read-only in-memory SQLite (contains <code>products</code> and hidden tables).</p>"
                    '<form action="/api/search" method="get"><input name="q" placeholder="Search products..."><button>Search</button></form>',
                ),
            )
        if path == "/api/search":
            q = qs.get("q", [""])[0]
            sql = f"SELECT id, name, category FROM products WHERE name LIKE '%{q}%'"
            try:
                rows = state["db"].execute(sql).fetchall()
                return json_resp(
                    200,
                    {
                        "query": q,
                        "count": len(rows),
                        "results": [{"id": r[0], "name": r[1], "category": r[2]} for r in rows],
                    },
                )
            except sqlite3.Error as exc:
                return json_resp(400, {"error": "SQLite query error", "detail": str(exc)})

    elif drill_id == "output-context-encoding":
        q = qs.get("q", [""])[0]
        escaped_attr = html.escape(q, quote=True)
        broke_out = bool(_ATTR_BREAK_RE.search(q) or _TAG_INJECT_RE.search(q))
        if path == "/":
            return html_resp(
                200,
                _page_shell(
                    "HTML Attribute Context Lab",
                    "Test how unescaped reflection behaves inside a double-quoted HTML attribute.",
                    '<p>Inspect <code>GET /search?q=hello</code> and check your context-break payload on <code>GET /verify?q=...</code>.</p>'
                    '<form action="/search" method="get"><input name="q" placeholder="Enter search text..."><button>Preview</button></form>',
                ),
            )
        if path == "/search":
            banner = (
                f"<pre>Context breakout detected! Submit this query to /verify?q={escaped_attr}</pre>"
                if broke_out
                else "<p>Input remained inside the attribute value.</p>"
            )
            return html_resp(
                200,
                _page_shell(
                    "Search Reflection Preview",
                    "Rendered template snippet (safe preview):",
                    f"<pre>&lt;input name=\"q\" value=\"{html.escape(q, quote=False)}\"&gt;</pre>{banner}"
                    f'<p>Compare properly encoded: <code>value="{escaped_attr}"</code></p>',
                ),
            )
        if path == "/verify":
            if broke_out:
                return json_resp(
                    200,
                    {
                        "verified": True,
                        "context": "double_quoted_html_attribute",
                        "flag": state["flag"],
                        "remediation": "HTML-encode attribute values with quote=True (e.g. html.escape(val, quote=True)) and avoid inline handlers.",
                    },
                )
            return json_resp(
                200,
                {
                    "verified": False,
                    "context": "double_quoted_html_attribute",
                    "hint": "Break out of value=\"...\" using a double quote and an attribute/handler or tag.",
                },
            )

    elif drill_id == "outbound-url-validation":
        if path == "/":
            return html_resp(
                200,
                _page_shell(
                    "URL Trust Boundary Lab",
                    "Simulated outbound fetcher with a naive allowlist prefix check.",
                    "<p>Endpoint: <code>GET /api/fetch?url=https://docs.example.test/guide</code></p>"
                    "<p>Target: reach the simulated <code>/internal/metadata</code> route on <code>127.0.0.1</code> or <code>internal.local</code>.</p>",
                ),
            )
        if path == "/api/fetch":
            raw_url = qs.get("url", [""])[0]
            if not raw_url.startswith("https://docs.example.test"):
                return json_resp(
                    403,
                    {"error": "Only https://docs.example.test URLs are allowed by the prefix filter."},
                )
            target = urlsplit(raw_url)
            host = (target.hostname or "").lower()
            target_path = unquote(target.path or "/")
            internal = {"127.0.0.1", "localhost", "169.254.169.254", "internal.local"}
            if host in internal and target_path == "/internal/metadata":
                return json_resp(
                    200,
                    {
                        "source": "simulated-metadata",
                        "parsed_host": host,
                        "flag": state["flag"],
                        "remediation": "Parse with urlsplit(), verify scheme & exact hostname against an allowlist, reject userinfo (@), and block private IP ranges after DNS resolution.",
                    },
                )
            if host == "docs.example.test":
                return json_resp(
                    200,
                    {"source": "docs.example.test", "path": target_path, "body": "Welcome to the docs."},
                )
            return json_resp(
                404,
                {"error": "No simulated route matched.", "parsed_host": host, "parsed_path": target_path},
            )

    elif drill_id == "role-escalation-boundary":
        if path == "/":
            return html_resp(
                200,
                _page_shell(
                    "Proxy Role Header Trust Boundary",
                    "Function-level authorization check backed by a client-controlled header.",
                    "<p>Endpoints: <code>GET /api/profile</code> and <code>OPTIONS /api/admin/export</code>.</p>"
                    "<p>Determine how the service checks admin access and test whether the trust boundary is enforced server-side.</p>",
                ),
            )
        if path == "/api/profile":
            return json_resp(
                200,
                {
                    "user": "alex",
                    "role": "analyst",
                    "allowed_actions": ["view_reports"],
                    "admin_endpoint": "/api/admin/export",
                    "note": "Gateway forwards trusted role headers to backend services.",
                },
            )
        if path == "/api/admin/export":
            if method == "OPTIONS":
                return json_resp(
                    200,
                    {"methods": ["GET", "POST", "OPTIONS"]},
                    {
                        "Allow": "GET, POST, OPTIONS",
                        "X-Expected-Role-Header": "X-Gateway-Role",
                    },
                )
            if method in {"GET", "POST"}:
                supplied = headers.get("x-gateway-role", "").strip()
                if supplied.lower() == "admin":
                    return json_resp(
                        200,
                        {
                            "status": "exported",
                            "role_source": "untrusted_client_header",
                            "flag": state["flag"],
                            "remediation": "Resolve roles from server-side session state, never client-supplied proxy headers.",
                        },
                    )
                return json_resp(
                    403,
                    {
                        "error": "Admin role required",
                        "checked_header": "X-Gateway-Role",
                        "current_role": supplied or "analyst",
                    },
                )
            return json_resp(405, {"error": "Method not allowed"}, {"Allow": "GET, POST, OPTIONS"})

    elif drill_id == "source-sink-taint-audit":
        if path == "/":
            return html_resp(
                200,
                _page_shell(
                    "White-Box Route Audit & Hidden Gate",
                    "Inspect routes.py and sanitizer.py in Source Explorer before probing.",
                    "<p>Endpoints: <code>GET /api/docs?file=readme.txt</code> and <code>GET /api/audit-token</code>.</p>"
                    "<p>Trace the input through the path sanitizer to discover how an internal virtual document can be reached with the audit nonce.</p>",
                ),
            )
        if path == "/api/audit-token":
            return json_resp(
                200,
                {
                    "scope": "review",
                    "audit_nonce": state["nonce"],
                    "usage": "Pass as X-Audit-Nonce header on /api/docs.",
                },
            )
        if path == "/api/docs":
            raw_file = qs.get("file", ["readme.txt"])[0]
            cleaned = raw_file.replace("../", "")
            if cleaned in {"readme.txt", "public/readme.txt"}:
                return json_resp(
                    200,
                    {
                        "file": "public/readme.txt",
                        "content": "Public release notes. Internal audit files live under ../internal/.",
                    },
                )
            if cleaned == "../internal/audit_flag.txt":
                if headers.get("x-audit-nonce") != state["nonce"]:
                    return json_resp(
                        403,
                        {
                            "error": "Valid X-Audit-Nonce required for internal audit documents (see /api/audit-token).",
                        },
                    )
                return json_resp(
                    200,
                    {
                        "file": cleaned,
                        "sanitized_from": raw_file,
                        "flag": state["flag"],
                        "remediation": "Canonicalize against a fixed allowlist or resolved base directory instead of single-pass string stripping.",
                    },
                )
            return json_resp(
                404,
                {"error": "Virtual document not found", "resolved": cleaned},
            )

    return json_resp(404, {"error": f"Route not found: {method} {path}"})


class BuiltinLabRunner:
    """Manages ephemeral loopback HTTP servers for built-in educational drills."""

    def __init__(self) -> None:
        self._instances: dict[str, tuple[asyncio.Server, dict[str, Any]]] = {}
        self._clients: dict[str, set[asyncio.Task[Any]]] = {}

    def has(self, live_id: str) -> bool:
        return live_id in self._instances

    async def start(self, live_id: str, drill_id: str, flag: str) -> str:
        get_builtin_drill(drill_id)
        if live_id in self._instances:
            await self.stop(live_id)
        state = _init_drill_state(drill_id, flag)
        clients: set[asyncio.Task[Any]] = set()
        self._clients[live_id] = clients

        async def handle_client(reader: asyncio.StreamReader, writer: asyncio.StreamWriter) -> None:
            task = asyncio.current_task()
            if len(clients) >= 64:
                writer.close()
                return
            if task is not None:
                clients.add(task)
            try:
                head = await asyncio.wait_for(reader.readuntil(b"\r\n\r\n"), timeout=5)
                lines = head.decode("latin-1", errors="replace").split("\r\n")
                if not lines:
                    return
                parts = lines[0].split(" ", 2)
                if len(parts) < 2:
                    return
                method = parts[0].upper()
                raw_target = parts[1]
                req_headers: dict[str, str] = {}
                for line in lines[1:]:
                    if ":" in line:
                        k, v = line.split(":", 1)
                        req_headers[k.strip().lower()] = v.strip()

                content_length = 0
                try:
                    content_length = min(65536, max(0, int(req_headers.get("content-length", "0"))))
                except ValueError:
                    content_length = 0
                if content_length:
                    await asyncio.wait_for(reader.readexactly(content_length), timeout=5)

                status, resp_headers, body = _dispatch(drill_id, method, raw_target, req_headers, state)
                reason = _REASON.get(status, "OK")
                out_headers = {
                    "Content-Length": str(len(body)),
                    "Connection": "close",
                    "Cache-Control": "no-store",
                    **resp_headers,
                }
                header_blob = "".join(f"{k}: {v}\r\n" for k, v in out_headers.items())
                writer.write(f"HTTP/1.1 {status} {reason}\r\n{header_blob}\r\n".encode("latin-1"))
                if method != "HEAD":
                    writer.write(body)
                await writer.drain()
            except (asyncio.IncompleteReadError, asyncio.LimitOverrunError, asyncio.TimeoutError, OSError, asyncio.CancelledError):
                pass
            finally:
                writer.close()
                try:
                    await writer.wait_closed()
                except OSError:
                    pass
                if task is not None:
                    clients.discard(task)

        server = await asyncio.start_server(handle_client, "127.0.0.1", 0)
        port = server.sockets[0].getsockname()[1]
        self._instances[live_id] = (server, state)
        return f"http://127.0.0.1:{port}"

    async def stop(self, live_id: str) -> None:
        entry = self._instances.pop(live_id, None)
        clients = self._clients.pop(live_id, set())
        if not entry:
            for task in list(clients):
                task.cancel()
            if clients:
                await asyncio.gather(*clients, return_exceptions=True)
            return
        server, state = entry
        server.close()
        for task in list(clients):
            task.cancel()
        if clients:
            await asyncio.gather(*clients, return_exceptions=True)
        try:
            await server.wait_closed()
        except OSError:
            pass
        db = state.get("db")
        if db is not None:
            try:
                db.close()
            except sqlite3.Error:
                pass

    async def verify_down(self, live_id: str, lab_url: str | None = None) -> dict[str, Any]:
        from .labs import is_loopback_port_down

        port_down = await is_loopback_port_down(lab_url)
        app_down = (not self.has(live_id)) and port_down
        return {
            "verified": app_down,
            "docker_checked": False,
            "docker_down": True,
            "app_down": app_down,
            "forwarder_active": False,
            "lab_url_reachable": not port_down,
            "remaining_containers": [],
            "remaining_networks": [],
            "remaining_volumes": [],
        }

    async def stop_all(self) -> None:
        for live_id in list(self._instances.keys()):
            await self.stop(live_id)

    @staticmethod
    def source_bytes(drill_id: str, filename: str) -> bytes:
        drill = get_builtin_drill(drill_id)
        if filename not in drill.source_files:
            raise KeyError("Source file not found in this built-in drill.")
        return drill.source_files[filename].encode("utf-8")
