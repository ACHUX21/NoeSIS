"""AI-driven, schema-validated planner for isolated local CTF lab builds.

The configured LLM inspects a redacted snapshot of an unpacked archive challenge
(file tree, configs, entrypoints) and returns a strict `AiLabPlan`. Upstream
Dockerfiles, Compose files, and shell commands are NEVER executed directly—only
NoeSIS's own non-root Dockerfile templates and allowlisted executable names are
built and run inside hardened containers.
"""

from __future__ import annotations

import logging
import re
from pathlib import Path
from typing import Literal

from pydantic import BaseModel, ConfigDict, Field, field_validator, model_validator
from pydantic_ai import Agent
from pydantic_ai.usage import UsageLimits

from .agent import model_settings_for
from .providers import ProviderError, get_provider
from .store import ConfigStore

logger = logging.getLogger(__name__)

ALLOWED_BINARIES = frozenset({
    "python",
    "python3",
    "uvicorn",
    "gunicorn",
    "flask",
    "node",
    "php",
    "nginx",
})

_SAFE_NAME_RE = re.compile(r"^[a-z][a-z0-9-]{0,24}$")
_SAFE_ENV_KEY_RE = re.compile(r"^[A-Z][A-Z0-9_]{0,40}$")
_PRIORITY_NAMES = (
    "dockerfile",
    "compose",
    "package.json",
    "requirements.txt",
    "pyproject.toml",
    "nginx",
    "readme",
)
_TEXT_EXTENSIONS = {
    ".py", ".js", ".mjs", ".cjs", ".ts", ".php", ".html", ".htm",
    ".json", ".txt", ".md", ".yml", ".yaml", ".conf", ".ini", ".toml", ".cfg",
}
_SKIP_DIRS = {".git", "node_modules", "__pycache__", ".venv", "venv", "dist", "build"}


def _check_safe_relpath(value: str, *, allow_dot: bool = False) -> str:
    cleaned = value.replace("\\", "/").strip()
    if allow_dot and cleaned in {"", "."}:
        return "."
    if not cleaned or cleaned.startswith("/") or any(ord(ch) < 32 for ch in cleaned):
        raise ValueError(f"Unsafe relative path: {value!r}")
    parts = cleaned.split("/")
    if any(part in {"", ".."} for part in parts):
        raise ValueError(f"Unsafe relative path: {value!r}")
    return "/".join(parts)


