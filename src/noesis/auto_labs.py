"""Generate constrained Dockerfiles for common web challenge layouts.

Only detected runtimes and fixed templates are accepted. Repository Dockerfiles,
Compose files, shell commands and container options are never executed. Built
images stay local and carry a generated private flag at runtime.
"""

import asyncio
import json
import re
import shutil
from pathlib import Path

from pydantic import BaseModel, ConfigDict
from typing import Literal

from .ai_lab_runner import cleanup_ai_lab, verify_ai_lab_down
from .labs import DynamicBundleRecipe, DynamicServiceRecipe, LabRecipe
from .memory import MemoryConflict
from .lab_adapters import CACHE_PATH, adapter_description, build_cache_adapter

BASE_IMAGES = {
    "static": "nginx:1.31.2-alpine",
    "nginx": "nginx:1.31.2-alpine",
    "node": "node:22-alpine",
    "python": "python:3.12-slim",
    "php": "php:8.3-cli",
    "redis": "redis:7-alpine",
    "mariadb": "mariadb:11",
    "postgres": "postgres:16-alpine",
}
TEXT_SUFFIXES = {
    ".html", ".htm", ".js", ".css", ".json", ".txt", ".md", ".py", ".php",
    ".xml", ".svg", ".yml", ".yaml", ".ini", ".conf", ".env", ".sh", ".dockerfile",
}


class AutoProfile(BaseModel):
    model_config = ConfigDict(frozen=True, extra="forbid")
    kind: Literal["static", "node", "python", "php"]
    source_root: Path
    port: int
    entry: str | None = None
    dependency_network: bool = False
    browser: bool = False
    flag_strategy: Literal["placeholder_or_environment", "environment_only"]


ENTRY = r"""#!/bin/sh
set -eu
if [ -n "${NOESIS_FLAG:-}" ]; then
  if [ -n "${NOESIS_FLAG_FILE:-}" ]; then
    case "$NOESIS_FLAG_FILE" in
      /app/*|/tmp/*)
        mkdir -p "$(dirname "$NOESIS_FLAG_FILE")"
        printf '%s' "$NOESIS_FLAG" > "$NOESIS_FLAG_FILE"
        ;;
    esac
  fi
  for root in /app /usr/share/noesis/html /var/www/html; do
    if [ -d "$root" ]; then
      grep -rlI '__NOESIS_FLAG__' "$root" 2>/dev/null | while IFS= read -r file; do
        temporary="$(mktemp)"
        sed "s/__NOESIS_FLAG__/${NOESIS_FLAG}/g" "$file" > "$temporary"
        cat "$temporary" > "$file"
        rm -f "$temporary"
      done
    fi
  done
fi
exec "$@"
"""

NGINX = r"""pid /tmp/nginx.pid;
error_log /dev/stderr warn;
events { worker_connections 128; }
http {
  access_log /dev/stdout;
  client_body_temp_path /tmp/client_temp;
  proxy_temp_path /tmp/proxy_temp;
  fastcgi_temp_path /tmp/fastcgi_temp;
  uwsgi_temp_path /tmp/uwsgi_temp;
  scgi_temp_path /tmp/scgi_temp;
  server {
    listen 8080;
    root /usr/share/noesis/html;
    index index.html;
    location / { try_files $uri $uri/ =404; }
  }
}
"""


def redact_flag_placeholders(root, prefixes=(), replacement="__NOESIS_FLAG__"):
    """Replace clear flag formats, not arbitrary code/brace expressions.

    Event-specific prefixes are supplied by the caller. The generic ``flag``
    and ``ctf`` prefixes cover the common formats without rewriting arbitrary
    JavaScript, CSS or Python blocks that merely contain braces.
    """
    replaced = 0
    names = {"flag", "ctf"}
    for prefix in prefixes:
        if prefix:
            names.add(prefix)
            compact = re.sub(r"[^A-Za-z0-9_]", "", prefix)
            if compact:
                names.add(compact)
    alternatives = "|".join(re.escape(name) for name in sorted(names, key=len, reverse=True))
    pattern = re.compile(rb"(?i)\b(?:" + alternatives.encode() + rb")\{[^}\n]{1,512}\}")
    repl_bytes = replacement.encode("utf-8")
    for path in Path(root).rglob("*"):
        if not path.is_file() or path.is_symlink() or path.stat().st_size > 2_000_000:
            continue
        lower_name = path.name.casefold()
        if (
            path.suffix.casefold() not in TEXT_SUFFIXES
            and lower_name not in {"flag", "flag.txt", "dockerfile", ".env"}
            and not lower_name.startswith("dockerfile")
        ):
            continue
        data = path.read_bytes()
        new = pattern.sub(repl_bytes, data)
        if new == data and lower_name in {"flag", "flag.txt"} and data.strip():
            new = repl_bytes
        if new != data:
            path.write_bytes(new)
            replaced += 1
    return replaced


