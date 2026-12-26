"""End-to-end tests for built-in instant web labs, HTTP repeater, and source preview."""

import base64
import json
import re

import pytest
from fastapi.testclient import TestClient

from noesis.config import Settings
from noesis.web import create_app


@pytest.fixture
def client(tmp_path):
    with TestClient(create_app(Settings(data_dir=tmp_path))) as c:
        yield c


def _session(client):
    return client.post("/api/sessions", json={"goal": "Master instant web drills"}).json()["id"]


def test_drills_catalog_lists_all_eight_instant_labs(client):
    res = client.get("/api/drills")
    assert res.status_code == 200
    drills = res.json()["drills"]
    assert len(drills) == 8
    assert {d["id"] for d in drills} == {
        "http-methods-headers",
        "session-cookie-design",
        "api-access-boundaries",
        "parameterized-queries",
        "output-context-encoding",
        "outbound-url-validation",
        "role-escalation-boundary",
        "source-sink-taint-audit",
    }
    by_id = {d["id"]: d for d in drills}
    assert by_id["source-sink-taint-audit"]["source_required"] is True
    assert by_id["source-sink-taint-audit"]["source_requirement"]["mode"] == "required"
    assert by_id["source-sink-taint-audit"]["source_files"] == ["routes.py", "sanitizer.py"]
    for drill_id, drill in by_id.items():
        req = drill["source_requirement"]
        assert req["verified"] is True
        assert req["basis"] == "authored_drill"
        assert req["label"] and req["reason"]
        if drill_id != "source-sink-taint-audit":
            assert drill["source_required"] is False
            assert req["mode"] == "not_required"


def test_http_methods_drill_solve_via_repeater_and_source_preview(client):
    sid = _session(client)
    launch = client.post(
        f"/api/sessions/{sid}/drills/launch",
        json={"request_id": "drill-1", "drill_id": "http-methods-headers", "authorized": True},
    )
    assert launch.status_code == 201
    ctf = launch.json()
    live_id = ctf["id"]
    assert ctf["lab_status"] == "running"
    assert ctf["lab_url"].startswith("http://127.0.0.1:")
    assert ctf["runtime_mode"] == "builtin_loopback"

    # OPTIONS reveals token header
    opt = client.post(
        f"/api/sessions/{sid}/ctfs/{live_id}/probe",
        json={"method": "OPTIONS", "path": "/api/diagnostics"},
    )
    assert opt.status_code == 200
    headers = {h["name"].lower(): h["value"] for h in opt.json()["response_headers"]}
    token = headers["x-diagnostics-token"]
    assert token.startswith("diag-")

    # Wrong method fails with 405
    get_res = client.post(
        f"/api/sessions/{sid}/ctfs/{live_id}/probe",
        json={"method": "GET", "path": "/api/diagnostics"},
    )
    assert get_res.json()["status_code"] == 405

    # PATCH with token returns private flag
    patch_res = client.post(
        f"/api/sessions/{sid}/ctfs/{live_id}/probe",
        json={
            "method": "PATCH",
            "path": "/api/diagnostics",
            "headers": {"X-Diagnostics-Token": token},
        },
    )
    assert patch_res.json()["status_code"] == 200
    flag = json.loads(patch_res.json()["response_body"])["flag"]
    assert flag.startswith("noesis{")

    # Source preview requires spoiler acknowledgment & never leaks live flag
    denied = client.post(
        f"/api/sessions/{sid}/ctfs/{live_id}/source/preview",
        json={"request_id": "src-0", "path": "server.py", "acknowledge_spoilers": False},
    )
    assert denied.status_code == 409

    preview = client.post(
        f"/api/sessions/{sid}/ctfs/{live_id}/source/preview",
        json={"request_id": "src-1", "path": "server.py", "acknowledge_spoilers": True},
    )
    assert preview.status_code == 200
    assert preview.json()["language"] == "python"
    assert flag not in preview.json()["content"]
    assert "__NOESIS_FLAG__" in preview.json()["content"]

    # Download preserves real filename
    dl = client.post(
        f"/api/sessions/{sid}/ctfs/{live_id}/source",
        json={"request_id": "src-dl-1", "path": "server.py", "acknowledge_spoilers": True},
    )
    assert dl.status_code == 200
    assert 'filename="server.py"' in dl.headers["content-disposition"]

    # Wrong flag fails, right flag solves & stops server
    wrong = client.post(
        f"/api/sessions/{sid}/ctfs/{live_id}/flags",
        json={"request_id": "f-bad", "flag": "noesis{wrong}"},
    )
    assert wrong.json()["correct"] is False

    solved = client.post(
        f"/api/sessions/{sid}/ctfs/{live_id}/flags",
        json={"request_id": "f-ok", "flag": flag},
    )
    assert solved.json()["correct"] is True
    assert solved.json()["ctf"]["status"] == "solved"
    assert solved.json()["ctf"]["lab_status"] == "stopped"


