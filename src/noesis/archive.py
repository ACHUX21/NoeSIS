"""Read-only access to sajjadium/ctf-archives. Never checkout or run source.

GitHub's public API is not required. A shallow, blobless, bare Git index
supplies paths and a pinned commit; only bounded README text is downloaded.
"""

import fcntl
import io
import logging
import os
import re
import shutil
import subprocess
import tarfile
import tempfile
import time
import zipfile
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path
from urllib.parse import quote

import httpx

from .challenges import content_hash
from .memory import MemoryConflict

REPOSITORY = "https://github.com/sajjadium/ctf-archives"
SAFE_PATH = re.compile(r"^ctfs/[A-Za-z0-9_+@.,() /-]{1,350}$")
logger = logging.getLogger(__name__)


def archive_path(value):
    if not SAFE_PATH.fullmatch(value) or any(p in {"", ".", ".."} for p in value.split("/")):
        raise MemoryConflict("Invalid archive path.")
    return value


def without_flags(text):
    # README metadata is untrusted and can contain spoilers. This is a display
    # precaution, not a claim that all solution content can be classified.
    text = re.sub(r"(?i)\b[a-z0-9_]{1,32}\{[^}\n]{1,512}\}", "[flag-shaped text redacted]", text)
    return re.sub(r"https?://\S+", "[external challenge link omitted]", text)


_BLACKBOX_CUE_RE = re.compile(
    r"\b(?:black[- ]?box|"
    r"no source(?: code)?(?:\s+(?:provided|given|available|included))?|"
    r"without(?:\s+the)?\s+source(?: code)?|"
    r"source(?: code)?\s+(?:is|was)\s+not\s+(?:provided|given|available))\b",
    re.IGNORECASE,
)
_WHITEBOX_CUE_RE = re.compile(
    r"\b(?:white[- ]?box|"
    r"source(?: code)?\s+(?:is|was)?\s*(?:provided|given|attached|included|available)|"
    r"attached\s+(?:source|files?|handout|archive)|"
    r"download(?:\s+the)?\s+(?:source|handout|files?|attachment)|"
    r"given(?:\s+the)?\s+(?:source|handout|dist|app\.py|index\.js|server\.js)|"
    r"from\s+the\s+(?:handout|source\s+code|provided\s+source)|"
    r"inspect(?:ing)?\s+the\s+(?:provided\s+|attached\s+)?source)\b",
    re.IGNORECASE,
)
_BUNDLE_SUFFIXES = (".zip", ".tar.gz", ".tgz", ".tar.xz", ".txz", ".7z", ".tar.bz2")
_SINGLE_SOURCE_SUFFIXES = (".py", ".js", ".mjs", ".cjs", ".ts", ".php", ".rb", ".go", ".java", ".c", ".html")
_HANDOUT_TOP_DIRS = {"handout", "handouts", "dist", "attachments", "attachment", "player", "release"}
_HANDOUT_ARCHIVE_RE = re.compile(
    r"(?:^|[/_.-])(?:handout|dist|public|player|attachments?|release|source|src|chall(?:enge)?)(?:[/_.-]|$)",
    re.IGNORECASE,
)


