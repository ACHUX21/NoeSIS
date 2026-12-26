import type {
  ChatEvent,
  LearningSession,
  SessionDetail,
  ModelsResponse,
  ProviderBalance,
  ProviderTestResult,
  SettingsResponse,
  SettingsUpdate,
  UserProfile,
  SkillCatalog,
  LearningRecords,
  ChallengeAttempt,
  LearningArtifact,
  FormativeFeedback,
  LiveCtfState,
  LiveCtf,
  LabLibrary,
  SkillOverview,
  BuiltinDrill,
  LabProbeRequest,
  LabProbeResponse,
  SourcePreviewResponse,
  SessionAuditEvent,
  ArtifactIntegrityReport,
} from "../types";

async function asJson<T>(response: Response): Promise<T> {
  if (!response.ok) {
    let detail: string | null = null;
    try {
      const body = (await response.json()) as {
        detail?: unknown;
      };
      if (typeof body.detail === "string") {
        detail = body.detail;
      } else if (Array.isArray(body.detail) && body.detail.length > 0) {
        const formatted = body.detail
          .map((item) => {
            if (!item || typeof item !== "object") return "";
            const entry = item as { loc?: unknown[]; msg?: unknown };
            const path = Array.isArray(entry.loc) ? entry.loc.slice(1).join(".") : "";
            const msg = typeof entry.msg === "string" ? entry.msg : "";
            return path && msg ? `${path}: ${msg}` : msg;
          })
          .filter(Boolean)
          .join("; ");
        if (formatted) detail = formatted;
      }
    } catch {
      // non-JSON error body
    }
    throw new Error(detail ?? `Request failed (HTTP ${response.status})`);
  }
  return (await response.json()) as T;
}

export function fetchSettings(): Promise<SettingsResponse> {
  return fetch("/api/settings").then(asJson<SettingsResponse>);
}

export function saveSettings(update: SettingsUpdate): Promise<SettingsResponse> {
  return fetch("/api/settings", {
    method: "PUT",
    headers: { "Content-Type": "application/json" },
    body: JSON.stringify(update),
  }).then(asJson<SettingsResponse>);
}

export function fetchModels(providerId: string, refresh = false): Promise<ModelsResponse> {
  const query = refresh ? "?refresh=true" : "";
  return fetch(
    `/api/providers/${encodeURIComponent(providerId)}/models${query}`,
  ).then(asJson<ModelsResponse>);
}

export function testProvider(
  providerId: string,
  body: { api_key?: string; base_url?: string },
): Promise<ProviderTestResult> {
  return fetch(`/api/providers/${encodeURIComponent(providerId)}/test`, {
    method: "POST",
    headers: { "Content-Type": "application/json" },
    body: JSON.stringify(body),
  }).then(asJson<ProviderTestResult>);
}

export function fetchBalance(): Promise<ProviderBalance> {
  return fetch("/api/usage").then(asJson<ProviderBalance>);
}

export function fetchProfile(): Promise<UserProfile> {
  return fetch("/api/profile").then(asJson<UserProfile>);
}

export function saveProfile(profile: UserProfile): Promise<UserProfile> {
  return fetch("/api/profile", {
    method: "PUT",
    headers: { "Content-Type": "application/json" },
    body: JSON.stringify(profile),
  }).then(asJson<UserProfile>);
}

export function uploadProfileAvatar(blob: Blob): Promise<UserProfile> {
  return fetch("/api/profile/avatar", {
    method: "PUT",
    headers: { "Content-Type": blob.type || "image/png" },
    body: blob,
  }).then(asJson<UserProfile>);
}

export function deleteProfileAvatar(): Promise<UserProfile> {
  return fetch("/api/profile/avatar", {
    method: "DELETE",
  }).then(asJson<UserProfile>);
}

export function createSession(goal: string): Promise<LearningSession> {
  return fetch("/api/sessions", {
    method: "POST",
    headers: { "Content-Type": "application/json" },
    body: JSON.stringify({ goal, mode: "guided" }),
  }).then(asJson<LearningSession>);
}

export function fetchSessions(includeArchived = false): Promise<{ sessions: LearningSession[] }> {
  const query = includeArchived ? "?include_archived=true" : "";
  return fetch(`/api/sessions${query}`).then(asJson<{ sessions: LearningSession[] }>);
}

