"""Unrestricted AI-driven Docker lab runner for local CTF challenges.

When the learner explicitly approves local Docker execution for an archive CTF,
this runner gives the configured LLM full freedom to inspect/edit the unpacked
challenge workspace and execute `docker` / `docker compose` commands (including
upstream Dockerfiles, Compose stacks, multi-stage builds, root/SUID helpers,
custom browsers, and arbitrary runtimes) to bring the challenge up on localhost.

Invariants preserved without restricting Docker capabilities:
- The generated private flag (`noesis{...}`) is injected via environment /
  placeholder substitution (`__NOESIS_FLAG__`) and scrubbed from every tool
  output and summary so the model never sees the real flag.
- Created resources are tagged/tracked per `live_id` (`noesis.live=<live_id>`
  and `COMPOSE_PROJECT_NAME=noesis-<suffix>`) so Stop, expiration, failure, and
  startup reconciliation tear down everything cleanly without touching unrelated
  host containers.
"""

from __future__ import annotations

import asyncio
import json
import logging
import os
import re
import shutil
import socket
from pathlib import Path
from typing import Awaitable, Callable
from urllib.parse import urlparse

import httpx
from pydantic import BaseModel, ConfigDict, Field
from pydantic_ai import Agent
from pydantic_ai.usage import UsageLimits

from .agent import model_settings_for
from .memory import MemoryConflict
from .providers import ProviderError, get_provider
from .store import ConfigStore

logger = logging.getLogger(__name__)

FLAG_PLACEHOLDER = "__NOESIS_FLAG__"

_PRIORITY_NAMES = (
    "docker-compose",
    "compose",
    "dockerfile",
    "entrypoint",
    "start.sh",
    "run.sh",
    "readme",
    "package.json",
    "requirements.txt",
    "pyproject.toml",
    "go.mod",
    "cargo.toml",
    "composer.json",
    "gemfile",
    "makefile",
    "nginx",
    ".env",
)

_TEXT_EXTENSIONS = {
    ".py", ".js", ".mjs", ".cjs", ".ts", ".jsx", ".tsx", ".php", ".html", ".htm",
    ".css", ".json", ".txt", ".md", ".yml", ".yaml", ".conf", ".ini", ".toml",
    ".cfg", ".sh", ".bash", ".c", ".h", ".cpp", ".cc", ".go", ".rs", ".rb",
    ".java", ".sql", ".xml", ".env", ".dockerfile", ".properties", ".wsgi",
}

_SKIP_DIRS = {".git", "node_modules", "__pycache__", ".venv", "venv", ".mypy_cache"}

ProgressCallback = Callable[[str, str], Awaitable[None]]


class AiManagedLabRecipe(BaseModel):
    """Represents a live CTF already built, started, and verified by the AI runner."""

    model_config = ConfigDict(extra="forbid", frozen=True)
    source_revision: str = Field(pattern=r"^[a-f0-9]{40}$")
    source_path: str
    lab_url: str
    summary: str = Field(min_length=1, max_length=1000)
    compose_project: str
    source: str = "ai_docker"


class AiDockerRunResult(BaseModel):
    model_config = ConfigDict(extra="forbid")
    success: bool = Field(
        description="True once the challenge container(s) are running and reachable on localhost.",
    )
    lab_url: str | None = Field(
        default=None,
        description="Reachable base URL on 127.0.0.1 with port >= 1024, e.g. 'http://127.0.0.1:41234'. Required when success=True.",
    )
    summary: str = Field(
        min_length=1,
        max_length=1000,
        description="Concise summary of the running setup (services, routes, flag wiring), or exact reason if success=False.",
    )
    flag_injected: bool = Field(
        default=True,
        description="True when NoeSIS's private __NOESIS_FLAG__ was wired into the challenge.",
    )


def compose_project_for(live_id: str) -> str:
    suffix = live_id.removeprefix("live_")
    return f"noesis-{suffix[:16]}"


def find_free_port(exclude: set[int] | None = None) -> int:
    blocked = set(exclude or ())
    for _ in range(32):
        with socket.socket(socket.AF_INET, socket.SOCK_STREAM) as sock:
            sock.setsockopt(socket.SOL_SOCKET, socket.SO_REUSEADDR, 1)
            sock.bind(("127.0.0.1", 0))
            port = sock.getsockname()[1]
        if port >= 1024 and port not in blocked:
            return port
    raise MemoryConflict("Could not allocate a free local port for the lab.")


