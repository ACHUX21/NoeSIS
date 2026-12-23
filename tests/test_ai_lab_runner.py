"""Tests for the unrestricted AI Docker lab runner, flag scrubbing, and cleanup."""

import asyncio
import json
from pathlib import Path

import httpx
import pytest
from fastapi.testclient import TestClient
from pydantic_ai.messages import ModelResponse, ToolCallPart
from pydantic_ai.models.function import FunctionModel

from noesis.ai_lab_runner import (
    FLAG_PLACEHOLDER,
    AiDockerLabRunner,
    AiManagedLabRecipe,
    _inject_ownership_label,
    cleanup_ai_lab,
    collect_full_snapshot,
    compose_project_for,
    normalize_loopback_url,
    verify_ai_lab_down,
)
from noesis.auto_labs import AutoLabBuilder, redact_flag_placeholders
from noesis.challenges import content_hash
from noesis.config import Settings
from noesis.evidence import LearningEvidence, learner_operation
from noesis.memory import MemoryConflict, MemoryGateway
from noesis.web import create_app

LIVE_ID = "live_" + "a" * 32
SHA = "b" * 40
SECRET_FLAG = "noesis{super_secret_test_flag_123456}"


def test_ownership_label_injected_without_blocking_docker_flags():
    run_args = _inject_ownership_label(
        ["run", "-d", "--privileged", "--user", "0:0", "--cap-add=SYS_ADMIN", "-p", "127.0.0.1:41234:80", "img"],
        LIVE_ID,
    )
    assert run_args[:3] == ["run", "--label", f"noesis.live={LIVE_ID}"]
    assert "--privileged" in run_args and "--cap-add=SYS_ADMIN" in run_args and "0:0" in run_args

    build_args = _inject_ownership_label(["build", "-t", "xssaas:local", "."], LIVE_ID)
    assert build_args[:3] == ["build", "--label", f"noesis.live={LIVE_ID}"]

    buildx_args = _inject_ownership_label(["buildx", "build", "."], LIVE_ID)
    assert buildx_args[:4] == ["buildx", "build", "--label", f"noesis.live={LIVE_ID}"]

    net_args = _inject_ownership_label(["network", "create", "custom-net"], LIVE_ID)
    assert net_args[:4] == ["network", "create", "--label", f"noesis.live={LIVE_ID}"]

    # Does not duplicate when already provided.
    assert _inject_ownership_label(run_args, LIVE_ID) == run_args


def test_normalize_loopback_url_checks_host_and_port():
    assert normalize_loopback_url("http://localhost:41234/report", forbidden_ports={8000}) == "http://127.0.0.1:41234"
    assert normalize_loopback_url("127.0.0.1:41235/", forbidden_ports={8000}) == "http://127.0.0.1:41235"
    with pytest.raises(MemoryConflict, match="reserved"):
        normalize_loopback_url("http://127.0.0.1:8000", forbidden_ports={8000})
    with pytest.raises(MemoryConflict, match="localhost"):
        normalize_loopback_url("http://10.0.0.5:8080")
    with pytest.raises(MemoryConflict, match="1024"):
        normalize_loopback_url("http://127.0.0.1:80")


def test_snapshot_includes_c_and_shell_and_scrubs_real_flag(tmp_path):
    (tmp_path / "Dockerfile").write_text("FROM debian:bookworm-slim\nRUN gcc readflag.c -o /readflag\n")
    (tmp_path / "entrypoint.sh").write_text(f"#!/bin/sh\necho '{SECRET_FLAG}' > /flag.txt\n")
    (tmp_path / "readflag.c").write_text("int main() { return 0; }\n")
    snap = collect_full_snapshot(tmp_path, secret_flag=SECRET_FLAG)
    assert "Dockerfile" in snap
    assert "entrypoint.sh" in snap
    assert "readflag.c" in snap
    assert SECRET_FLAG not in snap
    assert FLAG_PLACEHOLDER in snap