export function archiveSession(id: string, archived: boolean): Promise<LearningSession> {
  return fetch(`/api/sessions/${encodeURIComponent(id)}/archive`, {
    method: "POST",
    headers: { "Content-Type": "application/json" },
    body: JSON.stringify({ archived }),
  }).then(asJson<LearningSession>);
}

export function renameSession(id: string, goal: string): Promise<LearningSession> {
  return fetch(`/api/sessions/${encodeURIComponent(id)}`, {
    method: "PATCH",
    headers: { "Content-Type": "application/json" },
    body: JSON.stringify({ goal }),
  }).then(asJson<LearningSession>);
}

export function fetchSessionEvents(id: string, signal?: AbortSignal): Promise<{ events: SessionAuditEvent[] }> {
  return fetch(`/api/sessions/${encodeURIComponent(id)}/events`, signal ? { signal } : undefined).then(
    asJson<{ events: SessionAuditEvent[] }>,
  );
}

export function fetchArtifactIntegrity(signal?: AbortSignal): Promise<ArtifactIntegrityReport> {
  return fetch("/api/artifacts/integrity", signal ? { signal } : undefined).then(
    asJson<ArtifactIntegrityReport>,
  );
}

export function fetchDrills(): Promise<{ drills: BuiltinDrill[] }> {
  return fetch("/api/drills").then(asJson<{ drills: BuiltinDrill[] }>);
}

export function launchBuiltinDrill(
  sessionId: string,
  data: { request_id: string; drill_id: string; authorized: true },
): Promise<LiveCtf> {
  return learningMutation(sessionId, "drills/launch", data);
}

export function probeLiveLab(
  sessionId: string,
  liveId: string,
  data: LabProbeRequest,
): Promise<LabProbeResponse> {
  return learningMutation(sessionId, `ctfs/${encodeURIComponent(liveId)}/probe`, data);
}

export function previewLiveSource(
  sessionId: string,
  liveId: string,
  data: { request_id: string; path: string; acknowledge_spoilers: true },
): Promise<SourcePreviewResponse> {
  return learningMutation(sessionId, `ctfs/${encodeURIComponent(liveId)}/source/preview`, data);
}

export function fetchSession(id: string): Promise<SessionDetail> {
  return fetch(`/api/sessions/${encodeURIComponent(id)}`).then(asJson<SessionDetail>);
}

export function transitionSession(
  id: string,
  action: "pause" | "resume" | "complete",
): Promise<LearningSession> {
  return fetch(`/api/sessions/${encodeURIComponent(id)}/transition`, {
    method: "POST",
    headers: { "Content-Type": "application/json" },
    body: JSON.stringify({ action }),
  }).then(asJson<LearningSession>);
}

export function cancelTask(id: string): Promise<unknown> {
  return fetch(`/api/tasks/${encodeURIComponent(id)}/cancel`, { method: "POST" }).then(asJson);
}

export function fetchSkillCatalog(): Promise<SkillCatalog> {
  return fetch("/api/skills").then(asJson<SkillCatalog>);
}

export function fetchSkillActivity(): Promise<{
  ontology_version: string; skills: { skill_id: string; guided_attempts: number; proficiency: null }[];
}> {
  return fetch("/api/skills/profile").then(asJson<{
    ontology_version: string; skills: { skill_id: string; guided_attempts: number; proficiency: null }[];
  }>);
}

function learningPath(sessionId: string) {
  return `/api/sessions/${encodeURIComponent(sessionId)}`;
}

export function fetchLearningRecords(sessionId: string): Promise<LearningRecords> {
  return fetch(`${learningPath(sessionId)}/learning`).then(asJson<LearningRecords>);
}

function learningMutation<T>(sessionId: string, path: string, data: object): Promise<T> {
  return fetch(`${learningPath(sessionId)}/${path}`, {
    method: "POST", headers: { "Content-Type": "application/json" }, body: JSON.stringify(data),
  }).then(asJson<T>);
}

function formativePath(attemptId: string) {
  return `attempts/${encodeURIComponent(attemptId)}/formative`;
}

