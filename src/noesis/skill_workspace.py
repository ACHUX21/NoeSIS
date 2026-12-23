"""Deterministic, learner-visible competency evidence coverage.

This service counts records and states evidence gaps. It never computes a
proficiency score, calibrated difficulty, rank, mastery or a weakness grade.
Unknown evidence is explicitly not represented as a zero skill level.
"""

import json

from .formative import checked_record
from .memory import MemoryConflict, now


PRACTICE_QUERIES = {
    "web.http": "recent web CTFs covering HTTP behavior",
    "web.authentication": "recent authentication and session CTFs",
    "web.authorization": "recent access control CTFs",
    "web.injection.sql": "new SQL injection CTFs",
    "web.client.xss": "new XSS CTFs",
    "web.server.ssrf": "recent SSRF challenges",
    "web.api.authorization": "recent IDOR and API authorization CTFs",
    "web.source_review": "recent source review web CTFs",
}

EVIDENCE_LABELS = {
    "no_evidence_recorded": "No evidence recorded",
    "guided_practice_recorded": "Guided practice recorded",
    "assisted_challenge_completion": "Assisted completion recorded",
    "formative_rubric_bound": "Rubric attached",
    "learner_reviewed_guided_feedback": "Feedback reviewed",
}


def _blank():
    return {
        "attempt_ids": set(), "guided_attempts": 0, "active_attempts": 0,
        "closed_attempts": 0, "assisted_ctf_runs": 0, "assisted_solves": 0,
        "assistance_records": 0, "artifacts": 0, "exposures": 0,
        "formative_rubrics": 0, "formative_proposals": 0, "formative_reviews": 0,
        "reviewed_feedback_items": 0, "latest_activity_at": None, "latest_session_id": None,
    }


def practice_query(skill_id):
    return PRACTICE_QUERIES.get(skill_id, "recent web challenges with a clear learning objective")