def assess_source_requirement(
    source_files: list[str] | tuple[str, ...],
    *,
    description: str = "",
    writeup_text: str = "",
) -> dict[str, object]:
    """Classify whether a web challenge likely requires inspecting source code.

    Archive entries are explicitly heuristic (`verified=False`) because archives
    mix player handouts with post-CTF server repositories.
    """
    non_readme = [f for f in source_files if f and f.casefold() != "readme.md"]
    if not non_readme:
        return {
            "mode": "not_required",
            "verified": False,
            "basis": "archive_no_attachments",
            "label": "No source provided (black-box)",
            "reason": "Archive entry contains only README metadata with no source files or handout.",
        }

    readme_blackbox = bool(description and _BLACKBOX_CUE_RE.search(description))
    readme_whitebox = bool(description and _WHITEBOX_CUE_RE.search(description))
    if readme_blackbox and not readme_whitebox:
        return {
            "mode": "not_required",
            "verified": False,
            "basis": "archive_readme",
            "label": "Likely no source needed (black-box)",
            "reason": "Challenge README indicates a black-box challenge without server source.",
        }
    if readme_whitebox and not readme_blackbox:
        return {
            "mode": "required",
            "verified": False,
            "basis": "archive_readme",
            "label": "Likely requires source (white-box)",
            "reason": "Challenge README indicates source files or a player handout are part of the challenge.",
        }

    has_handout_dir = any(f.split("/", 1)[0].casefold() in _HANDOUT_TOP_DIRS for f in non_readme)
    has_handout_archive = any(
        f.casefold().endswith(_BUNDLE_SUFFIXES) and bool(_HANDOUT_ARCHIVE_RE.search(f))
        for f in non_readme
    )
    is_single_bundle = len(non_readme) == 1 and non_readme[0].casefold().endswith(_BUNDLE_SUFFIXES)
    is_single_source = (
        len(non_readme) == 1
        and "/" not in non_readme[0]
        and non_readme[0].casefold().endswith(_SINGLE_SOURCE_SUFFIXES)
        and Path(non_readme[0]).name.casefold() not in {"dockerfile", "flag", "flag.txt"}
    )

    writeup_blackbox = bool(writeup_text and _BLACKBOX_CUE_RE.search(writeup_text))
    writeup_whitebox = bool(writeup_text and _WHITEBOX_CUE_RE.search(writeup_text))
    if writeup_blackbox and not writeup_whitebox and not (has_handout_dir or has_handout_archive):
        return {
            "mode": "not_required",
            "verified": False,
            "basis": "writeup_signal",
            "label": "Likely no source needed (black-box)",
            "reason": "Reviewed public writeup indicates players solved the challenge without server source.",
        }
    if writeup_whitebox and not writeup_blackbox:
        return {
            "mode": "required",
            "verified": False,
            "basis": "writeup_signal",
            "label": "Likely requires source (white-box)",
            "reason": "Reviewed public writeup indicates players inspected provided source code.",
        }

    if has_handout_dir or has_handout_archive or is_single_bundle or is_single_source:
        return {
            "mode": "required",
            "verified": False,
            "basis": "archive_handout",
            "label": "Likely requires source (handout)",
            "reason": "Archive provides a player handout or source bundle typical of white-box web challenges (heuristic).",
        }

    return {
        "mode": "unknown",
        "verified": False,
        "basis": "archive_server_files",
        "label": "Source requirement unclear",
        "reason": (
            "Archive contains server/source files that may be a white-box handout or a post-CTF "
            "author release. Try black-box exploration first or inspect source if stuck."
        ),
    }