export function fetchFormativeFeedback(sessionId: string, attemptId: string): Promise<FormativeFeedback> {
  return fetch(`${learningPath(sessionId)}/${formativePath(attemptId)}`).then(asJson<FormativeFeedback>);
}

export function fetchLiveCtfs(sessionId: string): Promise<LiveCtfState> {
  return fetch(`${learningPath(sessionId)}/ctfs`).then(asJson<LiveCtfState>);
}

export function fetchLabLibrary(
  options: { status: "all" | "active" | "history"; query?: string; before?: number },
  signal?: AbortSignal,
): Promise<LabLibrary> {
  const query = new URLSearchParams({ status: options.status, limit: "20" });
  if (options.query) query.set("q", options.query);
  if (options.before !== undefined) query.set("before", String(options.before));
  return fetch(`/api/labs?${query}`, { signal }).then(asJson<LabLibrary>);
}

export function fetchSkillOverview(signal?: AbortSignal): Promise<SkillOverview> {
  return fetch("/api/skills/overview", signal ? { signal } : undefined).then(asJson<SkillOverview>);
}

export function searchCtfArchive(sessionId: string, query: string): Promise<unknown> {
  return learningMutation(sessionId, "ctfs/search", { query, skill_id: "web.authorization", limit: 5 });
}

export function selectArchiveCtf(
  sessionId: string, data: {
    request_id: string; candidate_id: string; authorized: true;
    prepare_lab: boolean; acknowledge_untrusted_build: boolean; acknowledge_rootful: boolean;
  },
): Promise<LiveCtf> {
  return learningMutation(sessionId, "ctfs/select", data);
}

export function launchLiveCtf(
  sessionId: string, liveId: string, data: {
    request_id: string; acknowledge_local_execution: true;
    acknowledge_untrusted_build: boolean; acknowledge_rootful: boolean;
  },
): Promise<LiveCtf> {
  return learningMutation(sessionId, `ctfs/${encodeURIComponent(liveId)}/launch`, data);
}

export function stopLiveCtf(sessionId: string, liveId: string): Promise<LiveCtf> {
  return learningMutation(sessionId, `ctfs/${encodeURIComponent(liveId)}/stop`, {});
}

export function submitLiveFlag(
  sessionId: string, liveId: string, data: { request_id: string; flag: string },
): Promise<{
  correct: boolean;
  ctf: LiveCtf;
  cleanup_pending?: boolean;
  teardown?: { verified: boolean; docker_down?: boolean; app_down?: boolean; detail?: string };
}> {
  return learningMutation(sessionId, `ctfs/${encodeURIComponent(liveId)}/flags`, data);
}

export async function downloadLiveSource(
  sessionId: string, liveId: string, data: { request_id: string; path: string; acknowledge_spoilers: true },
): Promise<Blob> {
  const response = await fetch(`${learningPath(sessionId)}/ctfs/${encodeURIComponent(liveId)}/source`, {
    method: "POST", headers: { "Content-Type": "application/json" }, body: JSON.stringify(data),
  });
  if (!response.ok) await asJson(response);
  return response.blob();
}

export function bindFormativeRubric(
  sessionId: string, attemptId: string, data: { request_id: string; rubric_hash: string },
): Promise<FormativeFeedback> {
  return learningMutation(sessionId, `${formativePath(attemptId)}/rubric`, data);
}

export function reviewFormativeEvidence(
  sessionId: string, attemptId: string, data: {
    request_id: string; proposal_id: string; decision: "accept_guided_feedback" | "reject";
    rationale: string; supersedes: string | null; acknowledge_self_review: true;
  },
): Promise<unknown> {
  return learningMutation(sessionId, `${formativePath(attemptId)}/reviews`, data);
}

export function fetchFormativeEvidence(
  sessionId: string, attemptId: string, ref: string,
): Promise<{ content: string; trust: string }> {
  return fetch(`${learningPath(sessionId)}/${formativePath(attemptId)}/evidence/${encodeURIComponent(ref)}`)
    .then(asJson<{ content: string; trust: string }>);
}

export function fetchSavedFormativeReview(sessionId: string, attemptId: string, reviewId: string): Promise<unknown> {
  return fetch(`${learningPath(sessionId)}/${formativePath(attemptId)}/reviews/${encodeURIComponent(reviewId)}`)
    .then(asJson<unknown>);
}