class SkillWorkspace:
    def __init__(self, learning):
        self.learning = learning
        self.memory = learning.memory

    def overview(self):
        catalog = self.learning.catalog
        policy = self.learning.formative.policy
        by_id = {skill.id: skill for skill in catalog.skills}
        observable = [skill for skill in catalog.skills if skill.criteria]
        counts = {skill.id: _blank() for skill in catalog.skills}
        newest = [None]

        def touch(skill_id, stamp, session_id=None):
            if skill_id not in counts or not stamp:
                return
            if newest[0] is None or stamp > newest[0]:
                newest[0] = stamp
            current = counts[skill_id]["latest_activity_at"]
            if current is None or stamp > current:
                counts[skill_id]["latest_activity_at"] = stamp
                if session_id:
                    counts[skill_id]["latest_session_id"] = session_id

        with self.memory.read_connect() as db:
            attempt_rows = db.execute("SELECT * FROM challenge_attempts").fetchall()
            live_rows = db.execute(
                "SELECT l.id, l.status, l.created_at, l.completed_at, l.attempt_id, "
                "a.session_id FROM live_ctfs l JOIN challenge_attempts a ON a.id=l.attempt_id",
            ).fetchall()
            grouped = {
                "hints": dict(db.execute(
                    "SELECT attempt_id, COUNT(*) FROM hint_events GROUP BY attempt_id",
                ).fetchall()),
                "artifacts": dict(db.execute(
                    "SELECT attempt_id, COUNT(*) FROM artifacts GROUP BY attempt_id",
                ).fetchall()),
                "exposures": dict(db.execute(
                    "SELECT attempt_id, COUNT(*) FROM challenge_exposure GROUP BY attempt_id",
                ).fetchall()),
            }
            rubric_rows = db.execute("SELECT * FROM attempt_rubrics").fetchall()
            proposal_rows = db.execute("SELECT * FROM rubric_proposals").fetchall()
            review_rows = db.execute("SELECT * FROM formative_reviews").fetchall()

        attempt_skills = {}
        distinct_attempts = set()
        other_ontology_attempts = 0
        for row in attempt_rows:
            if row["ontology_version"] != catalog.version:
                other_ontology_attempts += 1
                continue
            try:
                skills = json.loads(row["skill_ids"])
            except (TypeError, ValueError):
                raise MemoryConflict("A stored competency snapshot could not be read.") from None
            valid = [skill_id for skill_id in skills if skill_id in by_id]
            attempt_skills[row["id"]] = valid
            if valid:
                distinct_attempts.add(row["id"])
            for skill_id in valid:
                item = counts[skill_id]
                item["attempt_ids"].add(row["id"])
                item["guided_attempts"] += 1
                item["active_attempts" if row["status"] == "active" else "closed_attempts"] += 1
                touch(skill_id, row["closed_at"] or row["created_at"], row["session_id"])

        for name, key in (("hints", "assistance_records"), ("artifacts", "artifacts"),
                          ("exposures", "exposures")):
            for attempt_id, amount in grouped[name].items():
                for skill_id in attempt_skills.get(attempt_id, []):
                    counts[skill_id][key] += amount

        solved_ids = set()
        for row in live_rows:
            for skill_id in attempt_skills.get(row["attempt_id"], []):
                item = counts[skill_id]
                item["assisted_ctf_runs"] += 1
                if row["status"] == "solved":
                    item["assisted_solves"] += 1
                    solved_ids.add(row["id"])
                touch(skill_id, row["completed_at"] or row["created_at"], row["session_id"])

        rubric_by_attempt = {row["attempt_id"]: row for row in rubric_rows}
        for attempt_id, row in rubric_by_attempt.items():
            for skill_id in attempt_skills.get(attempt_id, []):
                counts[skill_id]["formative_rubrics"] += 1
                touch(skill_id, row["created_at"])

        for row in proposal_rows:
            record = checked_record(row["payload"])
            skill_id = record.get("submission", {}).get("skill_id")
            if skill_id not in counts:
                continue
            counts[skill_id]["formative_proposals"] += 1
            touch(skill_id, row["created_at"])

        for row in review_rows:
            record = checked_record(row["payload"])
            for skill_result in record.get("calculation_at_review", {}).get("skills", []):
                skill_id = skill_result.get("skill_id")
                if skill_id not in counts:
                    continue
                counts[skill_id]["formative_reviews"] += 1
                counts[skill_id]["reviewed_feedback_items"] += sum(
                    criterion.get("status") == "reviewed_guided_feedback"
                    for criterion in skill_result.get("criteria", [])
                )
                touch(skill_id, row["created_at"])

        skills = []
        for skill in observable:
            item = counts[skill.id]
            if item["formative_reviews"]:
                evidence_class = "learner_reviewed_guided_feedback"
            elif item["formative_rubrics"]:
                evidence_class = "formative_rubric_bound"
            elif item["assisted_solves"]:
                evidence_class = "assisted_challenge_completion"
            elif item["guided_attempts"]:
                evidence_class = "guided_practice_recorded"
            else:
                evidence_class = "no_evidence_recorded"

            prerequisites = [
                {"id": ref, "name": by_id[ref].name,
                 "has_guided_attempt": counts[ref]["guided_attempts"] > 0}
                for ref in skill.prerequisites
            ]
            gaps = [{
                "code": "independent_evidence_unavailable",
                "label": "No independent evidence",
                "detail": "Independent assessment is unavailable; guided practice, flags, artifacts and self-review are not independent proof.",
            }]
            if not item["guided_attempts"]:
                gaps.append({
                    "code": "no_guided_attempt", "label": "No guided attempt recorded",
                    "detail": "This is an evidence gap, not evidence that the competency is weak.",
                })
            if not item["artifacts"]:
                gaps.append({
                    "code": "no_learner_artifact", "label": "No learner artifact attached",
                    "detail": "Artifacts would show what you observed; none are linked to this competency yet.",
                })
            if not item["formative_rubrics"]:
                gaps.append({
                    "code": "no_formative_rubric", "label": "No formative rubric attached",
                    "detail": "Without a rubric-bound attempt, no reproducible guided feedback is available.",
                })
            if not item["formative_reviews"]:
                gaps.append({
                    "code": "no_reviewed_feedback", "label": "No learner-reviewed feedback",
                    "detail": "Examiner proposals are only proposals until the learner explicitly reviews them.",
                })
            missing = [p["name"] for p in prerequisites if not p["has_guided_attempt"]]
            if missing:
                gaps.append({
                    "code": "prerequisite_evidence_missing", "label": "Prerequisite evidence missing",
                    "detail": "No guided attempt is linked for: " + ", ".join(missing) + ". This does not mean you lack the prerequisite.",
                })
            if item["assisted_solves"]:
                gaps.append({
                    "code": "assisted_completion_not_independent",
                    "label": "Flag/self-reported completion is assisted practice",
                    "detail": "A verified generated flag shows challenge completion, not independent mastery.",
                })
            if item["assistance_records"]:
                gaps.append({
                    "code": "assistance_present", "label": "Assistance is recorded separately",
                    "detail": "Guided hints and other assistance remain exposure records, never proficiency evidence.",
                })

            if not item["guided_attempts"]:
                next_step = {
                    "label": "Find a guided challenge", "action": "discover_ctf",
                    "detail": "Start one authorized challenge, attach what you observed, and keep proficiency unassessed.",
                }
            elif not item["formative_rubrics"]:
                next_step = {
                    "label": "Open the evidence conversation", "action": "open_session",
                    "detail": "Open the linked conversation, then use Learning record to attach the formative rubric.",
                }
            elif not item["formative_reviews"]:
                next_step = {
                    "label": "Review guided feedback", "action": "open_session",
                    "detail": "Open the linked conversation, then explicitly review the Examiner's proposal in Learning record.",
                }
            else:
                next_step = {
                    "label": "Collect another evidence sample", "action": "discover_ctf",
                    "detail": "Independent exams are unavailable; a fresh challenge adds another guided sample, not a score.",
                }
            next_step.update({
                "query": practice_query(skill.id), "skill_id": skill.id,
                "session_id": item["latest_session_id"],
            })

            skills.append({
                "id": skill.id, "name": skill.name, "parent": skill.parent,
                "prerequisites": skill.prerequisites, "criteria": skill.criteria,
                "assessment_status": "unassessed", "proficiency": None,
                "mastery": "unassessed", "correctness_verified": False,
                "independent_evidence": False, "evidence_class": evidence_class,
                "evidence_label": EVIDENCE_LABELS[evidence_class],
                "activity": {
                    key: item[key] for key in (
                        "guided_attempts", "active_attempts", "closed_attempts",
                        "assisted_ctf_runs", "assisted_solves", "assistance_records",
                        "artifacts", "exposures", "formative_rubrics", "formative_proposals",
                        "formative_reviews", "reviewed_feedback_items",
                        "latest_activity_at", "latest_session_id",
                    )
                },
                "prerequisite_evidence": prerequisites, "evidence_gaps": gaps,
                "next_step": next_step,
            })

        def priority(entry):
            item = counts[entry["id"]]
            prereq_gaps = sum(not p["has_guided_attempt"] for p in entry["prerequisite_evidence"])
            if not item["guided_attempts"]:
                return (0 if not prereq_gaps else 1, prereq_gaps, -len(entry["criteria"]), entry["id"])
            if not item["formative_reviews"]:
                return (2, prereq_gaps, -item["guided_attempts"], entry["id"])
            return (3, prereq_gaps, -item["guided_attempts"], entry["id"])

        recommended = []
        for entry in sorted(skills, key=priority)[:3]:
            item = counts[entry["id"]]
            if not item["guided_attempts"]:
                reason = "No guided evidence is recorded; start with a challenge that has a clear observable objective."
            elif not item["formative_rubrics"]:
                reason = "Guided practice exists, but no reproducible rubric is attached to its evidence."
            elif not item["formative_reviews"]:
                reason = "A rubric is attached, but the guided feedback has not been learner-reviewed."
            else:
                reason = "Reviewed feedback exists; collect a fresh sample rather than assigning a proficiency score."
            recommended.append({
                "skill_id": entry["id"], "name": entry["name"], "reason": reason,
                "query": entry["next_step"]["query"], "action": entry["next_step"]["action"],
                "session_id": item["latest_session_id"],
            })

        return {
            "generated_at": now(),
            "ontology": {
                "version": catalog.version, "status": catalog.status,
                "description": catalog.description, "content_hash": catalog.content_hash,
            },
            "policy": {
                "proficiency_policy": "not_implemented", "score_kind": "evidence_coverage_not_skill_score",
                "proficiency": None, "mastery": "unassessed", "correctness_verified": False,
                "independent_assessment": "unavailable", "unknown_means": "unknown_not_zero",
                "weights": "not_used_or_shown",
            },
            "summary": {
                "observable_skills": len(skills),
                "skills_with_guided_activity": sum(bool(counts[s.id]["guided_attempts"]) for s in observable),
                "skills_with_feedback_reviews": sum(bool(counts[s.id]["formative_reviews"]) for s in observable),
                "skills_without_recorded_evidence": sum(not counts[s.id]["guided_attempts"] for s in observable),
                "distinct_guided_attempts": len(distinct_attempts),
                "assisted_ctf_solves": len(solved_ids),
                "independent_assessments": 0,
                "attempts_from_other_ontology_versions": other_ontology_attempts,
                "latest_activity_at": newest[0],
                "proficiency": None,
            },
            "system_gaps": [
                {
                    "code": "independent_assessment_unavailable", "label": "Independent exams are not implemented",
                    "detail": "NoeSIS cannot yet verify independent performance in an unseen, protected challenge.",
                },
                {
                    "code": "proficiency_unassessed", "label": "No proficiency score is possible",
                    "detail": "Guided attempts, flags, artifacts and learner-reviewed feedback do not award mastery.",
                },
                {
                    "code": "difficulty_uncalibrated", "label": "Difficulty is not calibrated",
                    "detail": "Suggested next steps are an evidence path, not a difficulty or readiness ranking.",
                },
                {
                    "code": "failures_not_learner_failures", "label": "Infrastructure failures are not learner failures",
                    "detail": "Broken labs, invalid assessment items and unavailable providers are excluded from learner judgments.",
                },
            ],
            "rubric_criteria": [
                {"id": criterion.id, "dimension": criterion.dimension, "description": criterion.description}
                for criterion in policy.criteria
            ],
            "recommended_next": recommended, "skills": skills,
        }