def normalize_loopback_url(raw_url: str, *, forbidden_ports: set[int] | None = None) -> str:
    cleaned = raw_url.strip()
    if not cleaned:
        raise MemoryConflict("AI runner did not return a local lab URL.")
    if not cleaned.startswith(("http://", "https://")):
        cleaned = "http://" + cleaned
    parsed = urlparse(cleaned)
    if parsed.scheme != "http":
        raise MemoryConflict(f"Lab URL must use http:// on localhost (got {raw_url!r}).")
    host = (parsed.hostname or "").lower()
    if host not in {"127.0.0.1", "localhost", "0.0.0.0"}:
        raise MemoryConflict(f"Lab URL must point to localhost (got {raw_url!r}).")
    port = parsed.port
    if port is None or not (1024 <= port <= 65535):
        raise MemoryConflict(f"Lab URL must use a host port between 1024 and 65535 (got {raw_url!r}).")
    if forbidden_ports and port in forbidden_ports:
        raise MemoryConflict(f"Lab URL cannot reuse host port {port} (reserved by NoeSIS).")
    return f"http://127.0.0.1:{port}"


def _scrub(text: str, secret_flag: str) -> str:
    if secret_flag and secret_flag in text:
        return text.replace(secret_flag, FLAG_PLACEHOLDER)
    return text


def _inject(text: str, secret_flag: str) -> str:
    if secret_flag and FLAG_PLACEHOLDER in text:
        return text.replace(FLAG_PLACEHOLDER, secret_flag)
    return text


def _resolve_workspace_path(root: Path, rel_path: str) -> Path:
    cleaned = rel_path.replace("\\", "/").strip()
    if not cleaned or cleaned == ".":
        return root.resolve()
    if cleaned.startswith("/"):
        raise ValueError(f"Path must be relative to the challenge directory: {rel_path!r}")
    candidate = (root / cleaned).resolve()
    root_resolved = root.resolve()
    if candidate != root_resolved and root_resolved not in candidate.parents:
        raise ValueError(f"Path escapes challenge workspace: {rel_path!r}")
    return candidate


def _file_priority(rel_path: str) -> tuple[int, int, str]:
    lower = rel_path.lower()
    name = lower.rsplit("/", 1)[-1]
    for idx, marker in enumerate(_PRIORITY_NAMES):
        if marker in name:
            return (idx, len(rel_path), rel_path)
    return (len(_PRIORITY_NAMES), len(rel_path), rel_path)


def collect_full_snapshot(
    root: Path,
    *,
    secret_flag: str = "",
    max_files: int = 150,
    max_file_bytes: int = 4000,
    max_total_bytes: int = 28000,
) -> str:
    """Build an initial scrubbed snapshot of the unpacked challenge workspace."""
    root = Path(root)
    rel_paths: list[str] = []
    text_candidates: list[tuple[str, Path]] = []

    for path in sorted(root.rglob("*")):
        if path.is_symlink():
            continue
        rel_parts = path.relative_to(root).parts
        if any(part in _SKIP_DIRS or part.startswith(".noesis-") for part in rel_parts):
            continue
        if path.is_file():
            rel = "/".join(rel_parts)
            rel_paths.append(rel)
            lower_name = path.name.lower()
            if (
                path.suffix.lower() in _TEXT_EXTENSIONS
                or lower_name in {"dockerfile", "makefile", "flag", "flag.txt", "gemfile", "procfile"}
                or lower_name.startswith(("dockerfile", "entrypoint", "docker-compose", "compose"))
            ):
                if path.stat().st_size <= 250_000:
                    text_candidates.append((rel, path))

    tree_section = "\n".join(rel_paths[:max_files])
    if len(rel_paths) > max_files:
        tree_section += f"\n... ({len(rel_paths) - max_files} more files omitted)"

    excerpts: list[str] = []
    used = 0
    for rel, path in sorted(text_candidates, key=lambda item: _file_priority(item[0])):
        if used >= max_total_bytes:
            break
        try:
            content = _scrub(path.read_text("utf-8", errors="replace")[:max_file_bytes], secret_flag)
        except OSError:
            continue
        chunk = f"--- {rel} ---\n{content}"
        if used + len(chunk) > max_total_bytes:
            remaining = max_total_bytes - used
            if remaining < 200:
                break
            chunk = chunk[:remaining] + "\n...[truncated]"
        excerpts.append(chunk)
        used += len(chunk)

    return f"FILES ({len(rel_paths)} total):\n{tree_section}\n\nEXCERPTS:\n" + "\n\n".join(excerpts)