export interface AttemptInput {
  request_id: string;
  title: string;
  challenge_key: string;
  challenge_version: string | null;
  family_key: string | null;
  objective: string;
  skill_ids: string[];
  prior_exposure: "unknown" | "no_known_exposure" | "known_exposure";
  authorized: true;
}

export function startAttempt(sessionId: string, data: AttemptInput): Promise<ChallengeAttempt> {
  return learningMutation(sessionId, "attempts", data);
}

export function closeAttempt(
  sessionId: string, attemptId: string,
  data: { request_id: string; outcome: string; reflection: string },
): Promise<ChallengeAttempt> {
  return learningMutation(sessionId, `attempts/${encodeURIComponent(attemptId)}/close`, data);
}

export function addArtifact(
  sessionId: string, attemptId: string,
  data: {
    request_id: string; title: string; kind: string; content: string;
    reviewed_for_secrets: true; share_with_agents: boolean;
  },
): Promise<LearningArtifact> {
  return learningMutation(sessionId, `attempts/${encodeURIComponent(attemptId)}/artifacts`, data);
}

export function addExposure(
  sessionId: string, attemptId: string, data: { request_id: string; kind: string; notes: string },
): Promise<unknown> {
  return learningMutation(sessionId, `attempts/${encodeURIComponent(attemptId)}/exposures`, data);
}

export function fetchArtifact(sessionId: string, artifactId: string): Promise<LearningArtifact & { content: string }> {
  return fetch(`${learningPath(sessionId)}/artifacts/${encodeURIComponent(artifactId)}`)
    .then(asJson<LearningArtifact & { content: string }>);
}

export function fetchAssistance(sessionId: string, attemptId: string, hintId: string): Promise<{
  content: string | null; initial_excerpt: string; content_status: string;
}> {
  return fetch(`${learningPath(sessionId)}/attempts/${encodeURIComponent(attemptId)}/assistance/${encodeURIComponent(hintId)}`)
    .then(asJson<{ content: string | null; initial_excerpt: string; content_status: string }>);
}

function field(block: string, name: string): string | null {
  const prefix = `${name}: `;
  const values: string[] = [];
  for (const line of block.replaceAll("\r\n", "\n").split("\n")) {
    if (line.startsWith(prefix)) values.push(line.slice(prefix.length));
  }
  return values.length ? values.join("\n") : null;
}

export interface StreamChatArgs {
  message: string;
  sessionId: string;
  requestId: string;
  model?: string;
  signal?: AbortSignal;
}

/** POST a message and hand each Server-Sent Event from the response to `onEvent`. */
export async function streamChat(
  { message, sessionId, requestId, model, signal }: StreamChatArgs,
  onEvent: (event: ChatEvent) => void,
): Promise<void> {
  const response = await fetch("/api/chat", {
    method: "POST",
    headers: { "Content-Type": "application/json" },
    body: JSON.stringify({
      message,
      session_id: sessionId,
      request_id: requestId,
      model,
    }),
    signal,
  });
  if (!response.ok || !response.body) {
    await asJson(response);
    throw new Error("No response stream.");
  }

  const reader = response.body.getReader();
  const decoder = new TextDecoder();
  let buffer = "";

  const emitBlock = (block: string) => {
    const event = field(block, "event");
    const raw = field(block, "data");
    if (event === null || raw === null) return;
    try {
      onEvent({ event, data: JSON.parse(raw) } as ChatEvent);
    } catch {
      // Ignore malformed trailing frame rather than crashing the stream.
    }
  };

  try {
    for (;;) {
      const { done, value } = await reader.read();
      if (done) {
        buffer += decoder.decode();
        break;
      }
      buffer += decoder.decode(value, { stream: true }).replaceAll("\r\n", "\n");

      // Events are separated by a blank line.
      for (let sep = buffer.indexOf("\n\n"); sep !== -1; sep = buffer.indexOf("\n\n")) {
        const block = buffer.slice(0, sep);
        buffer = buffer.slice(sep + 2);
        emitBlock(block);
      }
    }
    if (buffer.trim()) emitBlock(buffer);
  } finally {
    reader.releaseLock();
  }
}