class CtfArchive:
    INDEX_TTL_SECONDS = 6 * 3600

    def __init__(self, root: Path, *, index_ttl_seconds: float | None = None):
        self.root = root
        self._index = None
        self._index_loaded_at: float | None = None
        self.index_ttl_seconds = (
            self.INDEX_TTL_SECONDS if index_ttl_seconds is None else index_ttl_seconds
        )

    def _git(self, args, timeout=90, max_output=16_000_000):
        env = {**os.environ, "GIT_TERMINAL_PROMPT": "0", "GIT_CONFIG_NOSYSTEM": "1",
               "GIT_CONFIG_GLOBAL": "/dev/null", "GIT_LFS_SKIP_SMUDGE": "1"}
        try:
            result = subprocess.run([
                "prlimit", "--fsize=67108864", "--cpu=60", "--",
                "git", "-c", "core.hooksPath=/dev/null", "-c", "core.fsmonitor=false",
                "-c", "credential.helper=", "-c", "protocol.allow=never",
                "-c", "protocol.https.allow=always", *args,
            ], capture_output=True, timeout=timeout, env=env, check=True)
            if len(result.stdout) > max_output:
                raise MemoryConflict("Archive content exceeds the supported size.")
            return result.stdout
        except (OSError, subprocess.SubprocessError):
            raise MemoryConflict("Archive access failed. Check Git/HTTPS connectivity; no challenge code was executed.") from None

    def _marker_stale(self, marker: Path) -> bool:
        if not marker.exists():
            return True
        try:
            age = time.time() - marker.stat().st_mtime
        except OSError:
            return True
        return age >= self.index_ttl_seconds

    def index(self, *, refresh: bool = False):
        if self._index is not None and not refresh:
            if (
                self._index_loaded_at is None
                or (time.monotonic() - self._index_loaded_at) < self.index_ttl_seconds
            ):
                return self._index
        self.root.mkdir(parents=True, exist_ok=True, mode=0o700)
        if self.root.is_symlink():
            raise MemoryConflict("Archive storage cannot be a symlink.")
        with (self.root / "index.lock").open("a") as lock:
            fcntl.flock(lock.fileno(), fcntl.LOCK_EX)
            repo = self.root / "metadata.git"
            marker = self.root / "index.updated"
            if repo.is_symlink() or marker.is_symlink():
                raise MemoryConflict("Archive index cannot be a symlink.")
            if not repo.exists():
                temporary = Path(tempfile.mkdtemp(prefix="index-", dir=self.root)) / "metadata.git"
                self._git(["clone", "--quiet", "--bare", "--filter=blob:none", "--depth=1",
                           "--single-branch", "--branch=main", REPOSITORY + ".git", str(temporary)])
                temporary.rename(repo)
                marker.write_text("", encoding="utf-8")
            elif refresh or self._marker_stale(marker):
                try:
                    self._git(["--git-dir=" + str(repo), "fetch", "--quiet", "--filter=blob:none",
                               "--depth=1", "origin", "+refs/heads/main:refs/heads/main"])
                    marker.write_text("", encoding="utf-8")
                except MemoryConflict:
                    logger.warning("Archive index refresh failed; continuing with pinned local metadata.")
            revision = self._git(["--git-dir=" + str(repo), "rev-parse", "HEAD"]).decode().strip()
            if not re.fullmatch(r"[a-f0-9]{40}", revision):
                raise MemoryConflict("Archive revision could not be pinned.")
            paths = self._git(["--git-dir=" + str(repo), "ls-tree", "-r", "-z", "--name-only", revision])
            names = [p.decode("utf-8", errors="replace") for p in paths.split(b"\0") if p]
            self._index = (revision, names)
            self._index_loaded_at = time.monotonic()
            return self._index

    def _readme(self, revision, path):
        url = f"https://raw.githubusercontent.com/sajjadium/ctf-archives/{revision}/{quote(path, safe='/')}/README.md"
        try:
            with httpx.Client(timeout=15, follow_redirects=False, trust_env=True) as client:
                with client.stream("GET", url) as response:
                    response.raise_for_status()
                    data = bytearray()
                    for chunk in response.iter_bytes():
                        data.extend(chunk)
                        if len(data) > 16384:
                            raise MemoryConflict("Archive description exceeds the supported size.")
                    return without_flags(data.decode("utf-8", errors="replace"))[:4000]
        except httpx.HTTPError:
            raise MemoryConflict("The pinned challenge description could not be read.") from None

    def search(self, query, limit=5, min_year=None):
        revision, names = self.index()
        candidates = set()
        for name in names:
            parts = name.split("/")
            if name.endswith("/README.md") and any(p.casefold() == "web" for p in parts):
                web = next(i for i, p in enumerate(parts) if p.casefold() == "web")
                if len(parts) == web + 3:
                    path = name.removesuffix("/README.md")
                    if SAFE_PATH.fullmatch(path):
                        candidates.add(path)
        words = [w for w in re.findall(r"[a-z0-9_]+", query.casefold())
                 if w not in {
                     "i", "me", "my", "we", "us", "you", "your", "a", "an", "the", "this", "that",
                     "these", "those", "and", "or", "of", "for", "to", "in", "on", "is", "are",
                     "be", "with", "want", "would", "like", "please", "can", "could", "should",
                     "train", "practice", "web", "ctf", "ctfs", "attacks", "challenge",
                     "challenges", "find", "some", "new", "interesting", "enjoy", "good", "best",
                 }]
        if min_year is None and re.search(r"\bnew\b", query.casefold()):
            min_year = 2025
        def path_year(path):
            return int(max(re.findall(r"/(20[0-9]{2})(?:/|$)", path) or ["0000"]))
        def rank(path):
            hits = sum(w in path.casefold() for w in words)
            return (-hits, -path_year(path), path.casefold())
        ranked = sorted((path for path in candidates if path_year(path) >= (min_year or 0)), key=rank)
        # Inspect a bounded shortlist concurrently. The archive has no semantic
        # index; broad requests are intentionally reported as shallow metadata.
        shortlist = ranked[:max(limit * 2, 8)]
        def describe(path):
            try:
                return path, self._readme(revision, path)
            except MemoryConflict:
                return path, None
        with ThreadPoolExecutor(max_workers=min(4, len(shortlist) or 1)) as pool:
            descriptions = dict(pool.map(describe, shortlist))
        entries = []
        for path in shortlist:
            description = descriptions[path]
            if description is None:
                continue
            match = sum(word in (path + " " + description).casefold() for word in words)
            if words and match == 0:
                continue
            year = path_year(path)
            source_files = [name.removeprefix(path + "/") for name in names
                            if name.startswith(path + "/") and SAFE_PATH.fullmatch(name)][:100]
            record = {
                "repository": REPOSITORY, "revision": revision, "path": archive_path(path),
                "title": path.split("/")[-1].replace("_", " "), "description": description,
                "source_url": f"{REPOSITORY}/tree/{revision}/{quote(path, safe='/')}",
                "category": "web", "year": year or None, "topic": words[0] if words else "web",
                "license_status": "needs_per_challenge_review",
                "hosting_status": "auto_prepare_available", "topic_match_verified": False,
                "name_or_description_matches": match, "trust": "untrusted_archive_metadata",
                "source_files": source_files,
                "source_requirement": assess_source_requirement(source_files, description=description),
            }
            record["source_identity_hash"] = content_hash({"repository": REPOSITORY, "revision": revision, "path": path})
            record["snapshot_hash"] = content_hash(record)
            entries.append(record)
        entries.sort(key=lambda r: (-r["name_or_description_matches"],
                                    -(r["year"] or 0), r["path"]))
        return {"entries": entries[:limit], "revision": revision, "indexed_web_challenges": len(candidates),
                "search_scope": "recency/name shortlist with bounded README and writeup research",
                "warning": "Recommendations are metadata/writeup assessments, not working-lab validation."}

    def files(self, record):
        _, names = self.index()
        prefix = archive_path(record["path"]) + "/"
        files = [name.removeprefix(prefix) for name in names if name.startswith(prefix)]
        return {"source_url": record["source_url"], "revision": record["revision"],
                "files": files[:100], "total_files": len(files),
                "warning": "Source may contain flags/solutions. It is materialized only after explicit build approval."}

    def materialize(self, record, destination):
        """Download one pinned archive folder for an explicitly approved build.

        Git's lazy blob hydration is intentionally avoided (it can stall on a
        blobless clone). Only the fixed raw GitHub host is used, with bounded
        concurrency, sizes and safe relative paths. No checkout/hook executes.
        """
        destination = Path(destination)
        if destination.exists() and any(destination.iterdir()):
            raise MemoryConflict("A non-empty source staging directory cannot be reused.")
        destination.mkdir(parents=True, exist_ok=True, mode=0o700)
        files = record.get("source_files") or []
        if not files or len(files) > 200:
            raise MemoryConflict("This challenge's source file set is unavailable or too large for auto-build.")
        revision = record["revision"]
        base_path = archive_path(record["path"])
        total = 0
        lock = __import__("threading").Lock()
        def fetch(relative):
            nonlocal total
            full_path = archive_path(base_path + "/" + relative)
            url = (f"https://raw.githubusercontent.com/sajjadium/ctf-archives/{revision}/"
                   f"{quote(full_path, safe='/')}")
            try:
                with httpx.Client(timeout=30, follow_redirects=False, trust_env=True) as client:
                    with client.stream("GET", url) as response:
                        response.raise_for_status()
                        data = bytearray()
                        for chunk in response.iter_bytes():
                            data.extend(chunk)
                            if len(data) > 32_000_000:
                                raise MemoryConflict("A source file exceeds the build size limit.")
            except httpx.HTTPError:
                raise MemoryConflict("A pinned challenge source file could not be downloaded.") from None
            with lock:
                total += len(data)
                if total > 64_000_000:
                    raise MemoryConflict("The source exceeds the total build size limit.")
            target = destination / relative
            target.parent.mkdir(parents=True, exist_ok=True, mode=0o755)
            if target.is_symlink():
                raise MemoryConflict("Unsafe source destination.")
            with target.open("xb") as output:
                output.write(data)
            target.chmod(0o755 if target.suffix.lower() in {".sh", ".bash"} else 0o644)
            return relative
        with ThreadPoolExecutor(max_workers=4) as pool:
            list(pool.map(fetch, files))
        return self._unpack_bundled_source(destination, destination.parent / (destination.name + "-unpacked"))

    @staticmethod
    def _unpack_bundled_source(root, destination):
        archives = [p for p in root.iterdir() if p.is_file() and p.name.lower().endswith(
            (".zip", ".tar.gz", ".tgz"))]
        if len(archives) != 1 or len(list(root.iterdir())) > 4:
            return root
        bundle = archives[0]
        target_root = destination / "unpacked"
        target_root.mkdir(parents=True, mode=0o700)
        total = 0
        if bundle.suffix == ".zip":
            with zipfile.ZipFile(bundle) as archive:
                infos = archive.infolist()
                if len(infos) > 1000:
                    raise MemoryConflict("Bundled source contains too many files.")
                for info in infos:
                    name = info.filename.replace("\\", "/")
                    parts = name.split("/")
                    if name.startswith("/") or ".." in parts or "." in parts:
                        raise MemoryConflict("Bundled source contains an unsafe path.")
                    mode = info.external_attr >> 16
                    if mode & 0o170000 == 0o120000:
                        raise MemoryConflict("Bundled source contains a symlink.")
                    total += info.file_size
                    if info.file_size > 32_000_000 or total > 64_000_000:
                        raise MemoryConflict("Bundled source is too large.")
                for info in infos:
                    name = info.filename.replace("\\", "/")
                    target = target_root / name
                    if info.is_dir():
                        target.mkdir(parents=True, exist_ok=True, mode=0o755)
                        continue
                    target.parent.mkdir(parents=True, exist_ok=True, mode=0o755)
                    with archive.open(info) as source, target.open("xb") as output:
                        shutil.copyfileobj(source, output, length=1024 * 1024)
                    unix_mode = (info.external_attr >> 16) & 0o777
                    is_exec = bool(unix_mode & 0o111) or target.suffix.lower() in {".sh", ".bash"}
                    target.chmod(0o755 if is_exec else 0o644)
        else:
            with tarfile.open(bundle, mode="r:*") as archive:
                members = archive.getmembers()
                if len(members) > 1000:
                    raise MemoryConflict("Bundled source contains too many files.")
                for member in members:
                    parts = member.name.replace("\\", "/").split("/")
                    if (member.name.replace("\\", "/").startswith("/") or ".." in parts or "." in parts
                            or member.issym() or member.islnk() or not (member.isfile() or member.isdir())):
                        raise MemoryConflict("Bundled source contains unsafe paths, links or file types.")
                    total += member.size
                    if member.size > 32_000_000 or total > 64_000_000:
                        raise MemoryConflict("Bundled source is too large.")
                for member in members:
                    target = target_root / member.name.replace("\\", "/")
                    if member.isdir():
                        target.mkdir(parents=True, exist_ok=True, mode=0o755)
                        continue
                    target.parent.mkdir(parents=True, exist_ok=True, mode=0o755)
                    source = archive.extractfile(member)
                    with source, target.open("xb") as output:
                        shutil.copyfileobj(source, output, length=1024 * 1024)
                    is_exec = bool(member.mode & 0o111) or target.suffix.lower() in {".sh", ".bash"}
                    target.chmod(0o755 if is_exec else 0o644)
        visible = [p for p in target_root.iterdir() if p.name != "__MACOSX"]
        return visible[0] if len(visible) == 1 and visible[0].is_dir() else target_root