def offline_bot_compat(root):
    """Avoid waiting for internet-only network-idle signals in an isolated lab."""
    changed = 0
    for path in Path(root).rglob("*.js"):
        if not path.is_file() or path.is_symlink() or path.stat().st_size > 2_000_000:
            continue
        text = path.read_text("utf-8", errors="ignore")
        updated = text.replace("networkidle2", "domcontentloaded").replace("networkidle0", "domcontentloaded")
        if updated != text:
            path.write_text(updated, encoding="utf-8")
            changed += 1
    return changed


def _single_source_root(path):
    current = Path(path)
    visible = [p for p in current.iterdir() if p.name not in {"__MACOSX", ".git"}]
    while len(visible) == 1 and visible[0].is_dir():
        current = visible[0]
        visible = [p for p in current.iterdir() if p.name not in {"__MACOSX", ".git"}]
    return current


def _candidate_roots(root: Path) -> list[Path]:
    primary = _single_source_root(root)
    candidates = [primary]
    for rel in ("deploy/app", "deploy", "app", "src", "public/src", "public", "server", "web", "challenge", "handout"):
        nested = primary / rel
        if nested.is_dir() and nested not in candidates:
            candidates.append(nested)
    return candidates


def detect_profile(root):
    root = Path(root)
    if not root.exists():
        raise MemoryConflict("The materialized challenge source is unavailable.")
    candidates = _candidate_roots(root)
    last_error = None
    for candidate in candidates:
        try:
            return _detect_single_profile(candidate)
        except MemoryConflict as exc:
            last_error = exc
    raise last_error or MemoryConflict("No supported static, Node.js, Python or PHP web layout was detected.")


def _detect_single_profile(root):
    root = Path(root)
    files = list(root.rglob("*"))
    if len(files) > 1500:
        raise MemoryConflict("This challenge has too many source files for the safe auto-builder.")
    if any(p.is_symlink() for p in files):
        raise MemoryConflict("The auto-builder does not accept source symlinks.")
    package = root / "package.json"
    if package.is_file():
        try:
            data = json.loads(package.read_text("utf-8"))
            if not isinstance(data, dict):
                raise ValueError("Invalid package manifest.")
        except (ValueError, OSError):
            raise MemoryConflict("package.json could not be inspected.") from None
        script = str(data.get("scripts", {}).get("start", ""))
        direct = re.fullmatch(r"node\s+([A-Za-z0-9_./-]+)", script)
        entry = direct.group(1) if direct else data.get("main")
        if not entry:
            entry = next((name for name in ("server.js", "app.js", "index.js") if (root / name).is_file()), None)
        if (not isinstance(entry, str) or not re.fullmatch(r"[A-Za-z0-9_./-]+", entry)
                or entry.startswith("/") or ".." in Path(entry).parts or not (root / entry).is_file()):
            raise MemoryConflict("This Node challenge needs a reviewed startup command.")
        port = 8080
        for name in ("server.js", "app.js", "index.js"):
            path = root / name
            if path.is_file() and path.stat().st_size < 1_000_000:
                match = re.search(r"(?:PORT\s*\|\|\s*|listen\()(\d{2,5})", path.read_text("utf-8", errors="ignore"))
                if match:
                    port = int(match.group(1))
                    break
        dependencies = json.dumps(data.get("dependencies", {})) + json.dumps(data.get("devDependencies", {}))
        return AutoProfile(kind="node", source_root=root, port=port, entry=entry,
                           dependency_network=True, browser="puppeteer" in dependencies.casefold(),
                           flag_strategy="placeholder_or_environment")
    requirements = (root / "requirements.txt").is_file() or (root / "pyproject.toml").is_file()
    python_files = list(root.glob("*.py"))
    if requirements or python_files:
        if (root / "readflag.c").is_file():
            raise MemoryConflict("This challenge requires a privileged flag helper; the safe auto-builder cannot reproduce it.")
        entry = next((name for name in (
            "app.py", "main.py", "server.py", "run.py", "chall.py", "wsgi.py",
            "src/app.py", "src/main.py", "app/main.py", "src/server.py",
        ) if (root / name).is_file()), None)
        if not entry and len(python_files) == 1:
            entry = python_files[0].name
        if not entry:
            raise MemoryConflict("This Python challenge needs a reviewed startup command.")
        port = 8080
        text = (root / entry).read_text("utf-8", errors="ignore")
        match = re.search(r"(?:port\s*=\s*|run\([^\n]*?port\s*=\s*)(\d{2,5})", text)
        if match:
            port = int(match.group(1))
        req_text = ""
        if (root / "requirements.txt").is_file():
            req_text = (root / "requirements.txt").read_text("utf-8", errors="ignore")
        return AutoProfile(kind="python", source_root=root, port=port, entry=entry,
                           dependency_network=requirements,
                           browser="selenium" in req_text.casefold() or "playwright" in req_text.casefold(),
                           flag_strategy="placeholder_or_environment")
    if any(p.suffix == ".php" for p in root.glob("*.php")):
        return AutoProfile(kind="php", source_root=root, port=8080,
                           flag_strategy="placeholder_or_environment")
    if (root / "index.html").is_file():
        return AutoProfile(kind="static", source_root=root, port=8080,
                           flag_strategy="placeholder_or_environment")
    raise MemoryConflict("No supported static, Node.js, Python or PHP web layout was detected.")