def _inject_ownership_label(args: list[str], live_id: str) -> list[str]:
    """Attach `noesis.live=<live_id>` on creation commands without restricting flags."""
    if not args:
        return args
    label_val = f"noesis.live={live_id}"
    if any(arg == label_val or arg == f"--label={label_val}" for arg in args):
        return list(args)

    out = list(args)
    cmd = out[0]
    if cmd in {"run", "create", "build"}:
        out[1:1] = ["--label", label_val]
    elif len(out) >= 2 and cmd == "buildx" and out[1] == "build":
        out[2:2] = ["--label", label_val]
    elif len(out) >= 2 and cmd in {"network", "volume"} and out[1] == "create":
        out[2:2] = ["--label", label_val]
    return out


def _extract_flag_values(args: list[str], short_flag: str, long_flag: str) -> list[str]:
    values: list[str] = []
    idx = 0
    while idx < len(args):
        tok = args[idx]
        if tok in {short_flag, long_flag} and idx + 1 < len(args):
            values.append(args[idx + 1])
            idx += 2
            continue
        if tok.startswith(long_flag + "="):
            values.append(tok.split("=", 1)[1])
        idx += 1
    return values


def _state_file(work_dir: Path) -> Path:
    return work_dir / ".noesis-ai-state.json"


def _load_state(work_dir: Path, live_id: str) -> dict:
    path = _state_file(work_dir)
    if path.is_file():
        try:
            return json.loads(path.read_text("utf-8"))
        except (ValueError, OSError):
            pass
    return {
        "live_id": live_id,
        "projects": [{"project": compose_project_for(live_id), "cwd": str(work_dir)}],
        "images": [],
        "networks": [],
        "volumes": [],
    }


def _save_state(work_dir: Path, state: dict) -> None:
    if not work_dir.exists():
        return
    _state_file(work_dir).write_text(json.dumps(state, indent=2), encoding="utf-8")


async def _exec_docker_raw(
    socket_path: Path,
    args: list[str],
    *,
    cwd: Path | None = None,
    env: dict[str, str] | None = None,
    timeout: int = 480,
    max_output_bytes: int = 512_000,
) -> tuple[int, str, str]:
    process = await asyncio.create_subprocess_exec(
        "docker",
        "--host",
        "unix://" + str(socket_path),
        *args,
        cwd=str(cwd) if cwd else None,
        env=env,
        stdout=asyncio.subprocess.PIPE,
        stderr=asyncio.subprocess.PIPE,
    )

    async def read_tail(stream: asyncio.StreamReader) -> bytes:
        buf = bytearray()
        while chunk := await stream.read(65536):
            buf.extend(chunk)
            if len(buf) > max_output_bytes:
                del buf[: len(buf) - max_output_bytes]
        return bytes(buf)

    try:
        async def collect():
            reads = [
                asyncio.create_task(read_tail(process.stdout)),
                asyncio.create_task(read_tail(process.stderr)),
            ]
            try:
                out_b, err_b = await asyncio.gather(*reads)
                code = await process.wait()
                return code, out_b, err_b
            finally:
                for task in reads:
                    task.cancel()
                await asyncio.gather(*reads, return_exceptions=True)

        code, out_b, err_b = await asyncio.wait_for(collect(), timeout=timeout)
    except BaseException:
        if process.returncode is None:
            try:
                process.kill()
            except ProcessLookupError:
                pass
        await process.communicate()
        raise

    return (
        code,
        out_b.decode("utf-8", errors="replace"),
        err_b.decode("utf-8", errors="replace"),
    )