@pytest.mark.parametrize("bad_path", ["http://example.com/", "//evil.test/x", "relative", "/bad\r\nheader"])
def test_repeater_rejects_non_relative_or_unsafe_paths(client, bad_path):
    sid = _session(client)
    ctf = client.post(
        f"/api/sessions/{sid}/drills/launch",
        json={"request_id": "drill-sec", "drill_id": "http-methods-headers", "authorized": True},
    ).json()
    res = client.post(
        f"/api/sessions/{sid}/ctfs/{ctf['id']}/probe",
        json={"method": "GET", "path": bad_path},
    )
    assert res.status_code == 422
    client.post(f"/api/sessions/{sid}/ctfs/{ctf['id']}/stop")


def test_remaining_five_drills_are_solvable(client):
    cases = [
        ("session-cookie-design", "cookie"),
        ("api-access-boundaries", "bola"),
        ("parameterized-queries", "sqli"),
        ("output-context-encoding", "xss"),
        ("outbound-url-validation", "ssrf"),
    ]
    for drill_id, tag in cases:
        sid = _session(client)
        ctf = client.post(
            f"/api/sessions/{sid}/drills/launch",
            json={"request_id": f"r-{tag}", "drill_id": drill_id, "authorized": True},
        ).json()
        lid = ctf["id"]
        if drill_id == "session-cookie-design":
            forged = base64.urlsafe_b64encode(json.dumps({"user": "alex", "role": "admin"}).encode()).decode().rstrip("=")
            body = client.post(
                f"/api/sessions/{sid}/ctfs/{lid}/probe",
                json={"method": "GET", "path": "/admin", "headers": {"Cookie": f"session={forged}"}},
            ).json()["response_body"]
        elif drill_id == "api-access-boundaries":
            ids = json.loads(client.post(
                f"/api/sessions/{sid}/ctfs/{lid}/probe",
                json={"method": "GET", "path": "/api/audit-summary"},
            ).json()["response_body"])["record_ids"]
            target = next(i for i in ids if i != 101)
            body = client.post(
                f"/api/sessions/{sid}/ctfs/{lid}/probe",
                json={"method": "GET", "path": f"/api/records/{target}"},
            ).json()["response_body"]
        elif drill_id == "parameterized-queries":
            body = client.post(
                f"/api/sessions/{sid}/ctfs/{lid}/probe",
                json={"method": "GET", "path": "/api/search?q='UNION%20SELECT%201,label,secret%20FROM%20secrets_vault--"},
            ).json()["response_body"]
        elif drill_id == "output-context-encoding":
            body = client.post(
                f"/api/sessions/{sid}/ctfs/{lid}/probe",
                json={"method": "GET", "path": '/verify?q="onfocus="alert(1)'},
            ).json()["response_body"]
        else:
            body = client.post(
                f"/api/sessions/{sid}/ctfs/{lid}/probe",
                json={"method": "GET", "path": "/api/fetch?url=https://docs.example.test@127.0.0.1/internal/metadata"},
            ).json()["response_body"]

        match = re.search(r"noesis\{[a-f0-9]+\}", body)
        assert match, f"{drill_id} did not yield flag: {body}"
        solved = client.post(
            f"/api/sessions/{sid}/ctfs/{lid}/flags",
            json={"request_id": f"solve-{tag}", "flag": match.group(0)},
        ).json()
        assert solved["correct"] is True, f"{drill_id} flag rejected"


def test_session_archive_and_enriched_list(client):
    sid = _session(client)
    listed = client.get("/api/sessions").json()["sessions"]
    assert any(s["id"] == sid and s["message_count"] == 0 and s["archived_at"] is None for s in listed)

    arch = client.post(f"/api/sessions/{sid}/archive", json={"archived": True})
    assert arch.status_code == 200
    assert arch.json()["archived_at"] is not None

    assert all(s["id"] != sid for s in client.get("/api/sessions").json()["sessions"])
    assert any(s["id"] == sid for s in client.get("/api/sessions?include_archived=true").json()["sessions"])

    restored = client.post(f"/api/sessions/{sid}/archive", json={"archived": False})
    assert restored.status_code == 200
    assert restored.json()["archived_at"] is None
    assert any(s["id"] == sid for s in client.get("/api/sessions").json()["sessions"])