def _copy_context(source, destination):
    destination.mkdir(mode=0o700)
    total = 0
    for path in Path(source).rglob("*"):
        if path.is_symlink() or not (path.is_file() or path.is_dir()):
            raise MemoryConflict("Unsupported source file type during build preparation.")
        if path.is_file():
            total += path.stat().st_size
            if total > 64_000_000:
                raise MemoryConflict("Prepared source exceeds the build size limit.")
            target = destination / path.relative_to(source)
            target.parent.mkdir(parents=True, exist_ok=True, mode=0o700)
            shutil.copyfile(path, target)
            target.chmod(0o600)
        else:
            (destination / path.relative_to(source)).mkdir(parents=True, exist_ok=True, mode=0o700)
    (destination / "noesis-entrypoint.sh").write_text(ENTRY, encoding="utf-8")
    # The container runs as an unprivileged numeric user; the fixed entrypoint
    # must remain executable after Docker COPY preserves its mode.
    (destination / "noesis-entrypoint.sh").chmod(0o755)


def generate_dockerfile(profile, context):
    """Write only the fixed, validated template for a detected runtime."""
    _copy_context(profile.source_root, context)
    if profile.kind == "static":
        (context / "noesis-nginx.conf").write_text(NGINX, encoding="utf-8")
        dockerfile = f"""FROM {BASE_IMAGES['static']}
COPY --chown=10000:10000 . /usr/share/noesis/html/
COPY noesis-nginx.conf /etc/nginx/nginx.conf
COPY noesis-entrypoint.sh /noesis-entrypoint.sh
USER 10000:10000
EXPOSE 8080
ENTRYPOINT ["/noesis-entrypoint.sh"]
CMD ["nginx", "-g", "daemon off;"]
"""
        command = None
    elif profile.kind == "node":
        browser = profile.browser
        base = "node:22-bookworm-slim" if browser else BASE_IMAGES["node"]
        browser_deps = ""
        if browser:
            browser_deps = (
                "RUN apt-get update && apt-get install -y --no-install-recommends "
                "ca-certificates fonts-liberation libasound2 libatk-bridge2.0-0 libatk1.0-0 "
                "libatspi2.0-0 libcairo2 libcups2 libdbus-1-3 libdrm2 libgbm1 libglib2.0-0 "
                "libnspr4 libnss3 libpango-1.0-0 libx11-6 libxcb1 libxcomposite1 libxdamage1 "
                "libxext6 libxfixes3 libxkbcommon0 libxrandr2 libxshmfence1 libxss1 "
                "&& rm -rf /var/lib/apt/lists/*\n"
            )
        cache = (
            "RUN mkdir -p /opt/puppeteer && chown 10000:10000 /opt/puppeteer\n"
            "ENV PUPPETEER_CACHE_DIR=/opt/puppeteer\n"
        ) if browser else ""
        dockerfile = f"""FROM {base}
WORKDIR /app
{browser_deps}{cache}COPY --chown=10000:10000 package*.json ./
RUN npm install --no-audit --no-fund
RUN if [ -x node_modules/.bin/puppeteer ]; then node_modules/.bin/puppeteer browsers install chrome; fi
RUN if [ -d /opt/puppeteer ]; then chown -R 10000:10000 /opt/puppeteer; fi
COPY --chown=10000:10000 . .
COPY noesis-entrypoint.sh /noesis-entrypoint.sh
USER 10000:10000
ENV NODE_ENV=production HOME=/tmp HOST=0.0.0.0 PORT={profile.port}
EXPOSE {profile.port}
ENTRYPOINT ["/noesis-entrypoint.sh"]
CMD ["node", "{profile.entry}"]
"""
        command = None
    elif profile.kind == "python":
        if not (context / "requirements.txt").is_file():
            (context / "requirements.txt").write_text("", encoding="utf-8")
        install = "RUN pip install --no-cache-dir -r requirements.txt\n"
        browser_install = ""
        browser_env = ""
        if profile.browser:
            browser_install = (
                "RUN apt-get update && apt-get install -y --no-install-recommends "
                "chromium chromium-driver && rm -rf /var/lib/apt/lists/*\n"
            )
            browser_env = "ENV CHROME_BIN=/usr/bin/chromium CHROMEDRIVER_PATH=/usr/bin/chromedriver\n"
        dockerfile = f"""FROM {BASE_IMAGES['python']}
WORKDIR /app
COPY requirements.txt* ./
{install}{browser_install}COPY --chown=10000:10000 . .
COPY noesis-entrypoint.sh /noesis-entrypoint.sh
USER 10000:10000
ENV HOST=0.0.0.0 PORT={profile.port} FLASK_RUN_HOST=0.0.0.0 FLASK_RUN_PORT={profile.port}
{browser_env}EXPOSE {profile.port}
ENTRYPOINT ["/noesis-entrypoint.sh"]
CMD ["python", "{profile.entry}"]
"""
        command = None
    else:
        dockerfile = f"""FROM {BASE_IMAGES['php']}
WORKDIR /app
COPY --chown=10000:10000 . .
COPY noesis-entrypoint.sh /noesis-entrypoint.sh
USER 10000:10000
EXPOSE 8080
ENTRYPOINT ["/noesis-entrypoint.sh"]
CMD ["php", "-S", "0.0.0.0:8080", "-t", "/app"]
"""
        command = None
    (context / "Dockerfile.noesis").write_text(dockerfile, encoding="utf-8")
    (context / ".dockerignore").write_text(".git\nDockerfile.noesis\n", encoding="utf-8")
    return context / "Dockerfile.noesis", command


