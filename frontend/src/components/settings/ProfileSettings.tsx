import type { UserProfile } from "../../types";
import { Icon, type IconName } from "../icons";
import { cardClass, inputClass, labelClass } from "./shared";

type ProfileField = {
  key: keyof UserProfile;
  label: string;
  placeholder: string;
  type?: "text" | "email";
  icon: IconName;
  autoComplete?: string;
};

const identityFields: ProfileField[] = [
  { key: "display_name", label: "Display name", placeholder: "Alex", icon: "user", autoComplete: "name" },
  { key: "username", label: "Username", placeholder: "alex", icon: "at", autoComplete: "username" },
  { key: "email", label: "Email", placeholder: "you@example.com", type: "email", icon: "mail", autoComplete: "email" },
  { key: "location", label: "Location", placeholder: "City, country", icon: "map-pin", autoComplete: "address-level2" },
  { key: "ctf_team", label: "CTF team", placeholder: "Optional", icon: "users" },
];

const linkFields: ProfileField[] = [
  { key: "github", label: "GitHub", placeholder: "https://github.com/you", icon: "github" },
  { key: "linkedin", label: "LinkedIn", placeholder: "https://linkedin.com/in/you", icon: "linkedin" },
  { key: "website", label: "Website", placeholder: "https://your.site", icon: "globe", autoComplete: "url" },
];

