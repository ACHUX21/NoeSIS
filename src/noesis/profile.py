"""User profile, readable by agents through `fetch_user_information`."""

import os
import tempfile
from pathlib import Path

from pydantic import BaseModel, ConfigDict, Field

MAX_AVATAR_BYTES = 512 * 1024
_AVATAR_EXTS: tuple[tuple[str, str], ...] = (
    (".png", "image/png"),
    (".jpg", "image/jpeg"),
    (".webp", "image/webp"),
)


def detect_avatar_format(data: bytes) -> tuple[str, str]:
    """Validate raster avatar bytes via magic numbers (no SVG/HTML)."""
    if not data:
        raise ValueError("Avatar image cannot be empty.")
    if len(data) > MAX_AVATAR_BYTES:
        raise ValueError("Avatar image exceeds the 512 KiB size limit.")
    if data.startswith(b"\x89PNG\r\n\x1a\n"):
        return ".png", "image/png"
    if data.startswith(b"\xff\xd8\xff"):
        return ".jpg", "image/jpeg"
    if len(data) >= 12 and data[:4] == b"RIFF" and data[8:12] == b"WEBP":
        return ".webp", "image/webp"
    raise ValueError("Unsupported image format. Upload a PNG, JPEG, or WebP image.")


class UserProfile(BaseModel):
    """Locally stored profile fields. Empty strings mean "not set"."""

    model_config = ConfigDict(str_strip_whitespace=True, extra="ignore")

    display_name: str = Field(default="", max_length=120)
    username: str = Field(default="", max_length=80)
    email: str = Field(default="", max_length=160)
    github: str = Field(default="", max_length=240)
    linkedin: str = Field(default="", max_length=240)
    website: str = Field(default="", max_length=240)
    location: str = Field(default="", max_length=120)
    ctf_team: str = Field(default="", max_length=120)
    bio: str = Field(default="", max_length=2000)


def profile_summary(profile: UserProfile) -> str:
    """Human-readable profile for the agent tool result."""
    fields = [
        ("Display name", profile.display_name),
        ("Username", profile.username),
        ("Email", profile.email),
        ("GitHub", profile.github),
        ("LinkedIn", profile.linkedin),
        ("Website", profile.website),
        ("Location", profile.location),
        ("CTF team", profile.ctf_team),
        ("Bio", profile.bio),
    ]
    lines = [f"{label}: {value}" for label, value in fields if value]
    if not lines:
        return "No profile has been configured yet."
    return "User profile:\n" + "\n".join(lines)


class ProfileStore:
    """JSON + local avatar persistence with 0600 permissions."""

    def __init__(self, path: Path) -> None:
        self.path = Path(path)

    def _avatar_path(self, ext: str) -> Path:
        return self.path.with_name(f"avatar{ext}")

    def avatar_info(self) -> tuple[Path, str, int] | None:
        """Return (path, media_type, mtime_ns) for the stored avatar if present."""
        for ext, media_type in _AVATAR_EXTS:
            candidate = self._avatar_path(ext)
            if candidate.is_file() and not candidate.is_symlink():
                try:
                    return candidate, media_type, candidate.stat().st_mtime_ns
                except OSError:
                    continue
        return None

    def load_avatar(self) -> tuple[bytes, str] | None:
        info = self.avatar_info()
        if info is None:
            return None
        path, media_type, _ = info
        try:
            data = path.read_bytes()
            _, verified_type = detect_avatar_format(data)
        except (OSError, ValueError):
            return None
        return data, verified_type or media_type

    def save_avatar(self, data: bytes) -> dict:
        ext, _ = detect_avatar_format(data)
        self.path.parent.mkdir(parents=True, exist_ok=True)
        target = self._avatar_path(ext)
        fd, tmp_name = tempfile.mkstemp(prefix=".avatar-", dir=self.path.parent)
        tmp_path = Path(tmp_name)
        try:
            os.fchmod(fd, 0o600)
            with os.fdopen(fd, "wb") as handle:
                handle.write(data)
                handle.flush()
                os.fsync(handle.fileno())
            os.replace(tmp_path, target)
        except BaseException:
            tmp_path.unlink(missing_ok=True)
            raise
        for other_ext, _ in _AVATAR_EXTS:
            if other_ext != ext:
                self._avatar_path(other_ext).unlink(missing_ok=True)
        return self.public_payload()

    def delete_avatar(self) -> dict:
        for ext, _ in _AVATAR_EXTS:
            self._avatar_path(ext).unlink(missing_ok=True)
        return self.public_payload()

    def load(self) -> UserProfile:
        try:
            return UserProfile.model_validate_json(self.path.read_text("utf-8"))
        except (OSError, ValueError):
            return UserProfile()

    def save(self, profile: UserProfile) -> UserProfile:
        normalized = UserProfile.model_validate(profile.model_dump())
        self.path.parent.mkdir(parents=True, exist_ok=True)
        fd, tmp_name = tempfile.mkstemp(prefix=".profile-", dir=self.path.parent)
        tmp_path = Path(tmp_name)
        try:
            os.fchmod(fd, 0o600)
            with os.fdopen(fd, "w", encoding="utf-8") as handle:
                handle.write(normalized.model_dump_json(indent=2) + "\n")
                handle.flush()
                os.fsync(handle.fileno())
            os.replace(tmp_path, self.path)
        except BaseException:
            tmp_path.unlink(missing_ok=True)
            raise
        return normalized

    def public_payload(self, profile: UserProfile | None = None) -> dict:
        data = (profile if profile is not None else self.load()).model_dump()
        info = self.avatar_info()
        data["has_avatar"] = info is not None
        data["avatar_url"] = f"/api/profile/avatar?v={info[2]}" if info is not None else None
        return data
