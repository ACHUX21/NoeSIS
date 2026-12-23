"""Read-only curated challenge metadata. Loading a catalog never fetches or runs code."""

import hashlib
import json
import re
from datetime import date
from pathlib import PurePosixPath
from typing import Literal
from urllib.parse import urlsplit

from pydantic import BaseModel, ConfigDict, Field, field_validator, model_validator

from .skills import SkillCatalog

def content_hash(value: dict) -> str:
    return hashlib.sha256(json.dumps(value, sort_keys=True, ensure_ascii=False,
                                    separators=(",", ":")).encode()).hexdigest()


class CatalogModel(BaseModel):
    model_config = ConfigDict(extra="forbid", frozen=True)


class ChallengeSource(CatalogModel):
    id: str = Field(pattern=r"^[a-z0-9][a-z0-9.-]{0,99}$")
    name: str = Field(min_length=1, max_length=200)
    repository: str
    revision: str = Field(pattern=r"^[a-f0-9]{40}$")
    release_label: str = Field(max_length=200)
    metadata_path: str
    metadata_sha256: str = Field(pattern=r"^[a-f0-9]{64}$")
    license_path: str
    license_sha256: str = Field(pattern=r"^[a-f0-9]{64}$")
    license_spdx: str = Field(min_length=1, max_length=100)
    license_status: Literal["reviewed", "needs_review"]
    reviewed_at: date
    attribution: str = Field(min_length=1, max_length=1000)
    access_note: str = Field(min_length=1, max_length=2000)
    spoiler_warning: str = Field(min_length=1, max_length=1000)

    @model_validator(mode="after")
    def license_claim(self):
        if self.license_status == "reviewed" and self.license_spdx.upper() in {"UNKNOWN", "NOASSERTION", "NONE"}:
            raise ValueError("Unknown licensing cannot be labeled reviewed.")
        return self

    @field_validator("repository")
    @classmethod
    def repository_url(cls, value):
        parsed = urlsplit(value)
        if (
            parsed.scheme != "https" or parsed.hostname != "github.com"
            or parsed.username or parsed.password or parsed.port is not None
            or parsed.query or parsed.fragment
            or not re.fullmatch(r"/[A-Za-z0-9_.-]+/[A-Za-z0-9_.-]+", parsed.path)
            or any(part in {".", ".."} for part in parsed.path.split("/"))
        ):
            raise ValueError("A canonical public HTTPS GitHub repository is required.")
        return value

    @field_validator("metadata_path", "license_path")
    @classmethod
    def source_path(cls, value):
        parts = PurePosixPath(value).parts
        if (
            not value or len(value) > 300 or value.startswith("/") or not parts
            or any(part in {".", ".."} for part in value.split("/"))
            or any(c not in "abcdefghijklmnopqrstuvwxyzABCDEFGHIJKLMNOPQRSTUVWXYZ0123456789_./-" for c in value)
        ):
            raise ValueError("Source paths must be relative, bounded and traversal-free.")
        return value


class MetadataReview(CatalogModel):
    status: Literal["reviewed", "needs_review", "withdrawn"]
    scope: Literal["metadata_and_educational_mapping"]
    method: str = Field(min_length=1, max_length=500)
    reviewed_at: date
    notes: str = Field(min_length=1, max_length=2000)


class ChallengeDefinition(CatalogModel):
    id: str = Field(pattern=r"^[a-z0-9][a-z0-9.-]{0,99}$")
    version: str = Field(pattern=r"^[A-Za-z0-9][A-Za-z0-9_.-]{0,39}$")
    source_id: str
    upstream_key: str = Field(min_length=1, max_length=100)
    title: str = Field(min_length=1, max_length=200)
    description: str = Field(min_length=1, max_length=3000)
    family_id: str = Field(pattern=r"^[a-z0-9][a-z0-9.-]{0,99}$")
    family_rationale: str = Field(min_length=1, max_length=1000)
    difficulty: Literal["introductory", "intermediate", "advanced"]
    upstream_difficulty: int = Field(ge=1, le=6)
    skill_ids: list[str] = Field(min_length=1, max_length=5)
    prerequisites: list[str] = Field(max_length=20)
    learning_objectives: list[str] = Field(min_length=1, max_length=5)
    review: MetadataReview

    @field_validator("learning_objectives")
    @classmethod
    def objective_bounds(cls, values):
        if any(not item.strip() or len(item) > 500 for item in values) or len("\n".join(values)) > 2000:
            raise ValueError("Objectives must be non-empty and bounded.")
        return values