function linkUrl(value: string, kind: "github" | "linkedin" | "website"): string | null {
  const trimmed = value.trim();
  if (!trimmed) return null;
  if (/^https?:\/\//i.test(trimmed)) return trimmed;
  if (trimmed.includes(".")) return `https://${trimmed}`;
  const handle = trimmed.replace(/^@/, "");
  if (kind === "github") return `https://github.com/${handle}`;
  if (kind === "linkedin") return `https://www.linkedin.com/in/${handle}`;
  return `https://${trimmed}`;
}

export default function ProfileSettings({
  profileDraft,
  profileDirty,
  profileSaving,
  profileSaved,
  profileError,
  onUpdate,
  onSave,
  onDiscard,
  onManageTools,
}: {
  profileDraft: UserProfile | null;
  profileDirty: boolean;
  profileSaving: boolean;
  profileSaved: boolean;
  profileError: string | null;
  onUpdate: (patch: Partial<UserProfile>) => void;
  onSave: () => void;
  onDiscard: () => void;
  onManageTools: () => void;
}) {
  const initials = (() => {
    const source = (profileDraft?.display_name || profileDraft?.username || "").trim();
    if (!source) return "?";
    const parts = source.split(/\s+/);
    if (parts.length === 1) return source.slice(0, 2).toUpperCase();
    return (parts[0][0] + parts[1][0]).toUpperCase();
  })();

  const filledFields = profileDraft
    ? Object.values(profileDraft).filter((value) => value.trim()).length
    : 0;
  const completeness = profileDraft
    ? Math.round((filledFields / Object.keys(profileDraft).length) * 100)
    : 0;
  const emailInvalid = Boolean(
    profileDraft?.email && !/^[^\s@]+@[^\s@]+\.[^\s@]+$/.test(profileDraft.email),
  );

  const previewLinks = profileDraft
    ? [
        { key: "github", label: "GitHub", icon: "github" as IconName, url: linkUrl(profileDraft.github, "github") },
        { key: "linkedin", label: "LinkedIn", icon: "linkedin" as IconName, url: linkUrl(profileDraft.linkedin, "linkedin") },
        { key: "website", label: "Website", icon: "globe" as IconName, url: linkUrl(profileDraft.website, "website") },
      ].filter((link): link is { key: string; label: string; icon: IconName; url: string } => Boolean(link.url))
    : [];

  return (
    <section className={cardClass}>
      <div className="flex flex-wrap items-start gap-3">
        <span className="flex h-11 w-11 shrink-0 items-center justify-center rounded-xl bg-gradient-to-br from-accent to-purple font-display text-sm font-bold text-on-accent">
          {initials}
        </span>
        <div className="min-w-0 flex-1">
          <h3 className="font-display text-sm font-semibold text-ink">Learner profile</h3>
          <p className="mt-0.5 text-xs text-muted">
            Stored locally. Agents read this via{" "}
            <code className="rounded bg-app px-1 py-0.5 font-mono text-[10px] text-ink">
              fetch_user_information
            </code>{" "}
            to tailor guidance.
          </p>
        </div>
        <div className="flex shrink-0 items-center gap-1.5">
          {profileDirty && (
            <button
              type="button"
              onClick={onDiscard}
              className="rounded-lg px-2.5 py-1.5 text-xs text-muted transition-colors hover:bg-hover hover:text-ink"
            >
              Discard
            </button>
          )}
          <button
            type="button"
            onClick={onSave}
            disabled={!profileDirty || profileSaving || emailInvalid}
            className="rounded-lg bg-accent px-3.5 py-1.5 text-xs font-semibold text-on-accent transition-colors hover:bg-accent-hover disabled:cursor-not-allowed disabled:opacity-40"
          >
            {profileSaving ? "Saving…" : "Save profile"}
          </button>
        </div>
      </div>

      <div className="mt-2 flex min-h-4 items-center justify-end gap-3 font-mono text-[10px]">
        {profileError && <span className="text-danger">{profileError}</span>}
        {!profileError && profileDirty && <span className="text-warn">Unsaved · Ctrl+S</span>}
        {!profileError && !profileDirty && profileSaved && <span className="text-success">Saved</span>}
      </div>

      {profileDraft ? (
        <>
          <div className="mt-3 rounded-xl border border-line bg-app/50 p-4">
            <div className="flex items-start gap-3.5">
              <span className="flex h-14 w-14 shrink-0 items-center justify-center rounded-xl bg-gradient-to-br from-accent to-purple font-display text-lg font-bold text-on-accent">
                {initials}
              </span>
              <div className="min-w-0 flex-1">
                <div className="flex flex-wrap items-center gap-x-2">
                  <span className="truncate font-display text-base font-bold text-ink">
                    {profileDraft.display_name || "Your name"}
                  </span>
                  {profileDraft.username && (
                    <span className="font-mono text-xs text-faint">@{profileDraft.username}</span>
                  )}
                </div>
                <p className={`mt-1 text-xs ${profileDraft.bio ? "text-muted" : "text-faint"}`}>
                  {profileDraft.bio || "Add a short bio so agents know your focus areas."}
                </p>
                <div className="mt-2 flex flex-wrap gap-x-3 gap-y-1 text-[11px] text-faint">
                  {profileDraft.location && (
                    <span className="flex items-center gap-1">
                      <Icon name="map-pin" className="h-3 w-3" />
                      {profileDraft.location}
                    </span>
                  )}
                  {profileDraft.ctf_team && (
                    <span className="flex items-center gap-1">
                      <Icon name="users" className="h-3 w-3" />
                      {profileDraft.ctf_team}
                    </span>
                  )}
                  {profileDraft.email && (
                    <span className="flex items-center gap-1">
                      <Icon name="mail" className="h-3 w-3" />
                      {profileDraft.email}
                    </span>
                  )}
                </div>
                {previewLinks.length > 0 && (
                  <div className="mt-2.5 flex flex-wrap gap-1.5">
                    {previewLinks.map((link) => (
                      <a
                        key={link.key}
                        href={link.url}
                        target="_blank"
                        rel="noreferrer"
                        className="inline-flex items-center gap-1.5 rounded-md border border-line bg-card px-2 py-1 text-[11px] text-muted transition-colors hover:border-line-strong hover:text-ink"
                      >
                        <Icon name={link.icon} className="h-3 w-3" />
                        {link.label}
                        <Icon name="external" className="h-2.5 w-2.5 opacity-60" />
                      </a>
                    ))}
                  </div>
                )}
              </div>
            </div>

            <div className="mt-3.5 border-t border-line pt-2.5">
              <div className="flex items-center justify-between font-mono text-[10px] text-faint">
                <span>Completeness</span>
                <span>
                  {filledFields}/{Object.keys(profileDraft).length}
                </span>
              </div>
              <div className="mt-1.5 h-1 overflow-hidden rounded-full bg-hover">
                <div
                  className="h-full rounded-full bg-accent transition-[width] duration-300"
                  style={{ width: `${completeness}%` }}
                />
              </div>
            </div>
          </div>

          <div className="mt-5">
            <h4 className="font-mono text-[10px] font-semibold tracking-[0.14em] text-faint uppercase">
              Identity
            </h4>
            <div className="mt-2 grid gap-3.5 sm:grid-cols-2">
              {identityFields.map((field) => (
                <div key={field.key}>
                  <label className={labelClass} htmlFor={`profile-${field.key}`}>
                    {field.label}
                  </label>
                  <div className="relative">
                    <Icon
                      name={field.icon}
                      className="pointer-events-none absolute top-1/2 left-2.5 h-3.5 w-3.5 -translate-y-1/2 text-faint"
                    />
                    <input
                      id={`profile-${field.key}`}
                      type={field.type ?? "text"}
                      value={profileDraft[field.key]}
                      onChange={(event) =>
                        onUpdate({ [field.key]: event.target.value } as Partial<UserProfile>)
                      }
                      placeholder={field.placeholder}
                      autoComplete={field.autoComplete}
                      className={`${inputClass} pl-8`}
                      spellCheck={false}
                    />
                  </div>
                  {field.key === "email" && emailInvalid && (
                    <p className="mt-1 text-[11px] text-danger">Enter a valid email address.</p>
                  )}
                </div>
              ))}
            </div>
          </div>

          <div className="mt-5">
            <h4 className="font-mono text-[10px] font-semibold tracking-[0.14em] text-faint uppercase">
              Links
            </h4>
            <div className="mt-2 grid gap-3.5 sm:grid-cols-2">
              {linkFields.map((field) => {
                const url = linkUrl(
                  profileDraft[field.key],
                  field.key as "github" | "linkedin" | "website",
                );
                return (
                  <div key={field.key}>
                    <label className={labelClass} htmlFor={`profile-${field.key}`}>
                      {field.label}
                    </label>
                    <div className="relative">
                      <Icon
                        name={field.icon}
                        className="pointer-events-none absolute top-1/2 left-2.5 h-3.5 w-3.5 -translate-y-1/2 text-faint"
                      />
                      <input
                        id={`profile-${field.key}`}
                        type="text"
                        value={profileDraft[field.key]}
                        onChange={(event) =>
                          onUpdate({ [field.key]: event.target.value } as Partial<UserProfile>)
                        }
                        placeholder={field.placeholder}
                        className={`${inputClass} pr-9 pl-8`}
                        spellCheck={false}
                      />
                      {url && (
                        <a
                          href={url}
                          target="_blank"
                          rel="noreferrer"
                          className="absolute top-1/2 right-2 -translate-y-1/2 rounded p-1 text-faint transition-colors hover:text-ink"
                          aria-label={`Open ${field.label}`}
                        >
                          <Icon name="external" className="h-3.5 w-3.5" />
                        </a>
                      )}
                    </div>
                  </div>
                );
              })}
            </div>
          </div>

          <div className="mt-5">
            <div className="flex items-center justify-between">
              <label className={labelClass} htmlFor="profile-bio">
                Bio
              </label>
              <span className="mb-1.5 font-mono text-[10px] text-faint">
                {profileDraft.bio.length}/280
              </span>
            </div>
            <textarea
              id="profile-bio"
              rows={3}
              maxLength={280}
              value={profileDraft.bio}
              onChange={(event) => onUpdate({ bio: event.target.value })}
              placeholder="Background, experience level, and CTF categories you want to sharpen…"
              className={`${inputClass} resize-none`}
            />
          </div>

          <div className="mt-4 flex flex-wrap items-center gap-2 border-t border-line pt-3 text-[11px] text-faint">
            <span>Shared with agents only when fetch_user_information is enabled.</span>
            <button
              type="button"
              onClick={onManageTools}
              className="ml-auto font-mono text-[11px] text-accent hover:underline"
            >
              Manage tool access →
            </button>
          </div>
        </>
      ) : (
        <p className="mt-4 text-xs text-danger">{profileError ?? "Loading profile…"}</p>
      )}
    </section>
  );
}