async def verify_ai_lab_down(work_root: Path, live_id: str, socket_path: Path) -> dict:
    """Check Docker for any lingering containers, networks, or volumes for this lab."""
    work_dir = Path(work_root) / live_id
    state_path = _state_file(work_dir)
    state = _load_state(work_dir, live_id) if state_path.is_file() else {
        "live_id": live_id,
        "projects": [{"project": compose_project_for(live_id), "cwd": str(work_dir)}],
        "images": [],
        "networks": [],
        "volumes": [],
    }
    remaining = {"containers": set(), "networks": set(), "volumes": set()}
    if not socket_path.is_socket():
        return {
            "docker_checked": False,
            "docker_down": True,
            "remaining_containers": [],
            "remaining_networks": [],
            "remaining_volumes": [],
        }

    projects = {compose_project_for(live_id)}
    for entry in state.get("projects", []):
        project = entry.get("project")
        if project and re.fullmatch(r"[a-z0-9][a-z0-9_-]{0,60}", project):
            projects.add(project)

    filters = [f"label=noesis.live={live_id}"] + [
        f"label=com.docker.compose.project={project}" for project in sorted(projects)
    ]
    for flt in filters:
        for kind, key in (("container", "containers"), ("network", "networks"), ("volume", "volumes")):
            ls_args = [kind, "ls", *(["--all"] if kind == "container" else []), "--quiet", "--filter", flt]
            code, out, _ = await _exec_docker_raw(socket_path, ls_args, timeout=20)
            if code != 0:
                raise MemoryConflict(f"Could not verify Docker {kind} cleanup for {live_id}.")
            for rid in out.split():
                if rid:
                    remaining[key].add(rid)

    for net in set(state.get("networks", [])):
        if net and not net.startswith("-"):
            code, out, _ = await _exec_docker_raw(
                socket_path, ["network", "ls", "--quiet", "--filter", f"name=^{net}$"], timeout=20,
            )
            if code == 0:
                for rid in out.split():
                    if rid:
                        remaining["networks"].add(rid)

    for vol in set(state.get("volumes", [])):
        if vol and not vol.startswith("-"):
            code, out, _ = await _exec_docker_raw(
                socket_path, ["volume", "ls", "--quiet", "--filter", f"name=^{vol}$"], timeout=20,
            )
            if code == 0:
                for rid in out.split():
                    if rid:
                        remaining["volumes"].add(rid)

    rc = sorted(remaining["containers"])
    rn = sorted(remaining["networks"])
    rv = sorted(remaining["volumes"])
    return {
        "docker_checked": True,
        "docker_down": not (rc or rn or rv),
        "remaining_containers": rc,
        "remaining_networks": rn,
        "remaining_volumes": rv,
    }


async def cleanup_ai_lab(work_root: Path, live_id: str, socket_path: Path) -> None:
    """Tear down all Docker resources tracked for an AI-managed lab and delete its workdir.

    Always sweeps compose-project and `noesis.live` labels even if `work_dir` was
    already deleted, and cleans tracked custom networks and volumes.
    """
    work_dir = Path(work_root) / live_id
    state_path = _state_file(work_dir)
    has_work = work_dir.exists()
    if not has_work and not socket_path.is_socket():
        return

    state = _load_state(work_dir, live_id) if state_path.is_file() else {
        "live_id": live_id,
        "projects": [{"project": compose_project_for(live_id), "cwd": str(work_dir)}],
        "images": [],
        "networks": [],
        "volumes": [],
    }

    if socket_path.is_socket():
        seen_projects: set[str] = set()
        for entry in state.get("projects", []):
            project = entry.get("project")
            cwd_raw = entry.get("cwd")
            if not project or not re.fullmatch(r"[a-z0-9][a-z0-9_-]{0,60}", project):
                continue
            seen_projects.add(project)
            cwd_path = Path(cwd_raw) if cwd_raw and Path(cwd_raw).is_dir() else None
            compose_files = [
                f for f in entry.get("files", [])
                if f and cwd_path and (cwd_path / f).is_file()
            ]
            down_args = ["compose", "-p", project]
            for cf in compose_files:
                down_args.extend(["-f", cf])
            down_args.extend(["down", "--rmi", "local", "-v", "--remove-orphans"])
            try:
                await _exec_docker_raw(
                    socket_path,
                    down_args,
                    cwd=cwd_path,
                    timeout=90,
                )
            except Exception:
                logger.debug("compose down cleanup skipped/failed for %s", project, exc_info=True)

        # Sweep any leftover compose-labeled containers, networks, and volumes.
        seen_projects.add(compose_project_for(live_id))
        for project in seen_projects:
            for kind, rm_extra in (
                ("container", ["--force"]),
                ("network", []),
                ("volume", ["--force"]),
            ):
                try:
                    ls_args = [kind, "ls", *(["--all"] if kind == "container" else []), "--quiet",
                               "--filter", f"label=com.docker.compose.project={project}"]
                    code, out, _ = await _exec_docker_raw(socket_path, ls_args, timeout=20)
                    if code == 0:
                        for rid in set(out.split()):
                            if rid:
                                await _exec_docker_raw(socket_path, [kind, "rm", *rm_extra, rid], timeout=20)
                except Exception:
                    logger.debug("compose sweep error (%s %s)", kind, project, exc_info=True)

        # Sweep any containers, networks, and volumes labeled with noesis.live=<live_id>.
        for kind, rm_extra in (("container", ["--force"]), ("network", []), ("volume", ["--force"])):
            try:
                ls_args = [kind, "ls", *(["--all"] if kind == "container" else []), "--quiet",
                           "--filter", f"label=noesis.live={live_id}"]
                code, out, _ = await _exec_docker_raw(socket_path, ls_args, timeout=20)
                if code == 0:
                    for rid in set(out.split()):
                        if rid:
                            await _exec_docker_raw(socket_path, [kind, "rm", *rm_extra, rid], timeout=20)
            except Exception:
                logger.debug("label sweep error (%s %s)", kind, live_id, exc_info=True)

        # Remove tracked custom networks and volumes created by `docker network/volume create`.
        for net in set(state.get("networks", [])):
            if net and not net.startswith("-"):
                try:
                    await _exec_docker_raw(socket_path, ["network", "rm", net], timeout=20)
                except Exception:
                    pass
        for vol in set(state.get("volumes", [])):
            if vol and not vol.startswith("-"):
                try:
                    await _exec_docker_raw(socket_path, ["volume", "rm", "--force", vol], timeout=20)
                except Exception:
                    pass

        # Remove tracked image tags built directly via `docker build -t ...`.
        for tag in set(state.get("images", [])):
            if tag and not tag.startswith("-"):
                try:
                    await _exec_docker_raw(socket_path, ["image", "rm", "--force", tag], timeout=20)
                except Exception:
                    pass

    if has_work:
        shutil.rmtree(work_dir, ignore_errors=True)