def test_ai_docker_runner_full_flow_with_flag_scrubbing_and_cleanup(tmp_path, monkeypatch):
    work_dir = tmp_path / "builds" / LIVE_ID
    source_root = work_dir / "source"
    source_root.mkdir(parents=True)
    (source_root / "Dockerfile").write_text("FROM python:3.12-slim\nCOPY . /app\n")
    (source_root / "docker-compose.yml").write_text(
        "services:\n  web:\n    build: .\n    ports:\n      - '8000:8000'\n    environment:\n      - FLAG=mntcrl{fake}\n"
    )
    (source_root / "entrypoint.sh").write_text("#!/bin/sh\nexec gosu app \"$@\"\n")

    # Replace upstream dummy flag directly with real secret flag on disk.
    assert redact_flag_placeholders(source_root, ["MntcrlCTF", "Mntcrl"], SECRET_FLAG) == 1
    assert SECRET_FLAG in (source_root / "docker-compose.yml").read_text()

    docker_calls = []
    seen_model_texts = []

    async def fake_exec_docker(socket_path, args, *, cwd=None, env=None, timeout=480, max_output_bytes=512_000):
        docker_calls.append((args, cwd, env))
        # Simulate Docker echoing the real flag in stderr/stdout to verify scrubbing.
        return 0, f"Container started with FLAG={SECRET_FLAG}", ""

    real_async_client = httpx.AsyncClient

    def http_handler(request):
        return httpx.Response(200, text=f"XSSaaS ready {SECRET_FLAG}")

    monkeypatch.setattr("noesis.ai_lab_runner._exec_docker_raw", fake_exec_docker)
    monkeypatch.setattr("noesis.ai_lab_runner.find_free_port", lambda exclude=None: 44123)
    monkeypatch.setattr(
        "noesis.ai_lab_runner.httpx.AsyncClient",
        lambda **kwargs: real_async_client(transport=httpx.MockTransport(http_handler), **kwargs),
    )

    class FakeSocket:
        def is_socket(self):
            return True

        def __str__(self):
            return "/var/run/docker.sock"

    class FakeLabs:
        socket = FakeSocket()

    step = {"n": 0}

    def model_fn(messages, info):
        for msg in messages:
            for part in getattr(msg, "parts", []):
                content = getattr(part, "content", "")
                if isinstance(content, str):
                    seen_model_texts.append(content)
        step["n"] += 1
        n = step["n"]
        if n == 1:
            return ModelResponse(parts=[ToolCallPart("read_file", {"path": "docker-compose.yml"})])
        if n == 2:
            return ModelResponse(parts=[ToolCallPart("patch_file", {
                "path": "docker-compose.yml",
                "old_text": "- '8000:8000'",
                "new_text": "- '127.0.0.1:44123:8000'",
            })])
        if n == 3:
            return ModelResponse(parts=[ToolCallPart("run_docker", {
                "args": ["docker", "compose", "up", "-d", "--build"],
                "cwd": ".",
            })])
        if n == 4:
            return ModelResponse(parts=[ToolCallPart("check_http", {
                "url": "http://127.0.0.1:44123/",
            })])
        return ModelResponse(parts=[ToolCallPart("final_result", {
            "success": True,
            "lab_url": "http://127.0.0.1:44123",
            "summary": f"Built XSSaaS with Docker Compose on port 44123; leaked check {SECRET_FLAG}",
            "flag_injected": True,
        })])

    runner = AiDockerLabRunner(store=None, labs=FakeLabs(), noesis_port=8000)
    stages = []

    async def report(stage, message):
        stages.append((stage, message))

    recipe = asyncio.run(runner.launch_challenge(
        live_id=LIVE_ID,
        source={"revision": SHA, "path": "ctfs/MntcrlCTF/2026/web/XSSaaS", "title": "XSSaaS"},
        work_dir=work_dir,
        source_root=source_root,
        flag=SECRET_FLAG,
        report=report,
        model_override=FunctionModel(model_fn),
    ))

    assert isinstance(recipe, AiManagedLabRecipe)
    assert recipe.lab_url == "http://127.0.0.1:44123"
    assert recipe.source == "ai_docker"
    assert recipe.compose_project == compose_project_for(LIVE_ID)
    assert SECRET_FLAG not in recipe.summary
    assert FLAG_PLACEHOLDER in recipe.summary

    # Verify the LLM NEVER received the real private flag in any prompt or tool return!
    assert all(SECRET_FLAG not in text for text in seen_model_texts)
    assert any(FLAG_PLACEHOLDER in text for text in seen_model_texts)

    # Verify docker compose received stripped leading "docker", COMPOSE_PROJECT_NAME, and real FLAG env.
    assert len(docker_calls) == 1
    args, cwd, env = docker_calls[0]
    assert args == ["compose", "up", "-d", "--build"]
    assert cwd == source_root.resolve()
    assert env["COMPOSE_PROJECT_NAME"] == compose_project_for(LIVE_ID)
    assert env["NOESIS_FLAG"] == SECRET_FLAG
    assert env["FLAG"] == SECRET_FLAG

    # Verify compose file on disk still contains real flag and patched port.
    compose_text = (source_root / "docker-compose.yml").read_text()
    assert "127.0.0.1:44123:8000" in compose_text
    assert SECRET_FLAG in compose_text

    # Verify cleanup tears down the tracked compose project and deletes work_dir.
    docker_calls.clear()
    asyncio.run(cleanup_ai_lab(tmp_path / "builds", LIVE_ID, FakeSocket()))
    assert any(c[0][:4] == ["compose", "-p", compose_project_for(LIVE_ID), "down"] for c in docker_calls)
    assert not work_dir.exists()


