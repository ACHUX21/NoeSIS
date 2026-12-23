"""User profile, readable by agents through `fetch_user_information`."""

import os
from pathlib import Path

from pydantic import BaseModel, ConfigDict


class UserProfile(BaseModel):
    """Locally stored profile fields. Empty strings mean "not set"."""

    model_config = ConfigDict(str_strip_whitespace=True, extra="ignore")

    display_name: str = ""
    username: str = ""
    email: str = ""
    github: str = ""
    linkedin: str = ""
    website: str = ""
    location: str = ""
    ctf_team: str = ""
    bio: str = ""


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
    """JSON persistence with the same 0600 handling as the LLM config."""

    def __init__(self, path: Path) -> None:
        self.path = Path(path)

    def load(self) -> UserProfile:
        try:
            return UserProfile.model_validate_json(self.path.read_text("utf-8"))
        except (OSError, ValueError):
            return UserProfile()

    def save(self, profile: UserProfile) -> UserProfile:
        normalized = UserProfile.model_validate(profile.model_dump())
        self.path.parent.mkdir(parents=True, exist_ok=True)
        temp_path = self.path.with_name(f".{self.path.name}.tmp")
        temp_path.write_text(normalized.model_dump_json(indent=2) + "\n", "utf-8")
        os.chmod(temp_path, 0o600)
        os.replace(temp_path, self.path)
        return normalized