RUNNER_SYSTEM_PROMPT = """\
You are NoeSIS's autonomous Docker CTF lab runner.
Your job is to take an unpacked CTF challenge directory and get it BUILT, RUNNING,
and VERIFIED LIVE on localhost using Docker / Docker Compose.

You have FULL, UNRESTRICTED freedom with Docker (`run_docker`) and workspace files
(`list_files`, `read_file`, `write_file`, `patch_file`, `check_http`, `allocate_port`).
There are NO artificial template, user, capability, SUID, or Dockerfile restrictions:
- Build and run the challenge's own `Dockerfile` and `docker-compose.yml` directly whenever present!
- Multi-stage builds, `gcc` + SUID `/readflag`, `root` + `gosu`, pinned Chrome for Testing /
  Chromium / Playwright / Selenium, port 80 inside containers, compiled Go/Rust/C/Java/Ruby/PHP/
  Node/Python apps, Nginx proxies, Redis/Postgres/MariaDB/MongoDB, and custom entrypoints are ALL supported.

Follow this workflow:
1. Inspect the provided file snapshot (and call `read_file` / `list_files` if you need more files).
2. Adapt ONLY what is necessary so the challenge runs cleanly on THIS host:
   a. **Host port mapping (CRITICAL):** Bind the public HTTP service to `127.0.0.1:<ASSIGNED_PORT>:<container_port>`.
      NEVER bind host port `8000` (NoeSIS runs on 8000) or `< 1024` on the host!
      Inside the container, keep whatever port the app naturally listens on (e.g. `80` or `8000`),
      and publish it as `127.0.0.1:<ASSIGNED_PORT>:<container_port>`.
   b. **Private flag injection (CRITICAL):** Ensure the challenge uses NoeSIS's private flag
      placeholder `__NOESIS_FLAG__` (NOT an upstream hardcoded dummy flag like `ctf{...}` or `mntcrl{...}`).
      Wherever you write `__NOESIS_FLAG__` in files (`docker-compose.yml`, `.env`, `flag.txt`,
      `Dockerfile`, etc.) or pass it in `run_docker` args (e.g. `-e FLAG=__NOESIS_FLAG__`), NoeSIS
      automatically substitutes the real generated private flag on disk / at runtime while keeping
      it hidden from you. `$NOESIS_FLAG` and `$FLAG` are also exported in the `run_docker` environment.
   c. **Avoid host collisions:** If `docker-compose.yml` sets a hardcoded `container_name:`, remove
      it or prefix it with the assigned Compose project name so it never collides with existing
      containers. Do NOT stop, inspect, or remove unrelated containers on the host.
   d. **Missing handout files:** If a Dockerfile/compose expects a file missing from the handout
      (e.g. `flag.txt`, `.env`), create it with `__NOESIS_FLAG__` or sensible dummy config.
   e. **No Dockerfile present:** Write a clean, faithful `Dockerfile` for the challenge's runtime
      and start it with `docker build` + `docker run -d` (or `docker compose up -d --build`).
3. Build and start detached (`docker compose up -d --build` or `docker build` + `docker run -d ...`).
   Always use `-d` when starting server containers!
4. Verify the lab is actually alive:
   - Check `run_docker(["compose", "ps"])` or `run_docker(["ps", "--filter", "label=noesis.live=<LIVE_ID>"])`.
   - Call `check_http("http://127.0.0.1:<ASSIGNED_PORT>/")` (and if `/` is 404, test an actual app
     route like `/report` or `/login` to confirm the web server is genuinely serving).
   - If a container exited, errored, or is unreachable: read `logs`, diagnose the root cause,
     patch files / rebuild, and re-verify!
5. When verified live, return `AiDockerRunResult` with:
   - `success=True`
   - `lab_url="http://127.0.0.1:<ASSIGNED_PORT>"` (base URL only, no path)
   - `summary`: brief note on what services are running, key routes, and flag wiring.
   Only set `success=False` if the challenge genuinely cannot run even after debugging (e.g.
   missing proprietary binary or unobtainable external infrastructure).
"""


