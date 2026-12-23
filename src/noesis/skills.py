"""Versioned, deliberately small competency ontology. Activity is not proficiency."""

import hashlib
import json
from pathlib import Path

from pydantic import BaseModel, ConfigDict, Field, model_validator


class SkillDefinition(BaseModel):
    model_config = ConfigDict(extra="forbid", frozen=True)
    id: str = Field(pattern=r"^web(?:\.[a-z_]+)*$")
    name: str
    parent: str | None
    prerequisites: list[str]
    criteria: list[str]


class SkillCatalog(BaseModel):
    model_config = ConfigDict(extra="forbid", frozen=True)
    version: str
    status: str
    description: str
    skills: list[SkillDefinition]

    @model_validator(mode="after")
    def validate_graph(self):
        by_id = {skill.id: skill for skill in self.skills}
        if len(by_id) != len(self.skills) or "web" not in by_id:
            raise ValueError("Competency IDs must be unique and include the web root.")
        for skill in self.skills:
            for ref in [*skill.prerequisites, *([skill.parent] if skill.parent else [])]:
                if ref not in by_id or ref == skill.id:
                    raise ValueError("Invalid competency dependency.")
        # Both prerequisite and parent edges must be acyclic.
        visited, visiting = set(), set()
        def visit(key):
            if key in visiting:
                raise ValueError("Competency dependencies contain a cycle.")
            if key in visited:
                return
            visiting.add(key)
            skill = by_id[key]
            for ref in [*skill.prerequisites, *([skill.parent] if skill.parent else [])]:
                visit(ref)
            visiting.remove(key)
            visited.add(key)
        for key in by_id:
            visit(key)
        return self

    @classmethod
    def bundled(cls):
        return cls.model_validate_json(
            (Path(__file__).parent / "catalog" / "web_skills.json").read_text("utf-8")
        )

    @property
    def content_hash(self):
        value = json.dumps(self.model_dump(), sort_keys=True, separators=(",", ":"))
        return hashlib.sha256(value.encode()).hexdigest()

    def definition(self, skill_id: str) -> SkillDefinition:
        for skill in self.skills:
            if skill.id == skill_id:
                return skill
        raise ValueError("Unknown competency.")

    def validate_selection(self, skill_ids: list[str]):
        if len(set(skill_ids)) != len(skill_ids):
            raise ValueError("Duplicate competency IDs are not allowed.")
        for skill_id in skill_ids:
            if not self.definition(skill_id).criteria:
                raise ValueError("Choose an observable competency, not a whole domain.")