class AiServiceSpec(BaseModel):
    model_config = ConfigDict(extra="forbid")

    name: str = Field(description="Lowercase DNS-safe service name, e.g. 'web', 'app', 'adminbot', 'nginx', 'redis', 'db'.")
    runtime: Literal["python", "node", "php", "nginx", "static", "redis", "mariadb", "postgres"]
    source_subdir: str = Field(
        default=".",
        description="Relative directory inside the challenge root containing this service's source code (use '.' for root).",
    )
    port: int | None = Field(
        default=None,
        ge=1024,
        le=65535,
        description="Listening TCP port >= 1024 (required when public=True; containers run as non-root).",
    )
    public: bool = Field(
        default=False,
        description="True for the single HTTP entrypoint exposed to the learner on loopback.",
    )
    entry: str | None = Field(
        default=None,
        description="Relative entrypoint file inside source_subdir (e.g. 'app.py', 'src/app.py', 'adminbot.js').",
    )
    command: list[str] | None = Field(
        default=None,
        max_length=16,
        description="Optional explicit argv starting with an allowed binary (python, python3, uvicorn, gunicorn, flask, node, php, nginx). Never sh/bash.",
    )
    requirements_file: str | None = Field(
        default=None,
        description="Optional relative path to requirements.txt inside the challenge root or source_subdir.",
    )
    nginx_conf_file: str | None = Field(
        default=None,
        description="Relative path to nginx.conf when runtime='nginx'.",
    )
    browser: bool = Field(
        default=False,
        description="True when this service needs Chromium/Puppeteer/Playwright/Selenium.",
    )
    env: dict[str, str] = Field(
        default_factory=dict,
        description="Non-secret environment variables (e.g. internal service URLs like ADMINBOT_URL='http://adminbot:3000').",
    )
    flag_env: str = Field(
        default="FLAG",
        pattern=r"^[A-Z][A-Z0-9_]{0,40}$",
        description="Environment variable name receiving the generated private flag.",
    )
    flag_file: str | None = Field(
        default=None,
        description="Optional container path under /app/ or /tmp/ where the generated flag should be written (e.g. '/app/flag.txt').",
    )
    receives_flag: bool = Field(
        default=True,
        description="Whether this service should receive the generated private flag.",
    )

    @field_validator("name")
    @classmethod
    def valid_name(cls, value: str) -> str:
        if not _SAFE_NAME_RE.fullmatch(value):
            raise ValueError("Service name must be lowercase alphanumeric/hyphen (max 25 chars).")
        return value

    @field_validator("source_subdir")
    @classmethod
    def valid_subdir(cls, value: str) -> str:
        return _check_safe_relpath(value, allow_dot=True)

    @field_validator("entry", "requirements_file", "nginx_conf_file")
    @classmethod
    def valid_rel_file(cls, value: str | None) -> str | None:
        if value is None or not value.strip():
            return None
        return _check_safe_relpath(value, allow_dot=False)

    @field_validator("command")
    @classmethod
    def valid_command(cls, value: list[str] | None) -> list[str] | None:
        if value is None:
            return None
        if not value:
            return None
        first = value[0].strip()
        if first not in ALLOWED_BINARIES:
            raise ValueError(f"Executable {first!r} is not allowed; use one of {sorted(ALLOWED_BINARIES)}.")
        for token in value:
            if not token or len(token) > 200 or any(ord(ch) < 32 for ch in token):
                raise ValueError("Invalid command argument.")
        return value

    @field_validator("env")
    @classmethod
    def valid_env(cls, value: dict[str, str]) -> dict[str, str]:
        if len(value) > 20:
            raise ValueError("Too many environment variables (max 20).")
        cleaned: dict[str, str] = {}
        for key, val in value.items():
            if not _SAFE_ENV_KEY_RE.fullmatch(key):
                raise ValueError(f"Invalid env var name: {key!r}")
            if len(val) > 500 or any(ord(ch) < 32 for ch in val):
                raise ValueError(f"Invalid env var value for {key!r}")
            cleaned[key] = val
        return cleaned

    @field_validator("flag_file")
    @classmethod
    def valid_flag_file(cls, value: str | None) -> str | None:
        if value is None or not value.strip():
            return None
        cleaned = value.strip()
        if not (cleaned.startswith("/app/") or cleaned.startswith("/tmp/")):
            raise ValueError("flag_file must be inside /app/ or /tmp/.")
        if ".." in cleaned.split("/") or any(ord(ch) < 32 for ch in cleaned):
            raise ValueError("Unsafe flag_file path.")
        return cleaned


class AiLabPlan(BaseModel):
    model_config = ConfigDict(extra="forbid")

    supported: bool = Field(
        description="True if this challenge can be built and run as 1-4 isolated local services."
    )
    summary: str = Field(
        min_length=1,
        max_length=600,
        description="Brief explanation of the planned topology, or exact reason it cannot run locally offline.",
    )
    services: list[AiServiceSpec] = Field(
        default_factory=list,
        max_length=4,
    )

    @model_validator(mode="after")
    def check_topology(self) -> "AiLabPlan":
        if not self.supported:
            return self
        if not self.services:
            raise ValueError("supported=True requires at least one service.")
        names = [svc.name for svc in self.services]
        if len(set(names)) != len(names):
            raise ValueError("Service names must be unique.")
        public_services = [svc for svc in self.services if svc.public]
        if len(public_services) != 1:
            raise ValueError("Exactly one service must have public=True.")
        if public_services[0].port is None:
            raise ValueError("The public service must specify a port >= 1024.")
        return self


def _file_priority(rel_path: str) -> tuple[int, int, str]:
    lower = rel_path.lower()
    name = lower.rsplit("/", 1)[-1]
    for idx, marker in enumerate(_PRIORITY_NAMES):
        if marker in name:
            return (idx, len(rel_path), rel_path)
    return (len(_PRIORITY_NAMES), len(rel_path), rel_path)


def collect_challenge_snapshot(
    root: Path,
    *,
    max_files: int = 120,
    max_file_bytes: int = 3000,
    max_total_bytes: int = 22000,
) -> str:
    """Build a bounded, symlink-safe text snapshot of an unpacked challenge."""
    root = Path(root)
    rel_paths: list[str] = []
    text_candidates: list[tuple[str, Path]] = []

    for path in sorted(root.rglob("*")):
        if path.is_symlink():
            continue
        rel_parts = path.relative_to(root).parts
        if any(part in _SKIP_DIRS for part in rel_parts):
            continue
        if path.is_file():
            rel = "/".join(rel_parts)
            rel_paths.append(rel)
            lower_name = path.name.lower()
            if (
                path.suffix.lower() in _TEXT_EXTENSIONS
                or lower_name in {"dockerfile", "flag", "flag.txt"}
                or lower_name.startswith("dockerfile")
            ):
                if path.stat().st_size <= 200_000:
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
            content = path.read_text("utf-8", errors="replace")[:max_file_bytes]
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