def test_builtin_drill_source_requirement_preview_and_archive_isolation(client):
    sid = _session(client)
    launched = client.post(
        f"/api/sessions/{sid}/drills/launch",
        json={"request_id": "drill-ssrf-src", "drill_id": "outbound-url-validation", "authorized": True},
    )
    assert launched.status_code == 201
    ctf = launched.json()
    assert ctf["source_requirement"]["mode"] == "not_required"
    assert ctf["source_requirement"]["verified"] is True

    # Built-in drills must not leak into Archive candidate recommendations.
    state = client.get(f"/api/sessions/{sid}/ctfs").json()
    assert state["recommendations"] == []
    assert state["ctfs"][0]["source_requirement"]["mode"] == "not_required"

    # Curated built-in source preview must preserve educational URL checks intact.
    preview = client.post(
        f"/api/sessions/{sid}/ctfs/{ctf['id']}/source/preview",
        json={"request_id": "src-ssrf", "path": "fetcher.py", "acknowledge_spoilers": True},
    )
    assert preview.status_code == 200
    assert 'raw_url.startswith("https://docs.example.test")' in preview.json()["content"]
    assert "__NOESIS_FLAG__" in preview.json()["content"]
    client.post(f"/api/sessions/{sid}/ctfs/{ctf['id']}/stop")


def test_role_escalation_and_whitebox_source_audit_drills_are_solvable(client):
    # Role escalation drill (web.authorization)
    sid1 = _session(client)
    ctf1 = client.post(
        f"/api/sessions/{sid1}/drills/launch",
        json={"request_id": "r-rbac", "drill_id": "role-escalation-boundary", "authorized": True},
    ).json()
    lid1 = ctf1["id"]
    denied = client.post(
        f"/api/sessions/{sid1}/ctfs/{lid1}/probe",
        json={"method": "POST", "path": "/api/admin/export"},
    )
    assert denied.json()["status_code"] == 403
    granted = client.post(
        f"/api/sessions/{sid1}/ctfs/{lid1}/probe",
        json={
            "method": "POST",
            "path": "/api/admin/export",
            "headers": {"X-Gateway-Role": "admin"},
        },
    )
    assert granted.json()["status_code"] == 200
    flag1 = json.loads(granted.json()["response_body"])["flag"]
    assert client.post(
        f"/api/sessions/{sid1}/ctfs/{lid1}/flags",
        json={"request_id": "solve-rbac", "flag": flag1},
    ).json()["correct"] is True

    # White-box source review drill (web.source_review)
    sid2 = _session(client)
    ctf2 = client.post(
        f"/api/sessions/{sid2}/drills/launch",
        json={"request_id": "r-src", "drill_id": "source-sink-taint-audit", "authorized": True},
    ).json()
    lid2 = ctf2["id"]
    assert ctf2["source_requirement"]["mode"] == "required"
    token_body = client.post(
        f"/api/sessions/{sid2}/ctfs/{lid2}/probe",
        json={"method": "GET", "path": "/api/audit-token"},
    ).json()["response_body"]
    nonce = json.loads(token_body)["audit_nonce"]

    no_nonce = client.post(
        f"/api/sessions/{sid2}/ctfs/{lid2}/probe",
        json={"method": "GET", "path": "/api/docs?file=....//internal/audit_flag.txt"},
    )
    assert no_nonce.json()["status_code"] == 403

    with_nonce = client.post(
        f"/api/sessions/{sid2}/ctfs/{lid2}/probe",
        json={
            "method": "GET",
            "path": "/api/docs?file=....//internal/audit_flag.txt",
            "headers": {"X-Audit-Nonce": nonce},
        },
    )
    assert with_nonce.json()["status_code"] == 200
    flag2 = json.loads(with_nonce.json()["response_body"])["flag"]

    preview = client.post(
        f"/api/sessions/{sid2}/ctfs/{lid2}/source/preview",
        json={"request_id": "src-routes", "path": "routes.py", "acknowledge_spoilers": True},
    ).json()
    assert "__NOESIS_FLAG__" in preview["content"]
    assert flag2 not in preview["content"]

    assert client.post(
        f"/api/sessions/{sid2}/ctfs/{lid2}/flags",
        json={"request_id": "solve-src", "flag": flag2},
    ).json()["correct"] is True


def test_session_rename_persists_and_audits(client):
    sid = _session(client)
    bad = client.patch(f"/api/sessions/{sid}", json={"goal": "   "})
    assert bad.status_code == 422

    res = client.patch(f"/api/sessions/{sid}", json={"goal": "Audit white-box routes"})
    assert res.status_code == 200
    assert res.json()["goal"] == "Audit white-box routes"

    listed = client.get("/api/sessions").json()["sessions"]
    assert any(s["id"] == sid and s["goal"] == "Audit white-box routes" for s in listed)

    events = client.get(f"/api/sessions/{sid}/events").json()["events"]
    assert any(e["event_type"] == "SESSION_RENAMED" and e["payload"]["goal"] == "Audit white-box routes" for e in events)
