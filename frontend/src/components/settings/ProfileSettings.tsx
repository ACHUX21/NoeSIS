import { useRef, useState, type ChangeEvent, type DragEvent } from "react";
import type { UserProfile } from "../../types";
import { Icon, type IconName } from "../icons";
import { cardClass, inputClass, labelClass } from "./shared";

type ProfileTextKey = keyof Pick<
  UserProfile,
  "display_name" | "username" | "email" | "github" | "linkedin" | "website" | "location" | "ctf_team" | "bio"
>;

const PROFILE_TEXT_KEYS: ProfileTextKey[] = [
  "display_name",
  "username",
  "email",
  "github",
  "linkedin",
  "website",
  "location",
  "ctf_team",
  "bio",
];

async function prepareAvatarBlob(file: File): Promise<Blob> {
  if (!/^image\/(png|jpeg|webp)$/i.test(file.type)) {
    throw new Error("Please select a PNG, JPEG, or WebP image.");
  }
  const objectUrl = URL.createObjectURL(file);
  try {
    const img = await new Promise<HTMLImageElement>((resolve, reject) => {
      const el = new Image();
      el.onload = () => resolve(el);
      el.onerror = () => reject(new Error("Could not decode image file."));
      el.src = objectUrl;
    });
    const size = 256;
    const canvas = document.createElement("canvas");
    canvas.width = size;
    canvas.height = size;
    const ctx = canvas.getContext("2d");
    if (!ctx) throw new Error("Canvas image processing is unavailable.");
    const side = Math.min(img.naturalWidth || img.width, img.naturalHeight || img.height);
    const sx = Math.max(0, ((img.naturalWidth || img.width) - side) / 2);
    const sy = Math.max(0, ((img.naturalHeight || img.height) - side) / 2);
    ctx.drawImage(img, sx, sy, side, side, 0, 0, size, size);

    const preferType = file.type === "image/png" ? "image/png" : "image/webp";
    let blob = await new Promise<Blob | null>((resolve) =>
      canvas.toBlob(resolve, preferType, 0.9),
    );
    if (!blob || blob.size > 480 * 1024) {
      blob = await new Promise<Blob | null>((resolve) =>
        canvas.toBlob(resolve, "image/jpeg", 0.86),
      );
    }
    if (!blob) throw new Error("Could not encode avatar image.");
    if (blob.size > 512 * 1024) {
      throw new Error("Encoded image exceeds 512 KiB. Please choose a smaller image.");
    }
    return blob;
  } finally {
    URL.revokeObjectURL(objectUrl);
  }
}

