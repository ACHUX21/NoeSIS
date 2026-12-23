import stat

from noesis.profile import ProfileStore, UserProfile, profile_summary


def test_missing_profile_is_empty(tmp_path):
    assert ProfileStore(tmp_path / "profile.json").load() == UserProfile()


def test_roundtrip_normalizes_and_protects_the_file(tmp_path):
    path = tmp_path / "profile.json"
    store = ProfileStore(path)

    saved = store.save(
        UserProfile(
            display_name="  Alex  ",
            username="alex",
            github="https://github.com/example-learner",
            bio="CTF learner",
        )
    )

    assert saved.display_name == "Alex"
    assert stat.S_IMODE(path.stat().st_mode) == 0o600

    loaded = ProfileStore(path).load()
    assert loaded.username == "alex"
    assert loaded.github == "https://github.com/example-learner"
    assert loaded.bio == "CTF learner"


def test_summary_only_lists_set_fields():
    text = profile_summary(
        UserProfile(display_name="Alex", github="https://github.com/example-learner")
    )
    assert "User profile:" in text
    assert "Display name: Alex" in text
    assert "GitHub: https://github.com/example-learner" in text
    assert "LinkedIn:" not in text
    assert profile_summary(UserProfile()) == "No profile has been configured yet."


def test_corrupt_profile_returns_empty(tmp_path):
    path = tmp_path / "profile.json"
    path.write_text("{not json", "utf-8")
    assert ProfileStore(path).load() == UserProfile()


def test_avatar_save_validate_replace_and_delete(tmp_path):
    import pytest

    store = ProfileStore(tmp_path / "profile.json")
    assert store.load_avatar() is None
    assert store.public_payload()["has_avatar"] is False

    png_bytes = b"\x89PNG\r\n\x1a\n" + b"\x00" * 32
    payload = store.save_avatar(png_bytes)
    assert payload["has_avatar"] is True
    assert payload["avatar_url"].startswith("/api/profile/avatar?v=")
    assert stat.S_IMODE((tmp_path / "avatar.png").stat().st_mode) == 0o600
    assert store.load_avatar() == (png_bytes, "image/png")

    # Uploading JPEG replaces old PNG file so no orphan remains.
    jpg_bytes = b"\xff\xd8\xff\xe0" + b"\x00" * 32
    store.save_avatar(jpg_bytes)
    assert not (tmp_path / "avatar.png").exists()
    assert (tmp_path / "avatar.jpg").exists()
    assert store.load_avatar() == (jpg_bytes, "image/jpeg")

    # SVG and arbitrary payloads are rejected.
    with pytest.raises(ValueError, match="Unsupported"):
        store.save_avatar(b"<svg onload=alert(1)></svg>")

    deleted = store.delete_avatar()
    assert deleted["has_avatar"] is False
    assert deleted["avatar_url"] is None
    assert store.load_avatar() is None
