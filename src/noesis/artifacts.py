"""Bounded UTF-8 blobs, addressed by SHA-256. Never interpret or execute content."""

import hashlib
import os
import re
from pathlib import Path


class ArtifactIntegrityError(ValueError):
    pass


class ArtifactStore:
    max_bytes = 262144

    def __init__(self, root: Path):
        self.root = Path(root)
        self.root.mkdir(parents=True, exist_ok=True, mode=0o700)
        if self.root.is_symlink():
            raise ArtifactIntegrityError("Artifact storage cannot be a symlink.")

    def _path(self, digest: str):
        if not re.fullmatch(r"[a-f0-9]{64}", digest):
            raise ArtifactIntegrityError("Invalid artifact digest.")
        return self.root / digest

    def put(self, content: str) -> tuple[str, int]:
        data = content.encode("utf-8")
        if not data or len(data) > self.max_bytes:
            raise ValueError("Artifact must contain 1–262144 UTF-8 bytes.")
        digest = hashlib.sha256(data).hexdigest()
        path = self._path(digest)
        # Publish a complete private file atomically. A failed DB transaction can
        # leave an unreferenced blob, but can never reference a partial write.
        temporary = self.root / f".{os.urandom(16).hex()}.pending"
        fd = os.open(temporary, os.O_WRONLY | os.O_CREAT | os.O_EXCL | os.O_NOFOLLOW, 0o600)
        try:
            with os.fdopen(fd, "wb") as handle:
                handle.write(data)
                handle.flush()
                os.fsync(handle.fileno())
            try:
                os.link(temporary, path, follow_symlinks=False)
            except FileExistsError:
                pass
            self.read(digest, len(data))
        finally:
            temporary.unlink(missing_ok=True)
        return digest, len(data)

    def read(self, digest: str, size: int) -> str:
        if not 0 < size <= self.max_bytes:
            raise ArtifactIntegrityError("Invalid artifact size.")
        try:
            fd = os.open(self._path(digest), os.O_RDONLY | os.O_NOFOLLOW | os.O_NONBLOCK)
            with os.fdopen(fd, "rb") as handle:
                import stat
                if not stat.S_ISREG(os.fstat(handle.fileno()).st_mode):
                    raise ArtifactIntegrityError("Artifact is not a regular file.")
                data = handle.read(self.max_bytes + 1)
            if len(data) != size or hashlib.sha256(data).hexdigest() != digest:
                raise ArtifactIntegrityError("Artifact integrity check failed.")
            return data.decode("utf-8")
        except (OSError, UnicodeError) as exc:
            raise ArtifactIntegrityError("Artifact content is missing or unavailable.") from exc