def _adapt_nginx_conf(raw: str, port: int) -> str:
    """Adapt an upstream nginx.conf to run unprivileged as user 10000:10000."""
    lines = []
    for line in raw.splitlines():
        stripped = line.strip()
        if re.match(r"^(?:user|pid)\s+", stripped):
            continue
        if re.search(r"\blisten\s+(?:\[::\]:)?(?:80|443)\b", line):
            line = re.sub(r"\blisten\s+(\[::\]:)?(?:80|443)\b", rf"listen \g<1>{port}", line)
        if "ssl_certificate" in stripped:
            continue
        if re.search(r"\blisten\s+.*\bssl\b", line):
            line = re.sub(r"\s+ssl\b", "", line)
        lines.append(line)
    text = "\n".join(lines) + "\n"
    if "events {" not in text and "events{" not in text:
        text = "events { worker_connections 128; }\n" + text
    if "pid " not in text:
        text = "pid /tmp/nginx.pid;\nerror_log /dev/stderr warn;\n" + text
    temp_block = (
        "  client_body_temp_path /tmp/client_temp;\n"
        "  proxy_temp_path /tmp/proxy_temp;\n"
        "  fastcgi_temp_path /tmp/fastcgi_temp;\n"
        "  uwsgi_temp_path /tmp/uwsgi_temp;\n"
        "  scgi_temp_path /tmp/scgi_temp;\n"
    )
    if "http {" in text and "client_body_temp_path" not in text:
        text = text.replace("http {", "http {\n" + temp_block, 1)
    elif "http {" not in text:
        text = (
            "pid /tmp/nginx.pid;\nerror_log /dev/stderr warn;\n"
            "events { worker_connections 128; }\n"
            "http {\n  access_log /dev/stdout;\n" + temp_block + text + "\n}\n"
        )
    return text


