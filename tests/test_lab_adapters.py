"""Closed multi-service adapters: immutable identity, isolation and cleanup."""

import asyncio
import hashlib
import json
from pathlib import Path

import pytest

from noesis.auto_labs import AutoLabBuilder
from noesis.lab_adapters import (
    CACHE_ADAPTER, CACHE_HASHES, CACHE_PATH, CACHE_REVISION, DB_DOCKERFILE, REDIS_DOCKERFILE,
    adapter_description, build_cache_adapter, verify_cache_source,
)
from noesis.labs import BundleRecipe, LabRecipe, LocalLabs
from noesis.memory import MemoryConflict

LIVE_ID = "live_" + "a" * 32
SOURCE = {"path": CACHE_PATH, "revision": CACHE_REVISION}
IMAGE = "sha256:" + "b" * 64


def bundle():
    return BundleRecipe(
        adapter_id=CACHE_ADAPTER, db_image=IMAGE, redis_image=IMAGE,
        web=LabRecipe(
            source_path=CACHE_PATH, source_revision=CACHE_REVISION, image=IMAGE,
            port=5000, user="10000:10000", flag_environment="FLAG",
            flag_contract="reads_generated_flag_environment",
            runtime_reviewed=True, licensing_reviewed=False, source="auto_profile",
            review_notes="Unit test of the closed reviewed adapter topology.",
        ),
    )


def test_adapter_only_matches_exact_reviewed_revision_and_path():
    public = adapter_description(SOURCE)
    assert public["id"] == CACHE_ADAPTER
    assert len(public["components"]) == 3
    assert [c["name"] for c in public["components"] if c["public"]] == ["web"]
    assert public["difficulty"] == "not_calibrated"
    assert adapter_description(SOURCE | {"revision": "f" * 40}) is None
    assert adapter_description(SOURCE | {"path": "ctfs/Fake/2026/web/test"}) is None
    assert "password" not in json.dumps(public).casefold()


def test_bundle_rejects_arbitrary_images_topologies_and_execution_options():
    data = bundle().model_dump()
    for modified in (
        data | {"adapter_id": "run-anything"},
        data | {"db_image": "mariadb:latest"},
        data | {"mounts": ["/:/host"]},
        data | {"web": data["web"] | {"source_path": "ctfs/Fake/2026/web/test"}},
        data | {"web": data["web"] | {"port": 80}},
        data | {"web": data["web"] | {"command": ["sh"]}},
        data | {"web": data["web"] | {"read_only": False}},
    ):
        with pytest.raises(ValueError):
            BundleRecipe.model_validate(modified)


@pytest.fixture
def reviewed_source(tmp_path, monkeypatch):
    root = tmp_path / "source"
    root.mkdir()
    hashes = {}
    for name in CACHE_HASHES:
        content = ("unit fixture: " + name).encode()
        (root / name).write_bytes(content)
        hashes[name] = hashlib.sha256(content).hexdigest()
    monkeypatch.setattr("noesis.lab_adapters.CACHE_HASHES", hashes)
    return root


def test_adapter_source_integrity_fails_closed(reviewed_source):
    verify_cache_source(reviewed_source)
    (reviewed_source / "app.py").write_text("modified app")
    with pytest.raises(MemoryConflict, match="integrity"):
        verify_cache_source(reviewed_source)


def test_adapter_rejects_unreviewed_files_and_symlinks(reviewed_source, tmp_path):
    (reviewed_source / "unexpected.sh").write_text("unreviewed")
    with pytest.raises(MemoryConflict, match="layout"):
        verify_cache_source(reviewed_source)
    (reviewed_source / "unexpected.sh").unlink()
    (reviewed_source / "app.py").unlink()
    (reviewed_source / "app.py").symlink_to(tmp_path / "outside")
    with pytest.raises(MemoryConflict, match="integrity"):
        verify_cache_source(reviewed_source)


def test_adapter_builds_three_fixed_contexts_never_upstream_commands(reviewed_source, tmp_path):
    calls, stages = [], []
    class Labs:
        async def build_image(self, live_id, dockerfile, context, *, network, service):
            assert live_id == LIVE_ID
            text = dockerfile.read_text()
            assert "unit fixture" not in text
            assert not (context / "docker-compose.yaml").exists()
            calls.append((service, text, network))
            return IMAGE
    async def report(stage, message):
        stages.append(stage)
    result = asyncio.run(build_cache_adapter(LIVE_ID, SOURCE, reviewed_source, tmp_path, Labs(), report))
    assert isinstance(result, BundleRecipe)
    assert result.source == CACHE_ADAPTER
    assert [c[0] for c in calls] == ["web", "db", "redis"]
    assert [c[2] for c in calls] == ["default", "none", "none"]
    assert all("USER 10000:10000" in c[1] for c in calls)
    assert "COPY init.sql" in DB_DOCKERFILE and "--appendonly" in REDIS_DOCKERFILE
    assert stages == ["building", "building", "building", "starting"]


