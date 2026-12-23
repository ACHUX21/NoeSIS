"""Pinned, service-owned adapters for archive layouts beyond a single app.

An adapter is executable application code, not an archive-supplied manifest.
Compose/Dockerfiles are never parsed into runtime privileges or commands.
"""

import hashlib
from pathlib import Path

from .labs import BundleRecipe, LabRecipe
from .memory import MemoryConflict

CACHE_PATH = "ctfs/LA/2025/web/cache_it_to_win_iti"
CACHE_REVISION = "6267f61925fb631caf2d51ed7b3d614a39ec1561"
CACHE_ADAPTER = "lactf-2025-cache-it-v1"
CACHE_HASHES = {
    "app.py": "3aeec5160d8f59fe1f410c9cfd3e818c6d226cd2746cbd709474b78d92e24812",
    "requirements.txt": "dd55cec662fa736cf4d016594b971fdf161afa03b16e8debaa85ca99392e94a4",
    "init.sql": "f5a5d5389fe45a651cd889eddd4aa5ceb863876e61497125490191b57554b9dc",
    "Dockerfile": "275bcc18ca736d157c6aef6d8f2c80d8f1e1b2670fc8524ba819775012925cbd",
    "docker-compose.yaml": "e07922a37027be86d836e4decb52c77c1d553e8ee330a96c92a9a79d3ce77bf6",
}

WEB_DOCKERFILE = """FROM python:3.12-slim
WORKDIR /app
RUN apt-get update && apt-get install -y --no-install-recommends gcc libmariadb-dev pkg-config && rm -rf /var/lib/apt/lists/*
COPY requirements.txt ./
RUN pip install --no-cache-dir -r requirements.txt
COPY --chown=10000:10000 app.py ./
USER 10000:10000
ENV PYTHONDONTWRITEBYTECODE=1 PYTHONUNBUFFERED=1 HOME=/tmp
EXPOSE 5000
ENTRYPOINT ["python", "app.py"]
"""

DB_DOCKERFILE = """FROM mariadb:11.4
RUN groupmod -g 10000 mysql && usermod -u 10000 -g 10000 mysql
COPY init.sql /docker-entrypoint-initdb.d/020-challenge.sql
USER 10000:10000
ENTRYPOINT ["docker-entrypoint.sh"]
CMD ["mariadbd", "--innodb-buffer-pool-size=64M", "--max-connections=30"]
"""

REDIS_DOCKERFILE = """FROM redis:7.4-alpine
USER 10000:10000
ENTRYPOINT ["redis-server"]
CMD ["--save", "", "--appendonly", "no", "--bind", "0.0.0.0", "--protected-mode", "no"]
"""


def adapter_description(source):
    """Public topology only: no credentials, source, hints, or image names."""
    if (source.get("path"), source.get("revision")) != (CACHE_PATH, CACHE_REVISION):
        return None
    return {
        "id": CACHE_ADAPTER,
        "name": "Flask + Redis + MariaDB",
        "components": [
            {"name": "web", "role": "Flask application", "public": True},
            {"name": "redis", "role": "Ephemeral cache", "public": False},
            {"name": "db", "role": "Ephemeral MariaDB database", "public": False},
        ],
        "adaptations": [
            "Generated Dockerfiles; upstream Dockerfile and Compose are not executed.",
            "Non-root database account and containers; database/cache data is ephemeral.",
            "Only the web application is reachable through a host-loopback relay.",
        ],
        "difficulty": "not_calibrated",
    }


def verify_cache_source(root):
    root = Path(root)
    if root.is_symlink() or {p.name for p in root.iterdir()} != set(CACHE_HASHES):
        raise MemoryConflict("The pinned multi-service adapter source layout does not match its review.")
    for name, digest in CACHE_HASHES.items():
        path = root / name
        if (path.is_symlink() or not path.is_file() or path.stat().st_size > 1_000_000
                or hashlib.sha256(path.read_bytes()).hexdigest() != digest):
            raise MemoryConflict("The pinned multi-service adapter source integrity check failed.")


async def build_cache_adapter(live_id, source, root, work, labs, report):
    if not adapter_description(source):
        raise MemoryConflict("No reviewed multi-service adapter matches this source revision.")
    verify_cache_source(root)
    images = {}
    for service, template, names in (
        ("web", WEB_DOCKERFILE, ("app.py", "requirements.txt")),
        ("db", DB_DOCKERFILE, ("init.sql",)),
        ("redis", REDIS_DOCKERFILE, ()),
    ):
        await report("building", f"Building {service} for the pinned Flask + Redis + MariaDB adapter…")
        context = work / ("context-" + service)
        context.mkdir(mode=0o700)
        for name in names:
            (context / name).write_bytes((root / name).read_bytes())
            (context / name).chmod(0o644)
        dockerfile = context / "Dockerfile.noesis"
        dockerfile.write_text(template, encoding="utf-8")
        images[service] = await labs.build_image(
            live_id, dockerfile, context, network="default" if service == "web" else "none", service=service,
        )
    web = LabRecipe(
        source_revision=source["revision"], source_path=source["path"], image=images["web"],
        port=5000, user="10000:10000", flag_environment="FLAG",
        flag_contract="reads_generated_flag_environment", runtime_reviewed=True,
        licensing_reviewed=False, source="auto_profile", read_only=True,
        review_notes="Pinned multi-service adapter; reviewed startup/flag path, not a licensing approval.",
        memory_mb=384, pids_limit=128,
    )
    await report("starting", "Images ready. Preparing the private three-service network…")
    return BundleRecipe(adapter_id=CACHE_ADAPTER, web=web, db_image=images["db"], redis_image=images["redis"])
