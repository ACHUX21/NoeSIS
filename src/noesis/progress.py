"""Legacy unvalidated model ratings. New agents cannot write to this store."""

import json
import threading
from dataclasses import dataclass
from datetime import UTC, datetime
from pathlib import Path


@dataclass(frozen=True)
class Assessment:
    at: str
    skill: str
    score: int
    notes: str


class LearnerStore:
    """Append-only JSONL store of skill assessments.

    The app is single-user, so one profile per installation is enough. The file
    lives next to the LLM config (`progress.jsonl`) and stays server-side.
    """

    def __init__(self, path: Path) -> None:
        self.path = Path(path)
        self._lock = threading.Lock()

    def record(self, skill: str, score: int, notes: str) -> Assessment:
        assessment = Assessment(
            at=datetime.now(UTC).isoformat(timespec="seconds"),
            skill=skill.strip().lower() or "misc",
            score=max(0, min(5, int(score))),
            notes=" ".join(notes.split())[:500],
        )
        line = json.dumps(
            {
                "at": assessment.at,
                "skill": assessment.skill,
                "score": assessment.score,
                "notes": assessment.notes,
            },
            ensure_ascii=False,
        )
        with self._lock:
            self.path.parent.mkdir(parents=True, exist_ok=True)
            with self.path.open("a", encoding="utf-8") as handle:
                handle.write(line + "\n")
        return assessment

    def assessments(self, limit: int | None = None) -> list[Assessment]:
        if not self.path.exists():
            return []

        items: list[Assessment] = []
        with self._lock:
            lines = self.path.read_text("utf-8").splitlines()
        for line in lines:
            line = line.strip()
            if not line:
                continue
            try:
                data = json.loads(line)
                items.append(
                    Assessment(
                        at=str(data["at"]),
                        skill=str(data["skill"]),
                        score=int(data["score"]),
                        notes=str(data.get("notes", "")),
                    )
                )
            except (KeyError, TypeError, ValueError):
                continue
        return items[-limit:] if limit else items

    def summary(self) -> str:
        """Short text profile the Examiner can read at the start of a session."""
        items = self.assessments()
        if not items:
            return (
                "No assessments recorded yet. Proficiency is unknown; "
                "ask a practical question without inventing a skill score."
            )

        by_skill: dict[str, list[int]] = {}
        for item in items:
            by_skill.setdefault(item.skill, []).append(item.score)

        lines = ["Skill profile (0-5):"]
        for skill in sorted(
            by_skill,
            key=lambda name: (-(sum(by_skill[name]) / len(by_skill[name])), name),
        ):
            scores = by_skill[skill]
            average = sum(scores) / len(scores)
            plural = "s" if len(scores) != 1 else ""
            lines.append(f"- {skill}: average {average:.1f} over {len(scores)} assessment{plural}")

        lines.append("")
        lines.append("Recent notes:")
        for item in items[-6:]:
            lines.append(f"- {item.at[:10]} · {item.skill} {item.score}/5 — {item.notes}")
        return "\n".join(lines)
