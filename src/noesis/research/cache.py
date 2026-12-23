"""Small TTL cache for research queries and fetched pages."""

import hashlib
import json
import os
import time
from pathlib import Path
from typing import Any


class ResearchCache:
    """File-backed TTL cache; safe for the single-user local app."""

    def __init__(self, root: Path) -> None:
        self.root = Path(root)

    @staticmethod
    def key(*parts: object) -> str:
        raw = "\x1f".join(str(part) for part in parts)
        return hashlib.sha256(raw.encode("utf-8")).hexdigest()

    def _path(self, namespace: str, key: str) -> Path:
        safe_namespace = "".join(
            character if character.isalnum() or character in {"-", "_"} else "_"
            for character in namespace
        )
        return self.root / safe_namespace / f"{key}.json"

    def get(self, namespace: str, key: str, ttl_seconds: int) -> Any | None:
        path = self._path(namespace, key)
        try:
            data = json.loads(path.read_text("utf-8"))
        except (OSError, ValueError):
            return None
        if not isinstance(data, dict):
            return None
        created = data.get("created_at")
        if not isinstance(created, (int, float)):
            return None
        if time.time() - created > ttl_seconds:
            return None
        return data.get("payload")

    def set(self, namespace: str, key: str, payload: Any, ttl_seconds: int) -> None:
        path = self._path(namespace, key)
        try:
            path.parent.mkdir(parents=True, exist_ok=True)
            temp_path = path.with_name(f".{path.name}.tmp")
            temp_path.write_text(
                json.dumps(
                    {
                        "created_at": time.time(),
                        "ttl_seconds": ttl_seconds,
                        "payload": payload,
                    },
                    ensure_ascii=False,
                ),
                "utf-8",
            )
            os.chmod(temp_path, 0o600)
            os.replace(temp_path, path)
        except OSError:
            # Cache failures must never break a research request.
            return