def generate_service_dockerfile(spec, unpacked_root: Path, context: Path) -> tuple[Path, bool]:
    """Generate a hardened non-root Dockerfile from one validated `AiServiceSpec`."""
    unpacked_root = Path(unpacked_root)
    src = (unpacked_root / spec.source_subdir).resolve()
    if not str(src).startswith(str(unpacked_root.resolve())) or not src.is_dir():
        raise MemoryConflict(f"Service '{spec.name}' source directory '{spec.source_subdir}' does not exist.")
    _copy_context(src, context)
    port = spec.port or 8080
    needs_network = False

    def cmd_json(argv: list[str]) -> str:
        return json.dumps(argv)

    if spec.runtime == "python":
        req_dst = context / "requirements.txt"
        if spec.requirements_file:
            req_src = (unpacked_root / spec.requirements_file).resolve()
            if str(req_src).startswith(str(unpacked_root.resolve())) and req_src.is_file():
                shutil.copyfile(req_src, req_dst)
                req_dst.chmod(0o600)
        if not req_dst.is_file():
            req_dst.write_text("", encoding="utf-8")
        else:
            needs_network = bool(req_dst.read_text("utf-8", errors="ignore").strip())
        browser_install = ""
        browser_env = ""
        if spec.browser:
            needs_network = True
            browser_install = (
                "RUN apt-get update && apt-get install -y --no-install-recommends "
                "chromium chromium-driver && rm -rf /var/lib/apt/lists/*\n"
            )
            browser_env = "ENV CHROME_BIN=/usr/bin/chromium CHROMEDRIVER_PATH=/usr/bin/chromedriver\n"
        argv = spec.command or ["python", spec.entry or "app.py"]
        dockerfile = f"""FROM {BASE_IMAGES['python']}
WORKDIR /app
RUN chown 10000:10000 /app
COPY requirements.txt ./
RUN pip install --no-cache-dir -r requirements.txt
{browser_install}COPY --chown=10000:10000 . .
COPY noesis-entrypoint.sh /noesis-entrypoint.sh
USER 10000:10000
ENV HOST=0.0.0.0 PORT={port} FLASK_RUN_HOST=0.0.0.0 FLASK_RUN_PORT={port}
{browser_env}EXPOSE {port}
ENTRYPOINT ["/noesis-entrypoint.sh"]
CMD {cmd_json(argv)}
"""
    elif spec.runtime == "node":
        needs_network = (context / "package.json").is_file()
        base = "node:22-bookworm-slim" if spec.browser else BASE_IMAGES["node"]
        browser_deps = ""
        cache = ""
        if spec.browser:
            needs_network = True
            browser_deps = (
                "RUN apt-get update && apt-get install -y --no-install-recommends "
                "ca-certificates fonts-liberation libasound2 libatk-bridge2.0-0 libatk1.0-0 "
                "libatspi2.0-0 libcairo2 libcups2 libdbus-1-3 libdrm2 libgbm1 libglib2.0-0 "
                "libnspr4 libnss3 libpango-1.0-0 libx11-6 libxcb1 libxcomposite1 libxdamage1 "
                "libxext6 libxfixes3 libxkbcommon0 libxrandr2 libxshmfence1 libxss1 "
                "&& rm -rf /var/lib/apt/lists/*\n"
            )
            cache = (
                "RUN mkdir -p /opt/puppeteer && chown 10000:10000 /opt/puppeteer\n"
                "ENV PUPPETEER_CACHE_DIR=/opt/puppeteer\n"
            )
        argv = spec.command or ["node", spec.entry or "index.js"]
        dockerfile = f"""FROM {base}
WORKDIR /app
RUN chown 10000:10000 /app
{browser_deps}{cache}COPY --chown=10000:10000 package*.json ./
RUN if [ -f package.json ]; then npm install --no-audit --no-fund; fi
RUN if [ -x node_modules/.bin/puppeteer ]; then node_modules/.bin/puppeteer browsers install chrome; fi
RUN if [ -d /opt/puppeteer ]; then chown -R 10000:10000 /opt/puppeteer; fi
COPY --chown=10000:10000 . .
COPY noesis-entrypoint.sh /noesis-entrypoint.sh
USER 10000:10000
ENV NODE_ENV=production HOME=/tmp HOST=0.0.0.0 PORT={port}
EXPOSE {port}
ENTRYPOINT ["/noesis-entrypoint.sh"]
CMD {cmd_json(argv)}
"""
    elif spec.runtime == "php":
        argv = spec.command or ["php", "-S", f"0.0.0.0:{port}", "-t", "/app"]
        dockerfile = f"""FROM {BASE_IMAGES['php']}
WORKDIR /app
RUN chown 10000:10000 /app
COPY --chown=10000:10000 . .
COPY noesis-entrypoint.sh /noesis-entrypoint.sh
USER 10000:10000
EXPOSE {port}
ENTRYPOINT ["/noesis-entrypoint.sh"]
CMD {cmd_json(argv)}
"""
    elif spec.runtime == "nginx":
        conf_text = NGINX
        if spec.nginx_conf_file:
            conf_src = (unpacked_root / spec.nginx_conf_file).resolve()
            if str(conf_src).startswith(str(unpacked_root.resolve())) and conf_src.is_file():
                conf_text = _adapt_nginx_conf(conf_src.read_text("utf-8", errors="replace"), port)
        (context / "noesis-nginx.conf").write_text(conf_text, encoding="utf-8")
        dockerfile = f"""FROM {BASE_IMAGES['nginx']}
COPY --chown=10000:10000 . /usr/share/noesis/html/
COPY noesis-nginx.conf /etc/nginx/nginx.conf
COPY noesis-entrypoint.sh /noesis-entrypoint.sh
USER 10000:10000
EXPOSE {port}
ENTRYPOINT ["/noesis-entrypoint.sh"]
CMD ["nginx", "-g", "daemon off;"]
"""
    elif spec.runtime == "static":
        (context / "noesis-nginx.conf").write_text(NGINX, encoding="utf-8")
        dockerfile = f"""FROM {BASE_IMAGES['static']}
COPY --chown=10000:10000 . /usr/share/noesis/html/
COPY noesis-nginx.conf /etc/nginx/nginx.conf
COPY noesis-entrypoint.sh /noesis-entrypoint.sh
USER 10000:10000
EXPOSE 8080
ENTRYPOINT ["/noesis-entrypoint.sh"]
CMD ["nginx", "-g", "daemon off;"]
"""
    elif spec.runtime == "redis":
        dockerfile = f"""FROM {BASE_IMAGES['redis']}
USER 10000:10000
CMD ["redis-server", "--save", "", "--appendonly", "no"]
"""
    elif spec.runtime == "mariadb":
        dockerfile = f"""FROM {BASE_IMAGES['mariadb']}
USER 10000:10000
"""
    elif spec.runtime == "postgres":
        dockerfile = f"""FROM {BASE_IMAGES['postgres']}
USER 10000:10000
"""
    else:
        raise MemoryConflict(f"Unsupported runtime: {spec.runtime}")

    dockerfile_path = context / "Dockerfile.noesis"
    dockerfile_path.write_text(dockerfile, encoding="utf-8")
    (context / ".dockerignore").write_text(".git\nDockerfile.noesis\n", encoding="utf-8")
    return dockerfile_path, needs_network