PLANNER_SYSTEM_PROMPT = """\
You are NoeSIS's isolated CTF lab build planner.
Inspect the redacted file tree and source excerpts of a web CTF challenge, then
output a structured `AiLabPlan` describing how to build and run it using
NoeSIS's hardened, non-root Docker templates.

Important rules:
1. Upstream Dockerfiles and Compose files are BLUEPRINTS ONLY—never output shell
   commands (`sh`, `bash`, `curl`, `wget`).
2. Every container runs as unprivileged user 10000:10000 on an isolated --internal
   Docker network (no internet at runtime; services reach each other by their
   `service.name`, e.g. `http://adminbot:3000`, `redis:6379`).
3. Use ports >= 1024 (e.g. 8080, 5000, 3000, 8000). Never use port 80 or 443.
4. Set `public=True` on EXACTLY ONE service (the HTTP entrypoint the learner
   opens in their browser).
5. Pick `source_subdir` precisely for nested layouts (e.g. "deploy/app",
   "public/src", "handout/adminbot"). Use "." only when source files sit at root.
6. Set `requirements_file` if `requirements.txt` lives either in `source_subdir`
   or a parent directory (e.g. "deploy/app/requirements.txt" or "public/requirements.txt").
7. For Python web apps:
   - If the app has `if __name__ == "__main__": app.run(...)` binding 0.0.0.0,
     use `command: ["python", "<entry>"]`.
   - If it's a Flask app without `0.0.0.0` or uses gunicorn/uvicorn in its
     Dockerfile, prefer `command: ["gunicorn", "--bind", "0.0.0.0:<port>", "<module>:<app>"]`
     or `command: ["uvicorn", "<module>:<app>", "--host", "0.0.0.0", "--port", "<port>"]`.
   - Only use gunicorn/uvicorn if listed in requirements.txt; otherwise use `python` or `flask --app <module> run --host 0.0.0.0 --port <port>`.
8. For Node.js services using puppeteer/playwright, set `browser=True`.
9. If the code reads the flag from a file (e.g. `open("flag.txt")`, `open("/flag.txt")`),
   set `flag_file: "/app/flag.txt"` (or `/app/<relative_path>`). If it reads an
   env var like `os.getenv("FLAG")` or `process.env.FLAG`, set `flag_env` accordingly.
10. For Nginx reverse-proxy challenges, set `runtime="nginx"`, `port=8080`, and
    `nginx_conf_file` to the relative path of nginx.conf (NoeSIS automatically
    rewrites `listen 80` to `8080` and temp paths to `/tmp`).
11. If the challenge truly cannot function offline on an internal network (e.g.
    requires external public DNS/TLS certificates or an unsupported compiled
    binary/SUID helper like `readflag.c`), set `supported=False` and explain
    why clearly in `summary`.
"""


class AiLabPlanner:
    """Uses the user's configured LLM to produce a validated `AiLabPlan`."""

    def __init__(self, store: ConfigStore | None) -> None:
        self.store = store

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

    async def plan(
        self,
        root: Path,
        *,
        challenge_title: str,
        previous_error: str | None = None,
    ) -> AiLabPlan:
        if not self.store:
            raise RuntimeError("No LLM configuration store attached to AiLabPlanner.")
        config = self.store.load()
        model_id = config.agent_models.get("archivist") or config.default_model
        if not model_id:
            raise RuntimeError("No model configured for AI lab planning.")
        provider = get_provider(config.provider)
        model = provider.build_model(config.provider_config(), model_id)
        settings = model_settings_for(config, model_id)
        snapshot = collect_challenge_snapshot(root)
        prompt = f"Challenge: {challenge_title}\n\n{snapshot}"
        if previous_error:
            prompt += (
                f"\n\nPREVIOUS BUILD/START ATTEMPT FAILED WITH:\n{previous_error[:1500]}\n"
                "Adjust the AiLabPlan to fix this failure (e.g. wrong command, port, "
                "missing requirements_file, wrong source_subdir, or flag_file)."
            )
        agent: Agent[None, AiLabPlan] = Agent(
            model,
            output_type=AiLabPlan,
            system_prompt=PLANNER_SYSTEM_PROMPT,
            model_settings=settings,
        )
        result = await agent.run(
            prompt,
            usage_limits=UsageLimits(request_limit=4, output_tokens_limit=8000),
        )
        return result.output