def test_live_ctfs_uses_ai_runner_and_supports_async_retry_endpoint(tmp_path, monkeypatch):
    source = {
        "repository": "https://github.com/sajjadium/ctf-archives",
        "revision": SHA,
        "path": "ctfs/MntcrlCTF/2026/web/XSSaaS",
        "title": "XSSaaS",
        "description": "XSS with SUID readflag and Chrome for Testing.",
        "source_url": f"https://github.com/sajjadium/ctf-archives/tree/{SHA}/ctfs/MntcrlCTF/2026/web/XSSaaS",
        "source_identity_hash": "c" * 64,
        "category": "web",
        "license_status": "needs_per_challenge_review",
        "hosting_status": "auto_prepare_available",
        "topic_match_verified": False,
        "name_or_description_matches": 1,
        "trust": "untrusted_archive_metadata",
        "source_files": ["README.md", "Dockerfile"],
    }

    with TestClient(create_app(Settings(data_dir=tmp_path))) as client:
        learning = client.app.state.learning
        monkeypatch.setattr(learning.lives.archive, "search", lambda query, limit=5: {
            "entries": [{**source, "snapshot_hash": content_hash(source)}],
            "revision": SHA,
            "indexed_web_challenges": 1,
            "search_scope": "fixture",
        })
        monkeypatch.setattr(learning.lives.research, "enrich", lambda topic, entries: (entries, {}))
        monkeypatch.setattr(learning.lives.archive, "materialize", lambda rec, dest: (
            Path(dest).mkdir(parents=True, exist_ok=True) or Path(dest)
        ))

        class FakeRunner:
            def available(self):
                return True

            async def launch_challenge(self, *, live_id, source, work_dir, source_root, flag, report):
                await report("building", "Building XSSaaS…")
                return AiManagedLabRecipe(
                    source_revision=source["revision"],
                    source_path=source["path"],
                    lab_url="http://127.0.0.1:45555",
                    summary="XSSaaS running via upstream Dockerfile.",
                    compose_project=compose_project_for(live_id),
                )

        learning.lives.builder.runner = FakeRunner()

        async def ready(url, *, accept_any_http=False):
            return True

        async def fake_stop(live_id):
            return None

        monkeypatch.setattr(learning.lives, "_http_ready", ready)
        monkeypatch.setattr(learning.lives.labs, "stop", fake_stop)
        monkeypatch.setattr(learning.lives.builder, "cleanup_ai_lab", fake_stop)

        sid = learning.memory.create_session("Try XSSaaS")["id"]
        found = client.post(f"/api/sessions/{sid}/ctfs/search", json={"query": "XSSaaS"}).json()
        cand = found["entries"][0]
        sel = client.post(f"/api/sessions/{sid}/ctfs/select", json={
            "request_id": "sel-1",
            "candidate_id": cand["id"],
            "authorized": True,
            "prepare_lab": True,
            "acknowledge_untrusted_build": True,
            "acknowledge_rootful": True,
        }).json()
        live_id = sel["id"]

        # Wait briefly for background prepare to finish.
        for _ in range(30):
            state = client.get(f"/api/sessions/{sid}/ctfs").json()
            if state["ctfs"][0]["lab_status"] == "running":
                break
            asyncio.run(asyncio.sleep(0.05))
        ctf = state["ctfs"][0]
        assert ctf["lab_status"] == "running"
        assert ctf["lab_url"] == "http://127.0.0.1:45555"
        assert ctf["build"]["profile"] == "ai_docker"
        assert "upstream Dockerfile" in ctf["build"]["message"]

        # Simulate a failed lab and verify /launch returns starting asynchronously.
        with learning.memory.connect() as db:
            db.execute("UPDATE live_ctfs SET lab_status='failed', lab_url=NULL WHERE id=?", (live_id,))
        retry_res = client.post(f"/api/sessions/{sid}/ctfs/{live_id}/launch", json={
            "request_id": "retry-1",
            "acknowledge_local_execution": True,
            "acknowledge_untrusted_build": True,
            "acknowledge_rootful": True,
        })
        assert retry_res.status_code == 200
        assert retry_res.json()["lab_status"] in {"starting", "running"}

        # Stop cleanly.
        stop_res = client.post(f"/api/sessions/{sid}/ctfs/{live_id}/stop")
        assert stop_res.status_code == 200
        assert stop_res.json()["status"] == "stopped"


