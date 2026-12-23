"""Tests for the AI lab build planner and dynamic multi-service Docker runner."""

import asyncio
import json
from pathlib import Path

import pytest
from pydantic import ValidationError

from noesis.ai_lab_planner import AiLabPlan, AiServiceSpec, collect_challenge_snapshot
from noesis.auto_labs import AutoLabBuilder, _adapt_nginx_conf, detect_profile, generate_service_dockerfile
from noesis.labs import DynamicBundleRecipe, DynamicServiceRecipe, LocalLabs
from noesis.memory import MemoryConflict

LIVE_ID = "live_" + "a" * 32
IMAGE_A = "sha256:" + "1" * 64
IMAGE_B = "sha256:" + "2" * 64


def test_ai_service_spec_blocks_unsafe_commands_paths_and_ports():
    with pytest.raises(ValidationError):
        AiServiceSpec(name="web", runtime="python", command=["sh", "-c", "id"], public=True, port=8080)
    with pytest.raises(ValidationError):
        AiServiceSpec(name="web", runtime="python", source_subdir="../etc", public=True, port=8080)
    with pytest.raises(ValidationError):
        AiServiceSpec(name="web", runtime="nginx", port=80, public=True)
    with pytest.raises(ValidationError):
        AiServiceSpec(name="web", runtime="python", flag_file="/etc/shadow", public=True, port=8080)
    with pytest.raises(ValidationError):
        AiLabPlan(
            supported=True,
            summary="Two public services",
            services=[
                AiServiceSpec(name="a", runtime="python", port=5000, public=True),
                AiServiceSpec(name="b", runtime="node", port=3000, public=True),
            ],
        )


def test_snapshot_collector_skips_symlinks_and_prioritizes_configs(tmp_path):
    (tmp_path / "deploy" / "app").mkdir(parents=True)
    (tmp_path / "Dockerfile").write_text("FROM python:3.12-slim\nCMD ['python', 'app.py']")
    (tmp_path / "deploy" / "app" / "app.py").write_text("from flask import Flask\n")
    (tmp_path / "deploy" / "app" / "requirements.txt").write_text("flask\n")
    (tmp_path / "leak").symlink_to("/etc/passwd")
    snap = collect_challenge_snapshot(tmp_path)
    assert "Dockerfile" in snap
    assert "deploy/app/requirements.txt" in snap
    assert "deploy/app/app.py" in snap
    assert "leak" not in snap


def test_nested_profile_detection_handles_deploy_app_layout(tmp_path):
    app_dir = tmp_path / "deploy" / "app"
    app_dir.mkdir(parents=True)
    (app_dir / "app.py").write_text("from flask import Flask\napp = Flask(__name__)\n")
    (app_dir / "requirements.txt").write_text("flask\n")
    profile = detect_profile(tmp_path)
    assert profile.kind == "python"
    assert profile.entry == "app.py"
    assert profile.source_root == app_dir


def test_adapt_nginx_conf_runs_unprivileged_and_strips_ssl():
    raw = """
user nginx;
pid /run/nginx.pid;
http {
  server {
    listen 80;
    listen [::]:80;
    ssl_certificate /etc/ssl/cert.pem;
    location / { proxy_pass http://app:5000; }
  }
}
"""
    adapted = _adapt_nginx_conf(raw, 8080)
    assert "user nginx;" not in adapted
    assert "listen 8080;" in adapted
    assert "listen [::]:8080;" in adapted
    assert "ssl_certificate" not in adapted
    assert "client_body_temp_path /tmp/client_temp;" in adapted


def test_generate_service_dockerfile_for_nested_python_and_nginx(tmp_path):
    root = tmp_path / "src"
    app_dir = root / "deploy" / "app"
    app_dir.mkdir(parents=True)
    (app_dir / "app.py").write_text("print('hi')\n")
    (app_dir / "requirements.txt").write_text("flask\n")
    (root / "nginx.conf").write_text("http { server { listen 80; } }")

    py_spec = AiServiceSpec(
        name="web",
        runtime="python",
        source_subdir="deploy/app",
        port=5000,
        public=True,
        entry="app.py",
        requirements_file="deploy/app/requirements.txt",
        flag_file="/app/flag.txt",
    )
    py_df, needs_net = generate_service_dockerfile(py_spec, root, tmp_path / "ctx-py")
    assert needs_net is True
    py_text = py_df.read_text()
    assert "USER 10000:10000" in py_text
    assert 'CMD ["python", "app.py"]' in py_text
    assert "NOESIS_FLAG_FILE" in (tmp_path / "ctx-py" / "noesis-entrypoint.sh").read_text()

    ng_spec = AiServiceSpec(
        name="proxy",
        runtime="nginx",
        source_subdir=".",
        port=8080,
        public=True,
        nginx_conf_file="nginx.conf",
    )
    ng_df, needs_net_ng = generate_service_dockerfile(ng_spec, root, tmp_path / "ctx-ng")
    assert needs_net_ng is False
    assert "USER 10000:10000" in ng_df.read_text()
    assert "listen 8080;" in (tmp_path / "ctx-ng" / "noesis-nginx.conf").read_text()


