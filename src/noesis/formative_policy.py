"""Pure, reproducible formative calculation; deliberately not a skill scorer."""

import json
from decimal import Decimal, ROUND_HALF_UP
from pathlib import Path
from typing import Literal

from pydantic import BaseModel, ConfigDict, Field, model_validator

from .challenges import content_hash
from .skills import SkillCatalog


class PolicyModel(BaseModel):
    model_config = ConfigDict(extra="forbid", frozen=True)


class FeedbackCriterion(PolicyModel):
    id: str = Field(pattern=r"^[a-z_]{1,80}$")
    dimension: Literal["theory", "methodology"]
    description: str = Field(min_length=1, max_length=1000)
    demonstrated: str = Field(min_length=1, max_length=1000)
    partial: str = Field(min_length=1, max_length=1000)
    not_demonstrated: str = Field(min_length=1, max_length=1000)


class Dimension(PolicyModel):
    id: Literal["theory", "practical", "independence", "methodology", "transfer", "retention"]
    weight: int = Field(ge=1, le=100, strict=True)


class PolicyReview(PolicyModel):
    scope: Literal["formative_criteria_and_calculation_rules"]
    method: str
    reviewed_at: str
    status: Literal["provisional"]
    limitations: str


class FeedbackPolicy(PolicyModel):
    version: str = Field(min_length=1, max_length=80)
    ontology_version: str
    review: PolicyReview
    dimensions: list[Dimension] = Field(min_length=6, max_length=6)
    criteria: list[FeedbackCriterion] = Field(min_length=3, max_length=3)
    judgment_values: dict[str, int | None]
    dimension_rule: Literal["equal_criteria_require_complete_dimension"]
    composite_rule: Literal["suppress_until_all_dimensions_assessed"]
    correlation_rule: Literal["latest_review_per_attempt_skill_criterion_no_cross_attempt_aggregation"]
    excluded_outcomes: list[Literal["infrastructure_failure", "invalid_lab"]]
    mastery_promotion: Literal["disabled"]

    @model_validator(mode="after")
    def valid_policy(self):
        if len({d.id for d in self.dimensions}) != 6 or sum(d.weight for d in self.dimensions) != 100:
            raise ValueError("Dimensions must be unique and weights must sum to 100.")
        if len({c.id for c in self.criteria}) != len(self.criteria):
            raise ValueError("Criterion IDs must be unique.")
        if self.judgment_values != {
            "demonstrated": 100, "partial": 50, "not_demonstrated": 0, "insufficient_evidence": None,
        }:
            raise ValueError("Unsupported judgment scale.")
        if set(self.excluded_outcomes) != {"infrastructure_failure", "invalid_lab"}:
            raise ValueError("Infrastructure and invalid labs must be excluded.")
        return self

    @classmethod
    def bundled(cls):
        return cls.model_validate_json(
            (Path(__file__).parent / "catalog" / "guided_feedback.json").read_text("utf-8")
        )


def snapshot(policy: FeedbackPolicy, ontology: SkillCatalog) -> dict:
    if policy.ontology_version != ontology.version:
        raise ValueError("Rubric requires its declared competency ontology.")
    record = {"policy": policy.model_dump(mode="json"), "ontology": ontology.model_dump(mode="json")}
    return record | {"revision_hash": content_hash(record)}


def checked_snapshot(payload: str) -> dict:
    record = json.loads(payload)
    base = {key: value for key, value in record.items() if key != "revision_hash"}
    if record["revision_hash"] != content_hash(base):
        raise ValueError("Rubric snapshot hash mismatch.")
    policy = FeedbackPolicy.model_validate(base["policy"])
    ontology = SkillCatalog.model_validate(base["ontology"])
    if snapshot(policy, ontology) != record:
        raise ValueError("Rubric snapshot identity mismatch.")
    return record


def calculate(record: dict, skill_ids: list[str], decisions: list[dict], *, outcome=None, blocked_reason=None) -> dict:
    """Ordered, service-validated review decisions; no model-supplied numbers.

    Each criterion is represented once, using its latest review. Missing,
    rejected, uncertain or broken evidence is unknown, never zero. This is
    within one attempt only: repeated performances are not independent samples.
    """
    policy = FeedbackPolicy.model_validate(record["policy"])
    latest = {}
    for decision in decisions:
        if decision["skill_id"] not in skill_ids:
            raise ValueError("Calculation competency is outside this attempt.")
        for rating in decision["ratings"]:
            if rating["criterion_id"] not in {c.id for c in policy.criteria}:
                raise ValueError("Calculation criterion is outside this rubric.")
            latest[(decision["skill_id"], rating["criterion_id"])] = {
                **rating, "review_ref": decision["review_ref"], "proposal_ref": decision["proposal_ref"],
                "accepted": decision["accepted"],
            }
    # Preserve exact effective inputs, not a growing copy of every superseded
    # review. The append-only ledger retains the discarded decisions separately.
    effective = {}
    for decision in decisions:
        for rating in decision["ratings"]:
            effective[(decision["skill_id"], rating["criterion_id"])] = {
                **decision, "ratings": [rating],
                "evidence_manifest": [
                    m for m in decision["evidence_manifest"] if m["ref"] in rating["evidence_refs"]
                ],
            }
    effective_inputs = [effective[key] for key in sorted(effective)]
    reason = blocked_reason or ("invalid_learning_environment" if outcome in policy.excluded_outcomes else None)
    skills = []
    for skill_id in skill_ids:
        criteria = []
        for definition in policy.criteria:
            decision = latest.get((skill_id, definition.id))
            value = None
            if decision and decision["accepted"] and decision["uncertainty"] != "high" and not reason:
                value = policy.judgment_values[decision["judgment"]]
            criteria.append({
                "criterion_id": definition.id, "dimension": definition.dimension, "value": value,
                "status": "reviewed_guided_feedback" if value is not None else "unknown",
                "review_ref": decision["review_ref"] if decision else None,
                "proposal_ref": decision["proposal_ref"] if decision else None,
            })
        dimensions = []
        for dimension in policy.dimensions:
            relevant = [c for c in criteria if c["dimension"] == dimension.id]
            known = [c["value"] for c in relevant if c["value"] is not None]
            complete = bool(relevant) and len(known) == len(relevant)
            value = float((sum(Decimal(v) for v in known) / len(known)).quantize(
                Decimal("0.1"), rounding=ROUND_HALF_UP,
            )) if complete else None
            dimensions.append({
                "id": dimension.id, "weight": dimension.weight, "value": value,
                "known_criteria": len(known), "required_criteria": len(relevant),
                "status": "reviewed_guided_feedback" if complete else "unknown",
            })
        skills.append({
            "skill_id": skill_id, "criteria": criteria, "dimensions": dimensions,
            "assessed_weight_percent": sum(d["weight"] for d in dimensions if d["value"] is not None),
            "reviewed_criterion_count": sum(c["value"] is not None for c in criteria),
            "composite": None, "proficiency": None, "rank": None, "mastery": "unassessed",
        })
    inputs = {"rubric_hash": record["revision_hash"], "skill_ids": skill_ids, "decisions": effective_inputs,
              "outcome": outcome, "blocked_reason": blocked_reason}
    return {
        "rubric_hash": record["revision_hash"], "policy_version": policy.version,
        "input_hash": content_hash(inputs), "inputs": inputs, "skills": skills,
        "blocked_reason": reason, "evidence_class": "learner_reviewed_guided_feedback",
        "correctness_verified": False, "independent_evidence": False, "proficiency_changed": False,
        "composite": None, "promotion_allowed": False, "confidence": "uncalibrated",
    }