class AiDockerLabRunner:
    """Runs an autonomous PydanticAI agent with full Docker freedom to launch a CTF lab."""

    def __init__(
        self,
        store: ConfigStore | None,
        labs,
        *,
        noesis_port: int = 8000,
    ) -> None:
        self.store = store
        self.labs = labs
        self.noesis_port = noesis_port

    def available(self) -> bool:
        if not self.store:
            return False
        config = self.store.load()
        model_id = config.agent_models.get("archivist") or config.default_model
        if not model_id:
            return False
        try:
            get_provider(config.provider).validate(config.provider_config())
        except ProviderError:
            return False
        return True

    def _build_model_and_settings(self):
        if not self.store:
            raise RuntimeError("No LLM configuration store attached to AiDockerLabRunner.")
        config = self.store.load()
        model_id = config.agent_models.get("archivist") or config.default_model
        if not model_id:
            raise RuntimeError("No model configured for AI Docker lab runner.")
        provider = get_provider(config.provider)
        model = provider.build_model(config.provider_config(), model_id)
        settings = model_settings_for(config, model_id)
        return model, settings

    async def launch_challenge(
        self,
        *,
        live_id: str,
        source: dict,
        work_dir: Path,
        source_root: Path,
        flag: str,
        report: ProgressCallback,
        model_override=None,
    ) -> AiManagedLabRecipe:
        if not self.labs.socket.is_socket():
            raise MemoryConflict("A local Docker runtime is required for challenge preparation.")

        project_name = compose_project_for(live_id)
        assigned_port = find_free_port(exclude={self.noesis_port})
        allocated_ports = {assigned_port}

        state = _load_state(work_dir, live_id)
        state["projects"] = [{"project": project_name, "cwd": str(source_root)}]
        _save_state(work_dir, state)

        if model_override is not None:
            model, settings = model_override, None
        else:
            model, settings = self._build_model_and_settings()

        socket_path = self.labs.socket
        challenge_title = source.get("title") or source.get("path") or "CTF challenge"

        await report("analyzing", f"AI is inspecting {challenge_title} and preparing Docker…")

        agent: Agent[None, AiDockerRunResult] = Agent(
            model,
            output_type=AiDockerRunResult,
            system_prompt=RUNNER_SYSTEM_PROMPT,
            model_settings=settings,
        )

        @agent.tool_plain
        async def list_files(subdir: str = ".") -> str:
            """List files inside the unpacked challenge workspace."""
            try:
                target = _resolve_workspace_path(source_root, subdir)
            except ValueError as exc:
                return f"ERROR: {exc}"
            if not target.exists():
                return f"ERROR: Directory not found: {subdir}"
            if not target.is_dir():
                return f"ERROR: Not a directory: {subdir}"
            entries: list[str] = []
            for p in sorted(target.rglob("*")):
                if p.is_symlink():
                    continue
                rel_parts = p.relative_to(source_root).parts
                if any(part in _SKIP_DIRS or part.startswith(".noesis-") for part in rel_parts):
                    continue
                if p.is_file():
                    entries.append(f"{'/'.join(rel_parts)} ({p.stat().st_size} bytes)")
                if len(entries) >= 300:
                    entries.append("... (truncated at 300 files)")
                    break
            return "\n".join(entries) if entries else "(empty directory)"

        @agent.tool_plain
        async def read_file(path: str, max_bytes: int = 16000) -> str:
            """Read a text file from the challenge workspace (private flag is scrubbed)."""
            try:
                target = _resolve_workspace_path(source_root, path)
            except ValueError as exc:
                return f"ERROR: {exc}"
            if not target.is_file():
                return f"ERROR: File not found: {path}"
            limit = max(256, min(int(max_bytes), 64000))
            try:
                raw = target.read_text("utf-8", errors="replace")
            except OSError as exc:
                return f"ERROR reading {path}: {exc}"
            truncated = len(raw) > limit
            content = _scrub(raw[:limit], flag)
            if truncated:
                content += f"\n... [truncated, total {len(raw)} chars]"
            return content

        @agent.tool_plain
        async def write_file(path: str, content: str) -> str:
            """Create or overwrite a file in the challenge workspace. `__NOESIS_FLAG__` is replaced with the private flag."""
            try:
                target = _resolve_workspace_path(source_root, path)
            except ValueError as exc:
                return f"ERROR: {exc}"
            if target.name.startswith(".noesis-"):
                return "ERROR: Reserved internal metadata filename."
            target.parent.mkdir(parents=True, exist_ok=True)
            data = _inject(content, flag)
            target.write_text(data, encoding="utf-8")
            if target.suffix.lower() in {".sh", ".bash"} or data.startswith("#!"):
                target.chmod(0o755)
            else:
                target.chmod(0o644)
            return f"Wrote {path} ({len(data)} bytes)."

        @agent.tool_plain
        async def patch_file(path: str, old_text: str, new_text: str) -> str:
            """Replace exact `old_text` with `new_text` in a workspace file."""
            try:
                target = _resolve_workspace_path(source_root, path)
            except ValueError as exc:
                return f"ERROR: {exc}"
            if not target.is_file():
                return f"ERROR: File not found: {path}"
            current = target.read_text("utf-8", errors="replace")
            old_injected = _inject(old_text, flag)
            new_injected = _inject(new_text, flag)
            if old_injected in current:
                updated = current.replace(old_injected, new_injected, 1)
            elif old_text in current:
                updated = current.replace(old_text, new_injected, 1)
            else:
                return f"ERROR: Target text not found in {path}."
            target.write_text(updated, encoding="utf-8")
            return f"Patched {path}."

        @agent.tool_plain
        async def allocate_port() -> int:
            """Allocate another free localhost TCP port (>= 1024) if the challenge needs multiple ports."""
            port = find_free_port(exclude=allocated_ports | {self.noesis_port})
            allocated_ports.add(port)
            return port

        @agent.tool_plain
        async def run_docker(args: list[str], cwd: str = ".", timeout: int = 480) -> str:
            """Execute any `docker` or `docker compose` command with full Docker freedom."""
            cleaned = [str(a) for a in args if str(a) != ""]
            if cleaned and cleaned[0] == "docker":
                cleaned = cleaned[1:]
            if not cleaned:
                return "ERROR: No docker arguments provided."

            try:
                run_cwd = _resolve_workspace_path(source_root, cwd)
            except ValueError as exc:
                return f"ERROR: {exc}"
            if not run_cwd.is_dir():
                return f"ERROR: Working directory not found: {cwd}"

            # Report helpful live stage updates to the learner UI.
            subcmd = cleaned[0]
            sub2 = cleaned[1] if len(cleaned) > 1 else ""
            if subcmd in {"build", "buildx"} or (subcmd == "compose" and any(t in cleaned for t in ("build", "--build"))):
                await report("building", f"AI running: docker {' '.join(cleaned[:5])}…")
            elif subcmd in {"run", "start"} or (subcmd == "compose" and "up" in cleaned):
                await report("launching", f"AI running: docker {' '.join(cleaned[:5])}…")
            else:
                await report("analyzing", f"AI inspecting Docker: docker {' '.join(cleaned[:4])}")

            # Inject ownership labels on creation commands and track resources for cleanup.
            exec_args = _inject_ownership_label(cleaned, live_id)
            exec_args = [_inject(tok, flag) for tok in exec_args]

            # Track compose project / tags / networks / volumes in persistent state file.
            state_changed = False
            if subcmd == "compose":
                explicit_projects = _extract_flag_values(cleaned, "-p", "--project-name")
                proj = explicit_projects[0] if explicit_projects else project_name
                explicit_files = _extract_flag_values(cleaned, "-f", "--file")
                entry = {"project": proj, "cwd": str(run_cwd), "files": explicit_files}
                if entry not in state["projects"]:
                    state["projects"].append(entry)
                    state_changed = True
            elif subcmd in {"build", "buildx"}:
                for tag in _extract_flag_values(cleaned, "-t", "--tag"):
                    if tag not in state["images"]:
                        state["images"].append(tag)
                        state_changed = True
            elif subcmd == "network" and sub2 == "create" and len(cleaned) >= 3:
                net_name = cleaned[-1]
                if not net_name.startswith("-") and net_name not in state["networks"]:
                    state["networks"].append(net_name)
                    state_changed = True
            elif subcmd == "volume" and sub2 == "create" and len(cleaned) >= 3:
                vol_name = cleaned[-1]
                if not vol_name.startswith("-") and vol_name not in state["volumes"]:
                    state["volumes"].append(vol_name)
                    state_changed = True
            if state_changed:
                _save_state(work_dir, state)

            env = {
                **os.environ,
                "COMPOSE_PROJECT_NAME": project_name,
                "NOESIS_FLAG": flag,
                "FLAG": flag,
            }
            bounded_timeout = max(10, min(int(timeout), 600))
            try:
                code, stdout, stderr = await _exec_docker_raw(
                    socket_path,
                    exec_args,
                    cwd=run_cwd,
                    env=env,
                    timeout=bounded_timeout,
                )
            except asyncio.TimeoutError:
                return (
                    f"ERROR: docker {' '.join(cleaned[:4])} timed out after {bounded_timeout}s. "
                    "(Tip: always pass `-d` to `docker run` or `docker compose up -d` for servers.)"
                )

            out_clean = _scrub(stdout, flag)
            err_clean = _scrub(stderr, flag)
            # Keep last 8000 chars of combined output so build/error tail is always visible.
            out_tail = out_clean[-6000:] if len(out_clean) > 6000 else out_clean
            err_tail = err_clean[-6000:] if len(err_clean) > 6000 else err_clean
            parts = [f"EXIT CODE: {code}"]
            if out_tail.strip():
                parts.append(f"STDOUT:\n{out_tail.strip()}")
            if err_tail.strip():
                parts.append(f"STDERR:\n{err_tail.strip()}")
            return "\n\n".join(parts)

        @agent.tool_plain
        async def check_http(
            url: str,
            method: str = "GET",
            body: str | None = None,
            headers: dict[str, str] | None = None,
        ) -> str:
            """Send an HTTP probe to a localhost lab URL to verify the challenge is responding."""
            try:
                parsed = urlparse(url.strip())
                host = (parsed.hostname or "").lower()
                if parsed.scheme != "http" or host not in {"127.0.0.1", "localhost"}:
                    return "ERROR: check_http only allows http://127.0.0.1:<port> or http://localhost:<port>."
                target_url = url.strip().replace("://localhost", "://127.0.0.1", 1)
                await report("launching", f"AI verifying {target_url}…")
                async with httpx.AsyncClient(timeout=8.0, follow_redirects=False, trust_env=False) as client:
                    resp = await client.request(
                        method.upper(),
                        target_url,
                        headers=headers or {},
                        content=body.encode("utf-8") if body is not None else None,
                    )
                hdr_lines = "\n".join(f"{k}: {v}" for k, v in list(resp.headers.items())[:20])
                text = _scrub(resp.text[:2000], flag)
                return f"HTTP {resp.status_code} {resp.reason_phrase}\n{hdr_lines}\n\n{text}"
            except httpx.HTTPError as exc:
                return f"HTTP ERROR: {type(exc).__name__}: {exc}"

        snapshot = collect_full_snapshot(source_root, secret_flag=flag)
        user_prompt = (
            f"Challenge: {challenge_title}\n"
            f"Archive path: {source.get('path', '')}\n"
            f"Assigned host port: {assigned_port} (expose public HTTP service on 127.0.0.1:{assigned_port})\n"
            f"Reserved NoeSIS port (DO NOT BIND): {self.noesis_port}\n"
            f"Compose project name: {project_name}\n"
            f"Ownership label: noesis.live={live_id}\n"
            f"Flag placeholder: {FLAG_PLACEHOLDER}\n\n"
            f"{snapshot}"
        )

        try:
            result = await agent.run(
                user_prompt,
                usage_limits=UsageLimits(
                    request_limit=25,
                    tool_calls_limit=40,
                    output_tokens_limit=32000,
                ),
            )
        except asyncio.CancelledError:
            raise
        except MemoryConflict:
            raise
        except Exception as exc:
            detail = _scrub(str(exc), flag).strip()
            raise MemoryConflict(
                f"AI Docker runner failed ({type(exc).__name__})"
                + (f": {detail[:400]}" if detail else ".")
            ) from None
        outcome = result.output
        clean_summary = _scrub(outcome.summary, flag)[:1000]
        if not outcome.success:
            raise MemoryConflict(clean_summary or "AI Docker runner could not start this challenge.")
        if not outcome.lab_url:
            raise MemoryConflict("AI Docker runner reported success without returning a local lab URL.")
        lab_url = normalize_loopback_url(outcome.lab_url, forbidden_ports={self.noesis_port})

        return AiManagedLabRecipe(
            source_revision=source["revision"],
            source_path=source["path"],
            lab_url=lab_url,
            summary=clean_summary,
            compose_project=project_name,
        )
