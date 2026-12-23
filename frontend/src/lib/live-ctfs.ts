import type { SourceRequirement } from "../types";

export function safeLocalLabUrl(value: string | null): string | null {
  if (!value) return null;
  try {
    const url = new URL(value);
    const port = Number(url.port);
    if (url.protocol !== "http:" || url.hostname !== "127.0.0.1" || port < 1024 || port > 65535 ||
      url.username || url.password || url.pathname !== "/" || url.search || url.hash) return null;
    return url.href;
  } catch { return null; }
}

export function sourceRequirementBadge(req?: SourceRequirement | null): {
  shortLabel: string;
  label: string;
  reason: string;
  className: string;
  mode: SourceRequirement["mode"];
} | null {
  if (!req) return null;
  if (req.mode === "required") {
    return {
      mode: "required",
      shortLabel: req.verified ? "Source required" : "Source needed",
      label: req.label,
      reason: req.reason,
      className: "border-accent/35 bg-accent-soft text-accent",
    };
  }
  if (req.mode === "not_required") {
    return {
      mode: "not_required",
      shortLabel: req.verified ? "No source needed" : "Black-box",
      label: req.label,
      reason: req.reason,
      className: "border-success/35 bg-success/10 text-success",
    };
  }
  return {
    mode: "unknown",
    shortLabel: "Source unclear",
    label: req.label,
    reason: req.reason,
    className: "border-line bg-app text-faint",
  };
}