class AutoLabBuilder:
    def __init__(self, archive, labs, work_root, planner=None, runner=None):
        self.archive = archive
        self.labs = labs
        self.work_root = Path(work_root)
        self.planner = planner
        self.runner = runner

    def can_run_ai(self, source) -> bool:
        if self.runner is None or not self.runner.available():
            return False
        if adapter_description(source):
            return False
        return True

    async def cleanup_ai_lab(self, live_id: str) -> None:
        if not re.fullmatch(r"live_[a-f0-9]{32}", live_id):
            return
        if not (self.work_root / live_id).exists() and not self.labs.can_contact_docker():
            return
        await cleanup_ai_lab(self.work_root, live_id, self.labs.socket)

    async def verify_ai_lab_down(self, live_id: str) -> dict:
        if not re.fullmatch(r"live_[a-f0-9]{32}", live_id) or not self.labs.can_contact_docker():
            return {
                "docker_checked": False,
                "docker_down": True,
                "remaining_containers": [],
                "remaining_networks": [],
                "remaining_volumes": [],
            }
        return await verify_ai_lab_down(self.work_root, live_id, self.labs.socket)

    async def run_with_ai(self, live_id: str, source: dict, flag: str, report):
        """Materialize challenge source and hand full Docker control to the AI runner."""
        if not re.fullmatch(r"live_[a-f0-9]{32}", live_id):
            raise MemoryConflict("Invalid lab identity.")
        work = self.work_root / live_id
        if work.exists():
            await self.cleanup_ai_lab(live_id)
        work.mkdir(parents=True, mode=0o700)
        try:
            await report("downloading", "Downloading the pinned challenge source…")
            root = await self._stage_thread(self.archive.materialize, source, work / "source")
            event = source["path"].split("/")[1] if "/" in source["path"] else ""
            prefixes = [event, re.sub(r"(?i)ctf$", "", event)]
            # Substitute upstream dummy flags directly with the generated private flag on disk;
            # the AI runner scrubs the real flag back to __NOESIS_FLAG__ on every read/output.
            await self._stage_thread(redact_flag_placeholders, root, prefixes, flag)
            return await self.runner.launch_challenge(
                live_id=live_id,
                source=source,
                work_dir=work,
                source_root=root,
                flag=flag,
                report=report,
            )
        except BaseException:
            try:
                await self.cleanup_ai_lab(live_id)
            except Exception:
                shutil.rmtree(work, ignore_errors=True)
            raise

    async def _build_ai_plan(self, live_id, source, root, work, plan, report):
        services = []
        for idx, spec in enumerate(plan.services):
            await report(
                "building",
                f"Building {spec.name} ({spec.runtime}, {idx + 1}/{len(plan.services)})…",
            )
            svc_context = work / f"context-{spec.name}"
            dockerfile, needs_network = generate_service_dockerfile(spec, root, svc_context)
            image = await self.labs.build_image(
                live_id,
                dockerfile,
                svc_context,
                network="default" if needs_network else "none",
                service=spec.name,
            )
            services.append(DynamicServiceRecipe(
                name=spec.name,
                runtime=spec.runtime,
                image=image,
                port=spec.port,
                public=spec.public,
                command=spec.command,
                env=spec.env,
                flag_env=spec.flag_env,
                flag_file=spec.flag_file,
                receives_flag=spec.receives_flag,
                memory_mb=1024 if spec.browser else (512 if spec.runtime in {"mariadb", "postgres"} else 384),
                pids_limit=256 if spec.browser else 128,
                read_only=False,
            ))
        await report("starting", f"Starting {len(services)} isolated service(s): {plan.summary}")
        return DynamicBundleRecipe(
            source_revision=source["revision"],
            source_path=source["path"],
            summary=plan.summary,
            services=services,
        )

    async def build(self, live_id, source, report):
        if not re.fullmatch(r"live_[a-f0-9]{32}", live_id):
            raise MemoryConflict("Invalid lab identity.")
        work = self.work_root / live_id
        if work.exists():
            shutil.rmtree(work)
        work.mkdir(parents=True, mode=0o700)
        try:
            await report("downloading", "Downloading the pinned challenge source…")
            root = await self._stage_thread(self.archive.materialize, source, work / "source")
            if adapter_description(source):
                return await build_cache_adapter(live_id, source, root, work, self.labs, report)
            if source.get("path") == CACHE_PATH:
                raise MemoryConflict("This multi-service challenge needs its reviewed, pinned adapter revision.")
            event = source["path"].split("/")[1] if "/" in source["path"] else ""
            prefixes = [event, re.sub(r"(?i)ctf$", "", event)]
            replacements = await self._stage_thread(redact_flag_placeholders, root, prefixes)
            await self._stage_thread(offline_bot_compat, root)

            # Prefer AI-driven planning when an LLM is configured (with 1 self-healing retry).
            if self.planner is not None and self.planner.available():
                last_err = None
                for attempt in range(2):
                    await report(
                        "analyzing",
                        "AI is inspecting the challenge files and planning an isolated build…"
                        if attempt == 0
                        else "AI is adjusting the build plan after the first attempt failed…",
                    )
                    try:
                        plan = await self.planner.plan(
                            root,
                            challenge_title=source.get("title", source.get("path", "CTF challenge")),
                            previous_error=last_err,
                        )
                    except Exception as exc:
                        last_err = f"Planner error ({type(exc).__name__})"
                        break
                    if not plan.supported:
                        # Fall back to deterministic detector before giving up.
                        try:
                            profile = await self._stage_thread(detect_profile, root)
                        except MemoryConflict:
                            raise MemoryConflict(plan.summary) from None
                        last_err = plan.summary
                        break
                    try:
                        return await self._build_ai_plan(live_id, source, root, work, plan, report)
                    except MemoryConflict as exc:
                        last_err = str(exc)
                        for stale in work.glob("context-*"):
                            shutil.rmtree(stale, ignore_errors=True)
                        if attempt == 1:
                            raise

            profile = await self._stage_thread(detect_profile, root)
            if not replacements and not await self._stage_thread(self._reads_flag_environment, profile.source_root):
                raise MemoryConflict("No supported flag placeholder or FLAG environment access was detected; "
                                     "this challenge needs a dedicated flag adapter.")
            await report("building", f"Detected {profile.kind}. Building an isolated image; dependency network: "
                                     f"{'on' if profile.dependency_network else 'off'}.")
            context = work / "context"
            dockerfile, command = generate_dockerfile(profile, context)
            image = await self.labs.build_image(live_id, dockerfile, context,
                                                network="default" if profile.dependency_network else "none")
            recipe = LabRecipe(
                source_revision=source["revision"], source_path=source["path"], image=image,
                port=profile.port, user="10000:10000", flag_environment="NOESIS_FLAG",
                flag_contract="reads_generated_flag_environment",
                runtime_reviewed=False, licensing_reviewed=False,
                review_notes=("Auto-generated " + profile.kind + " profile; runtime command is service-owned, "
                              "not a reviewed archive Dockerfile. Placeholder files: " + str(replacements)),
                source="auto_profile", command=command, read_only=False,
                memory_mb=1024 if profile.browser else 384,
                pids_limit=256 if profile.browser else 128,
            )
            await report("starting", "Starting the generated local instance…")
            return recipe
        finally:
            # The image is self-contained. Do not leave a second source copy.
            shutil.rmtree(work, ignore_errors=True)

    @staticmethod
    async def _stage_thread(function, *args):
        # Cancelling to_thread alone leaves it running against a removed work
        # directory. Join the bounded stage before deleting its staging files.
        stage = asyncio.create_task(asyncio.to_thread(function, *args))
        try:
            return await asyncio.shield(stage)
        except asyncio.CancelledError:
            await asyncio.gather(stage, return_exceptions=True)
            raise

    @staticmethod
    def _reads_flag_environment(root):
        patterns = (
            r"""process\.env(?:\.(?:NOESIS_FLAG|FLAG)\b|\[['"](?:NOESIS_FLAG|FLAG)['"]\])""",
            r"""os\.(?:getenv\(\s*|environ(?:\.get\(\s*|\[\s*))['"](?:NOESIS_FLAG|FLAG)['"]""",
            r"""(?:getenv\(\s*|\$_ENV\[\s*)['"](?:NOESIS_FLAG|FLAG)['"]""",
        )
        for path in Path(root).rglob("*"):
            if path.is_file() and path.suffix in {".js", ".py", ".php"} and path.stat().st_size <= 2_000_000:
                text = path.read_text("utf-8", errors="ignore")
                if any(re.search(pattern, text) for pattern in patterns):
                    return True
        return False