def test_builder_routes_pinned_adapter_before_generic_runtime_detection(reviewed_source, tmp_path, monkeypatch):
    class Archive:
        def materialize(self, source, destination):
            return reviewed_source
    async def build(*args):
        return bundle()
    async def report(*args):
        pass
    monkeypatch.setattr("noesis.auto_labs.build_cache_adapter", build)
    builder = AutoLabBuilder(Archive(), None, tmp_path / "builds")
    assert isinstance(asyncio.run(builder.build(LIVE_ID, SOURCE, report)), BundleRecipe)
    with pytest.raises(MemoryConflict, match="reviewed"):
        asyncio.run(builder.build(LIVE_ID, SOURCE | {"revision": "f" * 40}, report))
    assert not list((tmp_path / "builds").iterdir())


def test_bundle_runtime_keeps_dependencies_private_and_flag_only_in_web(tmp_path, monkeypatch):
    labs = LocalLabs(tmp_path / "recipes")
    calls, progress = [], []
    container, network = labs.names(LIVE_ID)
    async def check():
        return "rootless"
    async def docker(*args, **kwargs):
        calls.append(args)
        if args[0] == "inspect":
            return json.dumps({
                "Config": {"Labels": {"noesis.live": LIVE_ID}}, "State": {"Running": True},
                "NetworkSettings": {"Networks": {network: {"IPAddress": "172.22.0.2"}}},
                "Mounts": [{"Type": "tmpfs"}],
            })
        return IMAGE
    async def ready(name, kind):
        progress.append(kind)
    async def forward(live_id, address, port):
        assert (live_id, address, port) == (LIVE_ID, "172.22.0.2", 5000)
        return "http://127.0.0.1:43210"
    async def report(*args):
        pass
    monkeypatch.setattr(labs, "check", check)
    monkeypatch.setattr(labs, "_docker", docker)
    monkeypatch.setattr(labs, "_wait_dependency", ready)
    monkeypatch.setattr(labs, "_start_forwarder", forward)
    result = asyncio.run(labs.launch(LIVE_ID, bundle(), "PRIVATE_TEST_FLAG", on_progress=report))
    assert result == "http://127.0.0.1:43210"
    runs = [call for call in calls if call[0] == "run"]
    assert len(runs) == 3 and progress == ["db", "redis"]
    for run in runs:
        assert all(flag in run for flag in (
            "--read-only", "--cap-drop=ALL", "--security-opt=no-new-privileges:true",
            "--pull=never", "--user", "10000:10000", "--restart=no", "--log-driver=none",
        ))
        assert not any(flag in run for flag in ("--publish", "--volume", "--privileged", "--pid=host"))
        assert run[run.index("--network") + 1] == network
    assert all("PRIVATE_TEST_FLAG" not in " ".join(run) for run in runs[:2])
    assert "FLAG=PRIVATE_TEST_FLAG" in runs[2]
    assert "--memory=512m" in runs[0] and "--memory=128m" in runs[1]
    assert any(a.startswith("/var/lib/mysql:") for a in runs[0])


@pytest.mark.parametrize("failure", ["readiness", "cancel", "mount"])
def test_bundle_partial_launch_cleanup_covers_all_owned_services(tmp_path, monkeypatch, failure):
    labs = LocalLabs(tmp_path / "recipes")
    stopped, calls = [], []
    async def check():
        return "rootless"
    async def docker(*args, **kwargs):
        calls.append(args)
        if args[0] == "inspect":
            return json.dumps({
                "Config": {"Labels": {"noesis.live": LIVE_ID}}, "State": {"Running": True},
                "Mounts": [{"Type": "bind"}],
            })
        return IMAGE
    async def ready(*args):
        if failure == "cancel":
            raise asyncio.CancelledError()
        if failure == "readiness":
            raise MemoryConflict("Dependency is not ready.")
    async def stop(live_id):
        stopped.append(live_id)
    monkeypatch.setattr(labs, "check", check)
    monkeypatch.setattr(labs, "_docker", docker)
    monkeypatch.setattr(labs, "_wait_dependency", ready)
    monkeypatch.setattr(labs, "stop", stop)
    with pytest.raises(asyncio.CancelledError if failure == "cancel" else MemoryConflict):
        asyncio.run(labs.launch(LIVE_ID, bundle(), "PRIVATE_TEST_FLAG"))
    assert stopped == [LIVE_ID]


def test_stop_recovers_all_three_names_without_an_in_memory_plan(tmp_path, monkeypatch):
    labs = LocalLabs(tmp_path / "recipes")
    calls = []
    async def docker(*args):
        calls.append(args)
        if args[1] == "ls" and args[0] in {"container", "network"}:
            return "owned-id"
        return ""
    monkeypatch.setattr(labs, "_docker", docker)
    asyncio.run(labs.stop(LIVE_ID))
    listing = [call for call in calls if call[1] == "ls" and call[0] in {"container", "network"}]
    assert len(listing) == 5
    assert all(f"label=noesis.live={LIVE_ID}" in call for call in listing)
    assert any(any("-db$" in arg for arg in call) for call in listing)
    assert any(any("-redis$" in arg for arg in call) for call in listing)
