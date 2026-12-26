import type { LearningRecords, LiveCtf } from "../types";

export interface WriteupExportOptions {
  title: string;
  goal: string;
  sessionId?: string;
  createdAt?: number;
  ctfs?: LiveCtf[];
  records?: LearningRecords | null;
  artifactContents?: Record<string, string>;
}

export function buildSessionWriteupMarkdown(opts: WriteupExportOptions): string {
  const lines: string[] = [];
  const heading = opts.title.trim() || opts.goal.trim() || "NoeSIS Study Session";
  lines.push(`# ${heading}`, "");
  lines.push(
    "> **Guided Practice Writeup** — Exported from NoeSIS. Game points, hints, and assisted solves track practice activity and are **not** independent proficiency ratings.",
    "",
  );

  lines.push("## Session Overview", "");
  lines.push(`- **Goal:** ${opts.goal.trim() || heading}`);
  if (opts.sessionId) lines.push(`- **Session ID:** \`${opts.sessionId}\``);
  if (opts.createdAt) {
    lines.push(`- **Started:** ${new Date(opts.createdAt).toISOString()}`);
  }
  lines.push(`- **Exported:** ${new Date().toISOString()}`, "");

  const ctfs = opts.ctfs ?? [];
  if (ctfs.length > 0) {
    lines.push("## Lab Runs", "");
    lines.push("| Challenge | Skill | Status | Mode | Points | Hints |");
    lines.push("| --- | --- | --- | --- | ---: | ---: |");
    for (const ctf of ctfs) {
      lines.push(
        `| ${ctf.challenge.title.replaceAll("|", "\\|")} | \`${ctf.challenge.skill_id}\` | ${ctf.status} | ${ctf.runtime_mode} | ${ctf.points} | ${ctf.hints_used} |`,
      );
    }
    lines.push("");
  }

  const attempts = opts.records?.attempts ?? [];
  if (attempts.length > 0) {
    lines.push("## Attempts & Evidence Notebook", "");
    for (const attempt of attempts) {
      lines.push(`### ${attempt.title} (${attempt.status})`, "");
      lines.push(`- **Objective:** ${attempt.objective}`);
      if (attempt.skill_ids.length) {
        lines.push(`- **Skills:** ${attempt.skill_ids.map((s) => `\`${s}\``).join(", ")}`);
      }
      lines.push(`- **Prior exposure:** \`${attempt.prior_exposure_snapshot?.status ?? "unknown"}\``);
      lines.push(`- **Assistance events:** ${attempt.assistance.length}`);
      lines.push("");

      if (attempt.artifacts.length > 0) {
        lines.push("#### Captured Artifacts", "");
        for (const art of attempt.artifacts) {
          lines.push(`##### ${art.title} (\`${art.kind}\`)`, "");
          const body = opts.artifactContents?.[art.id];
          if (body !== undefined) {
            const fence = art.kind === "http_exchange" ? "http" : art.kind === "code_snippet" ? "" : "text";
            lines.push(`\`\`\`${fence}`, body.trimEnd(), "```", "");
          } else {
            lines.push(`*Digest:* \`${art.digest.slice(0, 16)}…\` (${art.size} bytes)`, "");
          }
        }
      }
    }
  } else {
    lines.push("## Notes", "", "_No recorded attempts or artifacts in this session yet._", "");
  }

  return lines.join("\n").trimEnd() + "\n";
}