def test_auto_lab_builder_uses_ai_planner_with_self_healing_retry(tmp_path):
    class FakeArchive:
        def materialize(self, source, destination):
            app = Path(destination) / "deploy" / "app"
            app.mkdir(parents=True)
            (app / "app.py").write_text("import os\nflag = open('flag.txt').read()\n")
            (app / "requirements.txt").write_text("flask\n")
            return Path(destination)

    class FakeLabs:
        def __init__(self):
            self.calls = []

        async def build_image(self, live_id, dockerfile, context, *, network, service="web"):
            self.calls.append((service, network))
            if len(self.calls) == 1:
                raise MemoryConflict("First attempt build failure")
            return IMAGE_A

    class FakePlanner:
        def __init__(self):
            self.errors = []

        def available(self):
            return True

        async def plan(self, root, *, challenge_title, previous_error=None):
            self.errors.append(previous_error)
            return AiLabPlan(
                supported=True,
                summary="Single Flask service in deploy/app",
                services=[
                    AiServiceSpec(
                        name="web",
                        runtime="python",
                        source_subdir="deploy/app",
                        port=5000,
                        public=True,
                        entry="app.py",
                        requirements_file="deploy/app/requirements.txt",
                        flag_file="/app/flag.txt",
                    )
                ],
            )

    planner = FakePlanner()
    labs = FakeLabs()
    builder = AutoLabBuilder(FakeArchive(), labs, tmp_path / "builds", planner=planner)
    source = {"revision": "a" * 40, "path": "ctfs/Test/2025/web/app", "title": "Test"}

    async def report(*args):
        pass

    recipe = asyncio.run(builder.build(LIVE_ID, source, report))
    assert isinstance(recipe, DynamicBundleRecipe)
    assert planner.errors == [None, "First attempt build failure"]
    assert len(labs.calls) == 2
    assert recipe.services[0].image == IMAGE_A


def test_dynamic_bundle_launch_and_label_scoped_stop(tmp_path, monkeypatch):
    labs = LocalLabs(tmp_path / "recipes")
    calls = []
    container_base, network = labs.names(LIVE_ID)

    async def check():
        return "rootless"

    async def docker(*args, **kwargs):
        calls.append(args)
        if args[0] == "inspect":
            return json.dumps({
                "Config": {"Labels": {"noesis.live": LIVE_ID}},
                "State": {"Running": True},
                "NetworkSettings": {"Networks": {network: {"IPAddress": "172.25.0.5"}}},
                "Mounts": [{"Type": "tmpfs"}],
            })
        if args[:2] == ("container", "ls"):
            return "deadbeef1234\n"
        return IMAGE_A

    async def forward(live_id, address, port):
        assert (live_id, address, port) == (LIVE_ID, "172.25.0.5", 8080)
        return "http://127.0.0.1:49999"

    monkeypatch.setattr(labs, "check", check)
    monkeypatch.setattr(labs, "_docker", docker)
    monkeypatch.setattr(labs, "_start_forwarder", forward)

    recipe = DynamicBundleRecipe(
        source_revision="a" * 40,
        source_path="ctfs/Test/2025/web/multi",
        summary="Nginx proxy + Node adminbot",
        services=[
            DynamicServiceRecipe(name="adminbot", runtime="node", image=IMAGE_B, port=3000, public=False, receives_flag=True),
            DynamicServiceRecipe(name="nginx", runtime="nginx", image=IMAGE_A, port=8080, public=True, receives_flag=False),
        ],
    )
    url = asyncio.run(labs.launch(LIVE_ID, recipe, "noesis{test_flag}"))
    assert url == "http://127.0.0.1:49999"
    runs = [c for c in calls if c[0] == "run"]
    assert len(runs) == 2
    # Non-public worker starts first and gets flag; public proxy starts last without flag.
    assert any(a == f"{container_base}-adminbot" for a in runs[0])
    assert "FLAG=noesis{test_flag}" in runs[0]
    assert "FLAG=noesis{test_flag}" not in runs[1]
    assert all("--cap-drop=ALL" in r and "--user" in r and "10000:10000" in r for r in runs)

    asyncio.run(labs.stop(LIVE_ID))
    assert any(c[:3] == ("container", "rm", "--force") and c[3] == "deadbeef1234" for c in calls)