class ChallengeCatalog(CatalogModel):
    version: str
    ontology_version: str
    sources: list[ChallengeSource] = Field(min_length=1, max_length=50)
    entries: list[ChallengeDefinition] = Field(min_length=1, max_length=200)

    @model_validator(mode="after")
    def identities(self):
        sources = {s.id for s in self.sources}
        if len(sources) != len(self.sources) or len({e.id for e in self.entries}) != len(self.entries):
            raise ValueError("Catalog identities must be unique.")
        if len({(e.source_id, e.upstream_key) for e in self.entries}) != len(self.entries):
            raise ValueError("An upstream challenge cannot have duplicate catalog identities.")
        if any(e.source_id not in sources for e in self.entries):
            raise ValueError("Unknown challenge source.")
        return self

    def validate_skills(self, skills: SkillCatalog):
        if skills.version != self.ontology_version:
            raise ValueError("Challenge mappings require their declared ontology version.")
        for entry in self.entries:
            skills.validate_selection(entry.skill_ids)
            for prerequisite in entry.prerequisites:
                skills.definition(prerequisite)

    def entry(self, entry_id: str) -> dict:
        entry = next((e for e in self.entries if e.id == entry_id), None)
        if entry is None:
            raise KeyError("Catalog entry not found.")
        source = next(s for s in self.sources if s.id == entry.source_id)
        record = entry.model_dump(mode="json") | {
            "source": source.model_dump(mode="json"), "ontology_version": self.ontology_version,
        }
        record["revision_hash"] = content_hash(record)
        return record

    @staticmethod
    def public(record: dict) -> dict:
        # Explicitly solution-free definition schema; no downloaded source,
        # deployment manifests, reference solutions or grading material.
        source = record["source"]
        allowed = record["review"]["status"] == "reviewed" and source["license_status"] == "reviewed"
        return record | {
            "challenge_key": "catalog:" + record["id"],
            "family_key": "catalog:" + record["family_id"],
            "source_url": f"{source['repository']}/tree/{source['revision']}",
            "license_url": f"{source['repository']}/blob/{source['revision']}/{source['license_path']}",
            "start_allowed": allowed, "qualification": "not_qualified",
            "access_mode": "learner_provided_authorized_lab",
            "difficulty_calibrated": False, "independent_assessment": False,
            "lab_version_verified": False, "source_version_scope": "catalog_reference_only",
        }

    def search(self, skills: SkillCatalog, *, query="", skill_id=None, difficulty=None, review_status=None, limit=20):
        if len(query) > 200 or not 1 <= limit <= 50:
            raise ValueError("Invalid catalog search bounds.")
        if difficulty not in {None, "introductory", "intermediate", "advanced"}:
            raise ValueError("Unknown difficulty filter.")
        if review_status not in {None, "reviewed", "needs_review", "withdrawn"}:
            raise ValueError("Unknown review-status filter.")
        if skill_id:
            skills.definition(skill_id)
        matches = []
        for entry in self.entries:
            if skill_id and not any(s == skill_id or s.startswith(skill_id + ".") for s in entry.skill_ids):
                continue
            if difficulty and entry.difficulty != difficulty:
                continue
            if review_status and entry.review.status != review_status:
                continue
            text = " ".join([entry.title, entry.description, entry.id, *entry.skill_ids,
                             *entry.learning_objectives]).casefold()
            if all(word in text for word in query.casefold().split()):
                matches.append(self.public(self.entry(entry.id)))
        return {"catalog_version": self.version, "total": len(matches), "entries": matches[:limit],
                "filters": {"query": query, "skill_id": skill_id, "difficulty": difficulty, "review_status": review_status}}
