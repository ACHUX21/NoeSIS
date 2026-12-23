export type SkillFilter = "all" | "needs_evidence" | "practiced" | "reviewed";

interface SearchableSkill {
  id: string;
  name: string;
  criteria: string[];
  evidence_label: string;
  evidence_class: string;
  activity: { guided_attempts: number; formative_reviews: number };
  evidence_gaps: { label: string; detail: string }[];
}

export function filterSkillEvidence<T extends SearchableSkill>(
  skills: T[],
  filter: SkillFilter,
  query: string,
): T[] {
  const needle = query.trim().toLowerCase();
  return skills.filter((skill) => {
    if (filter === "practiced" && skill.activity.guided_attempts < 1) return false;
    if (filter === "reviewed" && skill.activity.formative_reviews < 1) return false;
    if (filter === "needs_evidence" &&
      skill.activity.guided_attempts > 0 &&
      skill.activity.formative_reviews > 0 &&
      skill.evidence_class === "learner_reviewed_guided_feedback") return false;
    if (!needle) return true;
    const haystack = [
      skill.id, skill.name, skill.evidence_label, ...skill.criteria,
      ...skill.evidence_gaps.flatMap((gap) => [gap.label, gap.detail]),
    ].join(" ").toLowerCase();
    return haystack.includes(needle);
  });
}

export function evidenceCountLabel(value: number, singular: string, plural = singular + "s"): string {
  return `${value} ${value === 1 ? singular : plural}`;
}