def test_cleanup_ai_lab_sweeps_even_without_workdir_and_removes_tracked_networks_volumes(tmp_path, monkeypatch):
    work_root = tmp_path / "builds"
    work_dir = work_root / LIVE_ID
    work_dir.mkdir(parents=True)
    (work_dir / ".noesis-ai-state.json").write_text(json.dumps({
        "live_id": LIVE_ID,
        "projects": [{"project": compose_project_for(LIVE_ID), "cwd": str(work_dir)}],
        "images": ["custom-ctf:local"],
        "networks": ["custom-ctf-net"],
        "volumes": ["custom-ctf-vol"],
    }))

    calls = []

    async def fake_exec(socket_path, args, *, cwd=None, env=None, timeout=480, max_output_bytes=512_000):
        calls.append(args)
        if args[:2] == ["container", "ls"] and f"label=noesis.live={LIVE_ID}" in args:
            return 0, "deadbeef1234\n", ""
        return 0, "", ""

    class FakeSocket:
        def is_socket(self):
            return True

    monkeypatch.setattr("noesis.ai_lab_runner._exec_docker_raw", fake_exec)
    asyncio.run(cleanup_ai_lab(work_root, LIVE_ID, FakeSocket()))
    assert ["container", "rm", "--force", "deadbeef1234"] in calls
    assert ["network", "rm", "custom-ctf-net"] in calls
    assert ["volume", "rm", "--force", "custom-ctf-vol"] in calls
    assert ["image", "rm", "--force", "custom-ctf:local"] in calls
    assert not work_dir.exists()

    # Even after work_dir is gone, cleanup_ai_lab still sweeps compose project and noesis.live labels.
    calls.clear()
    asyncio.run(cleanup_ai_lab(work_root, LIVE_ID, FakeSocket()))
    assert any("compose" == c[0] and "down" in c for c in calls)
    assert any(f"label=noesis.live={LIVE_ID}" in c for c in calls)

    # verify_ai_lab_down detects lingering containers and fails verification.
    report = asyncio.run(verify_ai_lab_down(work_root, LIVE_ID, FakeSocket()))
    assert report["docker_checked"] is True
    assert report["docker_down"] is False
    assert report["remaining_containers"] == ["deadbeef1234"]
