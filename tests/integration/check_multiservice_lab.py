"""Opt-in real Docker integration. Never imported by the default unit suite.

Usage:
  uv run python tests/integration/check_multiservice_lab.py --allow-untrusted-build --allow-rootful

All learner state is disposable. This test uses a database fixture to exercise
the flag path; it does not implement or demonstrate a challenge exploit.
"""

import argparse
import asyncio
import json
import tempfile
import time
import uuid
from pathlib import Path

import httpx

from noesis.archive import REPOSITORY
from noesis.challenges import content_hash
from noesis.evidence import LearningEvidence, learner_operation
from noesis.lab_adapters import CACHE_PATH, CACHE_REVISION
from noesis.memory import MemoryGateway


async def check(allow_rootful):
    started = time.monotonic()
    temporary = Path("/tmp/opencode")
    root = Path(tempfile.mkdtemp(prefix="noesis-multiservice-", dir=temporary if temporary.is_dir() else None))
    learning = LearningEvidence(MemoryGateway(root / "learner.db"))
    lives = learning.lives
    lives.labs.allow_rootful = allow_rootful
    await lives.labs.check()
    source = {
        "repository": REPOSITORY, "revision": CACHE_REVISION, "path": CACHE_PATH,
        "title": "cache it to win iti", "description": "Disposable pinned-adapter integration.",
        "source_url": f"{REPOSITORY}/tree/{CACHE_REVISION}/{CACHE_PATH}",
        "source_identity_hash": content_hash({"repository": REPOSITORY, "revision": CACHE_REVISION, "path": CACHE_PATH}),
        "source_files": ["README.md", "cache-it-to-win-it.zip"],
    }
    source["snapshot_hash"] = content_hash(source)
    # Exercise the real source builder and runtime without a discovery/model call.
    lives.archive.search = lambda query, limit: {"entries": [source], "revision": CACHE_REVISION}
    lives.research.enrich = lambda topic, entries: (entries, {})
    sid = learning.memory.create_session("Disposable multi-service integration")["id"]
    with learner_operation(learning.memory, sid, "search_ctf_archive"):
        candidate = (await lives.search(sid, {"query": "cache", "skill_id": "web.http"}))["entries"][0]
    with learner_operation(learning.memory, sid, "select_archive_ctf"):
        ctf = lives.select(sid, {
            "request_id": "integration", "candidate_id": candidate["id"], "authorized": True,
            "prepare_lab": True, "acknowledge_untrusted_build": True, "acknowledge_rootful": allow_rootful,
        })
    print("Disposable learner data:", root, flush=True)
    try:
        with learner_operation(learning.memory, sid, "launch_live_ctf"):
            running = await lives.prepare(sid, ctf["id"], {
                "request_id": "integration", "acknowledge_local_execution": True,
                "acknowledge_untrusted_build": True, "acknowledge_rootful": allow_rootful,
            })
        assert running["lab_status"] == "running" and len(running["topology"]["components"]) == 3
        container, network = lives.labs.names(ctf["id"])
        for name in (container, container + "-redis", container + "-db"):
            details = json.loads(await lives.labs._docker("inspect", "--format", "{{json .}}", name))
            assert details["Config"]["User"] == "10000:10000"
            assert details["HostConfig"]["ReadonlyRootfs"] and not details["HostConfig"]["Privileged"]
            assert all(m["Type"] == "tmpfs" for m in details["Mounts"])
            assert not details["HostConfig"]["PortBindings"]
        detail = json.loads(await lives.labs._docker("network", "inspect", "--format", "{{json .}}", network))
        assert detail["Internal"]
        print("PASS: three non-root/read-only containers, tmpfs data, internal-only network", flush=True)
        async with httpx.AsyncClient(timeout=20, trust_env=False) as client:
            homepage = await client.get(running["lab_url"])
            assert homepage.status_code == 200 and "unique account" in homepage.text
            account = homepage.cookies["id"]
            first = await client.get(running["lab_url"] + "/check", params={"uuid": account})
            cached = await client.get(running["lab_url"] + "/check", params={"uuid": account})
            assert first.status_code == 200 and first.headers["X-Cached"] == "MISS"
            assert cached.headers["X-Cached"] == "HIT" and cached.text == first.text
            print("PASS: real Flask/MariaDB account creation and Redis MISS/HIT", flush=True)
            fixture_account = str(uuid.uuid4())
            seed = (
                "import mariadb,os,sys;"
                "db=mariadb.connect(host=os.environ['DATABASE_HOST'],user=os.environ['DATABASE_USER'],"
                "password=os.environ['DATABASE_PASSWORD'],database=os.environ['DATABASE_NAME']);"
                "cur=db.cursor();cur.execute('INSERT INTO users VALUES (?, ?)',(sys.argv[1],100));db.commit()"
            )
            await lives.labs._docker("exec", container, "python", "-c", seed, fixture_account)
            response = await client.get(running["lab_url"] + "/check", params={"uuid": fixture_account})
            flag = response.text.split("FLAG! ", 1)[1]
            assert flag.startswith("noesis{") and flag not in json.dumps(lives.state(sid))
            with learner_operation(learning.memory, sid, "submit_live_flag"):
                assert lives.submit_flag(sid, ctf["id"], {"request_id": "flag-check", "flag": flag})["correct"]
            print("PASS: runtime flag path and private verifier (admin test fixture)", flush=True)
    finally:
        with learner_operation(learning.memory, sid, "stop_live_ctf"):
            stopped = await lives.stop(sid, ctf["id"])
        assert stopped["lab_status"] == "stopped" and not lives.labs.forwards
        assert not list((root / "builds").iterdir())
        # Verify actual daemon resources, not just database bookkeeping.
        for kind in ("container", "network", "image"):
            resources = await lives.labs._docker(
                kind, "ls", *(["--all"] if kind == "container" else []),
                "--quiet", "--filter", f"label=noesis.live={ctf['id']}",
            )
            assert not resources.strip(), f"Owned {kind} cleanup was not confirmed."
        print("PASS: all owned containers, network, images, relay and staging cleaned up", flush=True)
    print(f"Integration passed in {time.monotonic() - started:.1f}s", flush=True)


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--allow-untrusted-build", action="store_true",
                        help="Explicitly approve downloading/building/running the pinned CTF.")
    parser.add_argument("--allow-rootful", action="store_true",
                        help="Explicitly acknowledge the rootful Docker isolation trade-off.")
    args = parser.parse_args()
    if not args.allow_untrusted_build:
        parser.error("--allow-untrusted-build is required; use a disposable VM for hostile archives.")
    asyncio.run(check(args.allow_rootful))