type ProfileField = {
  key: ProfileTextKey;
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
  avatarBusy = false,
  avatarError = null,
  onUpdate,
  onSave,
  onDiscard,
  onUploadAvatar,
  onDeleteAvatar,
  onManageTools,
}: {
  profileDraft: UserProfile | null;
  profileDirty: boolean;
  profileSaving: boolean;
  profileSaved: boolean;
  profileError: string | null;
  avatarBusy?: boolean;
  avatarError?: string | null;
  onUpdate: (patch: Partial<UserProfile>) => void;
  onSave: () => void;
  onDiscard: () => void;
  onUploadAvatar?: (blob: Blob) => Promise<void>;
  onDeleteAvatar?: () => Promise<void>;
  onManageTools: () => void;
}) {
  const fileInputRef = useRef<HTMLInputElement>(null);
  const [dragging, setDragging] = useState(false);
  const [localAvatarError, setLocalAvatarError] = useState<string | null>(null);

  const initials = (() => {
    const source = (profileDraft?.display_name || profileDraft?.username || "").trim();
    if (!source) return "?";
    const parts = source.split(/\s+/);
    if (parts.length === 1) return source.slice(0, 2).toUpperCase();
    return (parts[0][0] + parts[1][0]).toUpperCase();
  })();

  const filledFields = profileDraft
    ? PROFILE_TEXT_KEYS.filter((key) => (profileDraft[key] ?? "").trim().length > 0).length +
      (profileDraft.has_avatar ? 1 : 0)
    : 0;
  const totalFields = PROFILE_TEXT_KEYS.length + 1;
  const completeness = profileDraft ? Math.round((filledFields / totalFields) * 100) : 0;
  const emailInvalid = Boolean(
    profileDraft?.email && !/^[^\s@]+@[^\s@]+\.[^\s@]+$/.test(profileDraft.email),
  );

  async function handleFile(file: File | null | undefined) {
    if (!file || !onUploadAvatar) return;
    setLocalAvatarError(null);
    try {
      const blob = await prepareAvatarBlob(file);
      await onUploadAvatar(blob);
    } catch (error) {
      setLocalAvatarError(error instanceof Error ? error.message : "Could not upload image.");
    }
  }

  function onFileChange(event: ChangeEvent<HTMLInputElement>) {
    const file = event.target.files?.[0];
    event.target.value = "";
    void handleFile(file);
  }

  function onDrop(event: DragEvent<HTMLDivElement>) {
    event.preventDefault();
    setDragging(false);
    void handleFile(event.dataTransfer.files?.[0]);
  }

  const avatarUrl = profileDraft?.has_avatar ? profileDraft.avatar_url ?? null : null;
  const effectiveAvatarError = localAvatarError || avatarError;

  const previewLinks = profileDraft
    ? [
        { key: "github", label: "GitHub", icon: "github" as IconName, url: linkUrl(profileDraft.github, "github") },
        { key: "linkedin", label: "LinkedIn", icon: "linkedin" as IconName, url: linkUrl(profileDraft.linkedin, "linkedin") },
        { key: "website", label: "Website", icon: "globe" as IconName, url: linkUrl(profileDraft.website, "website") },
      ].filter((link): link is { key: string; label: string; icon: IconName; url: string } => Boolean(link.url))
    : [];

  return (
    <section className={cardClass}>
      <input
        ref={fileInputRef}
        type="file"
        accept="image/png,image/jpeg,image/webp"
        onChange={onFileChange}
        className="sr-only"
        aria-label="Upload profile photo"
      />
      <div className="flex flex-wrap items-start gap-3">
        {avatarUrl ? (
          <img
            src={avatarUrl}
            alt="Profile avatar"
            className="h-11 w-11 shrink-0 rounded-xl border border-line object-cover"
          />
        ) : (
          <span className="flex h-11 w-11 shrink-0 items-center justify-center rounded-xl bg-gradient-to-br from-accent to-purple font-display text-sm font-bold text-on-accent">
            {initials}
          </span>
        )}
        <div className="min-w-0 flex-1">
          <h3 className="font-display text-sm font-semibold text-ink">Learner profile</h3>
          <p className="mt-0.5 text-xs text-muted">
            Stored locally. Agents read text fields via{" "}
            <code className="rounded bg-app px-1 py-0.5 font-mono text-[10px] text-ink">
              fetch_user_information
            </code>{" "}
            (profile photo stays local in the UI).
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
        {(profileError || effectiveAvatarError) && (
          <span className="text-danger">{profileError || effectiveAvatarError}</span>
        )}
        {!profileError && !effectiveAvatarError && profileDirty && (
          <span className="text-warn">Unsaved · Ctrl+S</span>
        )}
        {!profileError && !effectiveAvatarError && !profileDirty && profileSaved && (
          <span className="text-success">Saved</span>
        )}
      </div>

      {profileDraft ? (
        <>
          <div
            onDragOver={(event) => {
              event.preventDefault();
              setDragging(true);
            }}
            onDragLeave={() => setDragging(false)}
            onDrop={onDrop}
            className={`mt-3 rounded-xl border p-4 transition-colors ${
              dragging ? "border-accent bg-accent-soft/30" : "border-line bg-app/50"
            }`}
          >
            <div className="flex items-start gap-3.5">
              <div className="flex shrink-0 flex-col items-center gap-1.5">
                <button
                  type="button"
                  disabled={avatarBusy || !onUploadAvatar}
                  onClick={() => fileInputRef.current?.click()}
                  title="Upload or change profile image (PNG, JPEG, WebP)"
                  className="group relative h-16 w-16 overflow-hidden rounded-2xl border border-line focus:border-accent focus:outline-none disabled:opacity-60"
                >
                  {avatarUrl ? (
                    <img
                      src={avatarUrl}
                      alt="Learner avatar"
                      className="h-full w-full object-cover"
                    />
                  ) : (
                    <span className="flex h-full w-full items-center justify-center bg-gradient-to-br from-accent to-purple font-display text-xl font-bold text-on-accent">
                      {initials}
                    </span>
                  )}
                  <span className="absolute inset-0 flex items-center justify-center bg-black/55 font-mono text-[9.5px] font-semibold text-white opacity-0 transition-opacity group-hover:opacity-100 group-focus-visible:opacity-100">
                    {avatarBusy ? "…" : avatarUrl ? "Change" : "Upload"}
                  </span>
                </button>
                <div className="flex items-center gap-1.5 font-mono text-[9.5px]">
                  <button
                    type="button"
                    disabled={avatarBusy || !onUploadAvatar}
                    onClick={() => fileInputRef.current?.click()}
                    className="text-accent hover:underline disabled:opacity-40"
                  >
                    {avatarBusy ? "Saving…" : avatarUrl ? "Photo" : "Add photo"}
                  </button>
                  {avatarUrl && onDeleteAvatar && (
                    <>
                      <span className="text-faint">·</span>
                      <button
                        type="button"
                        disabled={avatarBusy}
                        onClick={() => {
                          setLocalAvatarError(null);
                          void onDeleteAvatar();
                        }}
                        className="text-faint hover:text-danger disabled:opacity-40"
                      >
                        Remove
                      </button>
                    </>
                  )}
                </div>
              </div>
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
                  {filledFields}/{totalFields}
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
