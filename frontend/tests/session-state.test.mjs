import assert from "node:assert/strict";
import { join } from "node:path";
import { pathToFileURL } from "node:url";
import { test } from "node:test";
const { restoreSession, createChat, canContinueChat } = await import(
  pathToFileURL(join(process.env.NOESIS_TEST_BUILD, "lib/storage.js"))
);
const { streamChat } = await import(pathToFileURL(join(process.env.NOESIS_TEST_BUILD, "lib/api.js")));
const { LearningRequestKeys } = await import(pathToFileURL(join(process.env.NOESIS_TEST_BUILD, "lib/learning.js")));
const { addArtifact, startAttempt } = await import(pathToFileURL(join(process.env.NOESIS_TEST_BUILD, "lib/api.js")));
const { safeLocalLabUrl, sourceRequirementBadge } = await import(
  pathToFileURL(join(process.env.NOESIS_TEST_BUILD, "lib/live-ctfs.js"))
);
const { isLocalBaseUrl } = await import(pathToFileURL(join(process.env.NOESIS_TEST_BUILD, "lib/format.js")));
const { feedbackValue } = await import(pathToFileURL(join(process.env.NOESIS_TEST_BUILD, "lib/formative.js")));
const { bindFormativeRubric, fetchFormativeFeedback, reviewFormativeEvidence, fetchFormativeEvidence } = await import(
  pathToFileURL(join(process.env.NOESIS_TEST_BUILD, "lib/api.js"))
);
const { searchCtfArchive, selectArchiveCtf, submitLiveFlag, downloadLiveSource, fetchLabLibrary, fetchSkillOverview } = await import(
  pathToFileURL(join(process.env.NOESIS_TEST_BUILD, "lib/api.js"))
);
const { filterSkillEvidence } = await import(
  pathToFileURL(join(process.env.NOESIS_TEST_BUILD, "lib/skill-workspace.js"))
);
const { archiveSession, launchBuiltinDrill, probeLiveLab, previewLiveSource, uploadProfileAvatar, deleteProfileAvatar } = await import(
  pathToFileURL(join(process.env.NOESIS_TEST_BUILD, "lib/api.js"))
);
const { parseRoute, formatRoute } = await import(
  pathToFileURL(join(process.env.NOESIS_TEST_BUILD, "lib/router.js"))
);
const { restoreSessionSummary, clampDockWidth, MIN_DOCK_WIDTH, MAX_DOCK_WIDTH, DEFAULT_DOCK_WIDTH } = await import(
  pathToFileURL(join(process.env.NOESIS_TEST_BUILD, "lib/storage.js"))
);
const { tokenizeLine, tryPrettyJson, buildCurlCommand, formatBytes } = await import(
  pathToFileURL(join(process.env.NOESIS_TEST_BUILD, "lib/highlight.js"))
);
const {
  base64Encode,
  base64Decode,
  urlEncode,
  urlDecode,
  hexEncode,
  hexDecode,
  htmlEncode,
  htmlDecode,
  inspectToken,
  encodeBase64UrlJson,
} = await import(pathToFileURL(join(process.env.NOESIS_TEST_BUILD, "lib/codec.js")));
const {
  parseRawHttpRequest,
  extractSetCookies,
  mergeCookieHeader,
  mergeHeaderLine,
  diffLines,
} = await import(pathToFileURL(join(process.env.NOESIS_TEST_BUILD, "lib/http-tools.js")));
const { buildSessionWriteupMarkdown } = await import(
  pathToFileURL(join(process.env.NOESIS_TEST_BUILD, "lib/export-writeup.js"))
);
const { renameSession, fetchSessionEvents, fetchArtifactIntegrity } = await import(
  pathToFileURL(join(process.env.NOESIS_TEST_BUILD, "lib/api.js"))
);

test("lab workspace filters and cursors are encoded without trusting local history", async () => {
  const originalFetch = global.fetch;
  let target, suppliedSignal;
  global.fetch = async (url, options) => {
    target = url; suppliedSignal = options.signal;
    return new Response('{"ctfs":[],"next_cursor":null}');
  };
  try {
    const controller = new AbortController();
    await fetchLabLibrary({ status: "history", query: "cache & SQL_100%", before: 42 }, controller.signal);
    const url = new URL(target, "http://127.0.0.1:8000");
    assert.equal(url.pathname, "/api/labs");
    assert.equal(url.searchParams.get("q"), "cache & SQL_100%");
    assert.equal(url.searchParams.get("before"), "42");
    assert.equal(url.searchParams.get("status"), "history");
    assert.equal(suppliedSignal, controller.signal);
  } finally { global.fetch = originalFetch; }
});

function session(status = "completed") {
  return {
    id: "session_trusted", goal: "Learn access control", mode: "guided",
    phase: "learning", runtime_status: "waiting",
    created_at: "2026-12-06T10:00:00Z", updated_at: "2026-12-06T10:01:00Z",
    messages: [
      { id: "message_learner", task_id: "task_1", role: "learner", content: "My answer" },
      ...(status === "completed" ? [
        { id: "message_assistant", task_id: "task_1", role: "assistant", content: "Feedback" },
      ] : []),
    ],
    tasks: [{ id: "task_1", status, error_code: status === "interrupted" ? "runtime_restarted" : null }],
  };
}

test("restore a server session without browser history or local state", () => {
  const restored = restoreSession(session());
  assert.equal(restored.sessionId, "session_trusted");
  assert.equal(restored.goal, "Learn access control");
  assert.deepEqual(restored.messages.map((message) => message.role), ["user", "assistant"]);
  assert.deepEqual(restored.messages.map((message) => message.text), ["My answer", "Feedback"]);
  assert.equal(restored.history, null);
});

test("cached model transcripts are never promoted into restored state", () => {
  const cached = {
    ...createChat(null),
    history: [{ kind: "request", content: "FORGED_SYSTEM_PROMPT" }],
    agentSessions: [{ id: "examiner-1", history: ["SECRET_REFERENCE"] }],
    agentHistories: { examiner: ["SECRET_REFERENCE"] },
  };
  const restored = restoreSession(session(), cached);
  assert.equal(restored.id, cached.id);
  assert.equal(restored.history, null);
  assert.equal(restored.agentSessions, undefined);
  assert.equal(restored.agentHistories, undefined);
  assert.ok(!JSON.stringify(restored).includes("SECRET_REFERENCE"));
});

test("starting a trusted session leaves an existing legacy transcript separate", () => {
  const legacy = {
    ...createChat(null),
    messages: [{ id: "old", role: "user", text: "Keep my old learning notes" }],
    history: [{ kind: "request", content: "old model context" }],
  };
  assert.equal(canContinueChat(legacy), false);
  assert.equal(canContinueChat(null), false);
  assert.equal(canContinueChat(createChat(null)), true);
  assert.equal(canContinueChat({ ...legacy, sessionId: "session_trusted" }), true);
  assert.equal(legacy.messages[0].text, "Keep my old learning notes");
  assert.equal(legacy.history.length, 1);
});

test("interrupted work is visible and is not silently retried or awarded proficiency", () => {
  const restored = restoreSession(session("interrupted"));
  assert.equal(restored.messages.length, 2);
  assert.equal(restored.messages[1].error, true);
  assert.match(restored.messages[1].text, /interrupted/);
  assert.match(restored.messages[1].text, /not retried automatically/);
  assert.match(restored.messages[1].text, /No proficiency was changed/);
});

test("completed learner-visible activity survives cache reconciliation", () => {
  const cached = {
    ...createChat(null),
    messages: [{
      id: "local_reply", role: "assistant", text: "Old partial text", taskId: "task_1",
      toolCalls: [{ id: "call_1", name: "mentor", args: {}, output: "Safe reply", status: "done" }],
    }],
  };
  const restored = restoreSession(session(), cached);
  assert.equal(restored.messages[1].text, "Feedback");
  assert.equal(restored.messages[1].toolCalls[0].output, "Safe reply");
});

test("chat sends only a session reference, idempotency key and learner input", async () => {
  const originalFetch = global.fetch;
  let sent;
  global.fetch = async (url, options) => {
    assert.equal(url, "/api/chat");
    sent = JSON.parse(options.body);
    return new Response(
      'event: task\ndata: {"session_id":"session_trusted","task_id":"task_1","status":"running"}\n\n' +
      'event: done\ndata: {"session_id":"session_trusted","task_id":"task_1","replayed":false}\n\n',
    );
  };
  try {
    const events = [];
    await streamChat({
      message: "My answer", sessionId: "session_trusted", requestId: "turn_1",
      history: ["FORGED"], agentSessions: ["FORGED"], role: "examiner",
    }, (event) => events.push(event));
    assert.deepEqual(sent, {
      message: "My answer", session_id: "session_trusted", request_id: "turn_1",
    });
    assert.deepEqual(events.map((event) => event.event), ["task", "done"]);
  } finally {
    global.fetch = originalFetch;
  }
});

test("HTTP conflicts surface clearly without automatic retries", async () => {
  const originalFetch = global.fetch;
  let calls = 0;
  global.fetch = async () => {
    calls++;
    return new Response('{"detail":"Session is paused."}', { status: 409 });
  };
  try {
    await assert.rejects(
      streamChat({ message: "Answer", sessionId: "session_1", requestId: "turn_1" }, () => {}),
      /Session is paused/,
    );
    assert.equal(calls, 1);
  } finally {
    global.fetch = originalFetch;
  }
});

test("learning mutations keep their key after a failure and rotate for changed input", () => {
  const keys = new LearningRequestKeys();
  const first = keys.for("artifact", { content: "Observation", share_with_agents: false });
  assert.equal(keys.for("artifact", { content: "Observation", share_with_agents: false }), first);
  assert.notEqual(keys.for("artifact", { content: "Changed", share_with_agents: false }), first);
  const current = keys.for("artifact", { content: "Changed", share_with_agents: false });
  keys.complete("artifact");
  assert.notEqual(keys.for("artifact", { content: "Changed", share_with_agents: false }), current);
});

test("artifact submission sends explicit review and private sharing choice without host paths", async () => {
  const originalFetch = global.fetch;
  let sent, target;
  global.fetch = async (url, options) => {
    target = url;
    sent = JSON.parse(options.body);
    return new Response('{"id":"artifact_1","share_with_agents":false}');
  };
  try {
    await addArtifact("session_1", "attempt_1", {
      request_id: "note-1", title: "Observation", kind: "http_exchange",
      content: "  Exact transcript\n", reviewed_for_secrets: true, share_with_agents: false,
    });
    assert.equal(target, "/api/sessions/session_1/attempts/attempt_1/artifacts");
    assert.equal(sent.content, "  Exact transcript\n");
    assert.equal(sent.share_with_agents, false);
    assert.equal(sent.reviewed_for_secrets, true);
    assert.ok(!("path" in sent) && !("proficiency" in sent) && !("provenance" in sent));
  } finally { global.fetch = originalFetch; }
});

test("a guided attempt records a learning objective and exposure uncertainty, not a score", async () => {
  const originalFetch = global.fetch;
  let sent;
  global.fetch = async (_, options) => {
    sent = JSON.parse(options.body);
    return new Response('{"id":"attempt_1","independent_evidence":false,"proficiency":null}');
  };
  try {
    await startAttempt("session_1", {
      request_id: "start-1", title: "Example", challenge_key: "manual:example",
      challenge_version: null, family_key: null, objective: "Explain an access boundary",
      skill_ids: ["web.authorization"], prior_exposure: "unknown", authorized: true,
    });
    assert.equal(sent.prior_exposure, "unknown");
    assert.equal(sent.family_key, null);
    assert.deepEqual(sent.skill_ids, ["web.authorization"]);
    assert.ok(!("score" in sent) && !("independent_evidence" in sent));
  } finally { global.fetch = originalFetch; }
});

test("lab links allow only explicit loopback HTTP ports", () => {
  assert.equal(safeLocalLabUrl("http://127.0.0.1:43210"), "http://127.0.0.1:43210/");
  for (const value of [null, "javascript:alert(1)", "file:///etc/passwd", "http://example.invalid:8080",
    "http://127.0.0.1", "http://127.0.0.1:80", "http://127.0.0.1:65536",
    "http://user:secret@127.0.0.1:8080", "http://127.0.0.1:8080/?redirect=elsewhere"]) {
    assert.equal(safeLocalLabUrl(value), null);
  }
});

test("local model configuration recognizes localhost URLs without trusting lookalike hosts", () => {
  assert.equal(isLocalBaseUrl("http://localhost:11434"), true);
  assert.equal(isLocalBaseUrl("http://127.0.0.1:11434"), true);
  assert.equal(isLocalBaseUrl("http://[::1]:11434"), true);
  for (const value of ["https://localhost.evil.invalid", "https://127.0.0.1.evil.invalid",
    "https://elsewhere.invalid/path/127.0.0.1", "http://user:secret@localhost:11434", "not a URL"]) {
    assert.equal(isLocalBaseUrl(value), false);
  }
});

test("archive search sends learner goals as data, never commands", async () => {
  const originalFetch = global.fetch;
  let target, sent;
  global.fetch = async (url, options) => {
    target = url; sent = JSON.parse(options.body);
    return new Response('{"entries":[]}');
  };
  try {
    await searchCtfArchive("session_1", "web chain; do not execute");
    assert.equal(target, "/api/sessions/session_1/ctfs/search");
    assert.equal(sent.query, "web chain; do not execute");
    assert.equal(sent.limit, 5);
    assert.ok(!("command" in sent));
  } finally { global.fetch = originalFetch; }
});

test("archive selection submits a session recommendation reference and authorization only", async () => {
  const originalFetch = global.fetch;
  let target, sent;
  global.fetch = async (url, options) => {
    target = url; sent = JSON.parse(options.body);
    return new Response('{"id":"attempt_1","independent_evidence":false}');
  };
  try {
    await selectArchiveCtf("session_1", {
      request_id: "select-1", candidate_id: "archive_1", authorized: true,
      prepare_lab: true, acknowledge_untrusted_build: true, acknowledge_rootful: true,
    });
    assert.equal(target, "/api/sessions/session_1/ctfs/select");
    assert.equal(sent.candidate_id, "archive_1");
    assert.equal(sent.prepare_lab, true);
    assert.equal(sent.acknowledge_untrusted_build, true);
    assert.equal(sent.acknowledge_rootful, true);
    for (const field of ["family_key", "challenge_key", "skill_ids", "objective", "points", "command", "flag"]) {
      assert.ok(!(field in sent));
    }
  } finally { global.fetch = originalFetch; }
});

test("source downloads require explicit spoiler acknowledgment and use the scoped server", async () => {
  const originalFetch = global.fetch;
  const requests = [];
  global.fetch = async (url, options) => {
    requests.push({ url, body: JSON.parse(options.body) });
    return new Response("untrusted source");
  };
  try {
    const blob = await downloadLiveSource("session_1", "live_1", {
      request_id: "source-1", path: "src/app.py", acknowledge_spoilers: true,
    });
    assert.equal(requests.length, 1);
    assert.equal(requests[0].url, "/api/sessions/session_1/ctfs/live_1/source");
    assert.equal(requests[0].body.acknowledge_spoilers, true);
    assert.equal(await blob.text(), "untrusted source");
  } finally { global.fetch = originalFetch; }
});

test("flag input goes only to the private flag-check route, never the AI chat API", async () => {
  const originalFetch = global.fetch;
  let target, body;
  global.fetch = async (url, options) => {
    target = url; body = JSON.parse(options.body);
    return new Response('{"correct":false,"ctf":{}}');
  };
  try {
    await submitLiveFlag("session_1", "live_1", { request_id: "flag-1", flag: "noesis{learner_input}" });
    assert.equal(target, "/api/sessions/session_1/ctfs/live_1/flags");
    assert.equal(body.flag, "noesis{learner_input}");
    assert.ok(!("message" in body) && !("points" in body));
  } finally { global.fetch = originalFetch; }
});

test("formative feedback distinguishes unknown values from observed zero", () => {
  assert.equal(feedbackValue(null), "unknown");
  assert.equal(feedbackValue(0), "0 / 100");
  assert.equal(feedbackValue(50), "50 / 100");
  assert.equal(feedbackValue(100), "100 / 100");
});

test("formative rubric attachment uses only a frozen reference and a retry key", async () => {
  const originalFetch = global.fetch;
  const calls = [];
  global.fetch = async (url, options) => {
    calls.push({ url, body: options ? JSON.parse(options.body) : null });
    return new Response('{"status":"attached","rubric":{}}');
  };
  try {
    await fetchFormativeFeedback("session/one", "attempt/one");
    await bindFormativeRubric("session/one", "attempt/one", {
      request_id: "bind-1", rubric_hash: "a".repeat(64),
    });
    assert.equal(calls[0].url, "/api/sessions/session%2Fone/attempts/attempt%2Fone/formative");
    assert.equal(calls[0].body, null);
    assert.deepEqual(calls[1].body, { request_id: "bind-1", rubric_hash: "a".repeat(64) });
    assert.ok(calls[1].url.endsWith("/formative/rubric"));
  } finally { global.fetch = originalFetch; }
});

test("formative review sends a self-review decision, never scores or verified provenance", async () => {
  const originalFetch = global.fetch;
  const calls = [];
  global.fetch = async (url, options) => {
    calls.push({ url, body: options ? JSON.parse(options.body) : null });
    return new Response('{"proficiency_changed":false}');
  };
  try {
    await reviewFormativeEvidence("session_1", "attempt_1", {
      request_id: "review-1", proposal_id: "proposal_1", decision: "reject",
      rationale: "The cited material is insufficient.", supersedes: "review_0", acknowledge_self_review: true,
    });
    assert.ok(calls[0].url.endsWith("/formative/reviews"));
    assert.equal(calls[0].body.supersedes, "review_0");
    assert.equal(calls[0].body.decision, "reject");
    assert.equal(calls[0].body.acknowledge_self_review, true);
    for (const field of ["score", "dimension_values", "reviewer", "independent_evidence", "mastery"]) {
      assert.ok(!(field in calls[0].body));
    }
    await fetchFormativeEvidence("session_1", "attempt_1", "message/one");
    assert.ok(calls[1].url.endsWith("/formative/evidence/message%2Fone"));
    assert.equal(calls[1].body, null);
  } finally { global.fetch = originalFetch; }
});

test("skill overview request is read-only and carries an abort signal", async () => {
  const originalFetch = global.fetch;
  let target, options;
  global.fetch = async (url, opts) => {
    target = url; options = opts;
    return new Response('{"skills":[],"summary":{"independent_assessments":0}}');
  };
  try {
    const controller = new AbortController();
    await fetchSkillOverview(controller.signal);
    assert.equal(target, "/api/skills/overview");
    assert.equal(options.signal, controller.signal);
    assert.ok(!options.body);
  } finally { global.fetch = originalFetch; }
});

test("skill evidence filters distinguish unknown evidence from practiced and reviewed records", () => {
  const skills = [
    {
      id: "web.client.xss", name: "Cross-site scripting", criteria: ["Explain output context"],
      evidence_label: "Feedback reviewed", evidence_class: "learner_reviewed_guided_feedback",
      activity: { guided_attempts: 1, formative_reviews: 1 }, evidence_gaps: [],
    },
    {
      id: "web.server.ssrf", name: "SSRF", criteria: ["Account for redirects"],
      evidence_label: "No evidence recorded", evidence_class: "no_evidence_recorded",
      activity: { guided_attempts: 0, formative_reviews: 0 },
      evidence_gaps: [{ label: "No guided attempt", detail: "Evidence gap, not weakness" }],
    },
  ];
  assert.equal(filterSkillEvidence(skills, "all", "").length, 2);
  assert.equal(filterSkillEvidence(skills, "practiced", "").length, 1);
  assert.equal(filterSkillEvidence(skills, "reviewed", "").length, 1);
  assert.equal(filterSkillEvidence(skills, "needs_evidence", "").length, 1);
  assert.equal(filterSkillEvidence(skills, "all", "output context").length, 1);
  assert.equal(filterSkillEvidence(skills, "all", "does-not-exist").length, 0);
});

test("hash router parses and formats views without losing deep-link ids", () => {
  assert.deepEqual(parseRoute(""), { view: "chat", sessionId: null });
  assert.deepEqual(parseRoute("#/chat/session_123"), { view: "chat", sessionId: "session_123" });
  assert.deepEqual(parseRoute("#/skills/web.http"), { view: "skills", skillId: "web.http" });
  assert.deepEqual(parseRoute("#/labs"), { view: "labs" });
  assert.deepEqual(parseRoute("#/settings/agents"), { view: "settings", settingsTab: "agents" });
  assert.deepEqual(parseRoute("#/settings/profile"), { view: "settings", settingsTab: "profile" });
  assert.equal(formatRoute({ view: "settings", settingsTab: "profile" }), "#/settings/profile");
  assert.equal(formatRoute({ view: "chat", sessionId: "session_123" }), "#/chat/session_123");
  assert.equal(formatRoute({ view: "skills", skillId: "web.client.xss" }), "#/skills/web.client.xss");
  assert.equal(formatRoute({ view: "labs" }), "#/labs");
});

test("restoreSessionSummary avoids eager message loading while preserving cached state", () => {
  const summary = {
    id: "session_abc", goal: "Practice HTTP methods", mode: "guided",
    phase: "practicing", runtime_status: "waiting",
    created_at: "2026-12-22T01:00:00Z", updated_at: "2026-12-22T02:00:00Z",
    archived_at: null, message_count: 4, active_lab_status: "running",
    active_lab_title: "HTTP Methods & Diagnostics Headers",
  };
  const entry = restoreSessionSummary(summary);
  assert.equal(entry.sessionId, "session_abc");
  assert.equal(entry.hydrated, false);
  assert.equal(entry.messageCount, 4);
  assert.equal(entry.activeLabStatus, "running");
  assert.equal(entry.history, null);
});

test("archive, drill launch, repeater probe, and source preview hit expected endpoints", async () => {
  const originalFetch = global.fetch;
  const calls = [];
  global.fetch = async (url, opts) => {
    calls.push({ url, method: opts?.method, body: opts?.body ? JSON.parse(opts.body) : null });
    return new Response("{}");
  };
  try {
    await archiveSession("session_1", true);
    await launchBuiltinDrill("session_1", { request_id: "r1", drill_id: "http-methods-headers", authorized: true });
    await probeLiveLab("session_1", "live_1", { method: "OPTIONS", path: "/api/diagnostics", headers: {} });
    await previewLiveSource("session_1", "live_1", { request_id: "s1", path: "server.py", acknowledge_spoilers: true });
    assert.equal(calls[0].url, "/api/sessions/session_1/archive");
    assert.deepEqual(calls[0].body, { archived: true });
    assert.equal(calls[1].url, "/api/sessions/session_1/drills/launch");
    assert.equal(calls[1].body.drill_id, "http-methods-headers");
    assert.equal(calls[2].url, "/api/sessions/session_1/ctfs/live_1/probe");
    assert.equal(calls[2].body.method, "OPTIONS");
    assert.equal(calls[3].url, "/api/sessions/session_1/ctfs/live_1/source/preview");
    assert.equal(calls[3].body.acknowledge_spoilers, true);
  } finally { global.fetch = originalFetch; }
});

test("restoreSession clears stale running tool calls for completed or failed tasks", () => {
  const cached = {
    ...createChat(null),
    messages: [{
      id: "local_1", role: "assistant", text: "old", taskId: "task_1",
      toolCalls: [{ id: "tc_1", name: "archivist", args: {}, status: "running" }],
    }],
  };
  const failed = restoreSession(session("failed"), cached);
  assert.equal(failed.messages[1].toolCalls[0].status, "done");
  assert.equal(failed.messages[1].toolCalls[0].output, "Stopped before completing.");

  const done = restoreSession(session("completed"), cached);
  assert.equal(done.messages[1].toolCalls[0].status, "done");
});

test("sourceRequirementBadge maps verified and heuristic web source policies", () => {
  assert.equal(sourceRequirementBadge(undefined), null);
  const reqVerified = sourceRequirementBadge({
    mode: "required", verified: true, basis: "authored_drill",
    label: "Source required", reason: "White-box code audit.",
  });
  assert.equal(reqVerified.shortLabel, "Source required");
  assert.equal(reqVerified.mode, "required");

  const reqHeuristic = sourceRequirementBadge({
    mode: "required", verified: false, basis: "archive_handout",
    label: "Likely requires source (handout)", reason: "Ships handout zip.",
  });
  assert.equal(reqHeuristic.shortLabel, "Source needed");

  const blackboxVerified = sourceRequirementBadge({
    mode: "not_required", verified: true, basis: "authored_drill",
    label: "No source required", reason: "Solvable from live app.",
  });
  assert.equal(blackboxVerified.shortLabel, "No source needed");

  const blackboxHeuristic = sourceRequirementBadge({
    mode: "not_required", verified: false, basis: "writeup_signal",
    label: "Likely no source needed (black-box)", reason: "Writeup says black-box.",
  });
  assert.equal(blackboxHeuristic.shortLabel, "Black-box");

  const unclear = sourceRequirementBadge({
    mode: "unknown", verified: false, basis: "archive_server_files",
    label: "Source requirement unclear", reason: "Server files archived.",
  });
  assert.equal(unclear.shortLabel, "Source unclear");
});

test("restoreSession attaches persisted task_challenges onto assistant messages", () => {
  const detail = {
    ...session("completed"),
    task_challenges: {
      task_1: [{
        id: "archive_1", title: "JWTF", description: "Revocation list challenge.",
        path: "ctfs/BYUCTF/2025/web/JWTF", revision: "a".repeat(40),
        source_url: "https://github.com/sajjadium/ctf-archives",
        snapshot_hash: "b".repeat(64), source_identity_hash: "c".repeat(64),
        skill_id: "web.authentication", topic: "jwt", year: 2025,
        topic_match_verified: false, source_files: ["README.md", "jwtf.zip"],
        source_requirement: {
          mode: "required", verified: false, basis: "archive_handout",
          label: "Likely requires source (handout)", reason: "Ships handout zip.",
        },
      }],
    },
  };
  const restored = restoreSession(detail);
  assert.equal(restored.messages[0].challenges, undefined);
  assert.equal(restored.messages[1].challenges.length, 1);
  assert.equal(restored.messages[1].challenges[0].title, "JWTF");
});

test("profile avatar upload and delete use dedicated binary image endpoints", async () => {
  const originalFetch = global.fetch;
  const calls = [];
  global.fetch = async (url, opts) => {
    calls.push({ url, method: opts?.method, headers: opts?.headers, body: opts?.body });
    return new Response(JSON.stringify({ name: "Learner", has_avatar: opts?.method === "PUT", avatar_url: opts?.method === "PUT" ? "/api/profile/avatar?v=1" : null }));
  };
  try {
    const blob = new Blob([new Uint8Array([0x89, 0x50, 0x4e, 0x47])], { type: "image/png" });
    const uploaded = await uploadProfileAvatar(blob);
    assert.equal(calls[0].url, "/api/profile/avatar");
    assert.equal(calls[0].method, "PUT");
    assert.equal(calls[0].headers["Content-Type"], "image/png");
    assert.equal(calls[0].body, blob);
    assert.equal(uploaded.has_avatar, true);

    const removed = await deleteProfileAvatar();
    assert.equal(calls[1].url, "/api/profile/avatar");
    assert.equal(calls[1].method, "DELETE");
    assert.equal(removed.has_avatar, false);
  } finally { global.fetch = originalFetch; }
});

test("tokenizeLine is lossless across languages and highlights key tokens", () => {
  const samples = [
    ["json", '  "token": "abc", "count": 42, "ok": true'],
    ["http", "GET /api/diagnostics HTTP/1.1"],
    ["http", "X-Diagnostics-Token: secret-value"],
    ["python", "def check_auth(user): # verify session"],
    ["js", "const res = await fetch('/api/me'); // check"],
    ["sql", "SELECT id, name FROM users WHERE id = 1 -- comment"],
    ["html", '<a href="/home" data-id="7">hello</a>'],
    ["bash", 'curl -H "Accept: application/json" "$URL" # probe'],
  ];
  for (const [lang, line] of samples) {
    const tokens = tokenizeLine(line, lang);
    assert.equal(tokens.map((t) => t.text).join(""), line, `lossless ${lang}: ${line}`);
  }
  assert.ok(tokenizeLine('  "key": 123', "json").some((t) => t.type === "key"));
  assert.ok(tokenizeLine('  "key": 123', "json").some((t) => t.type === "num"));
  assert.ok(tokenizeLine("def foo(): # note", "python").some((t) => t.type === "kw"));
  assert.ok(tokenizeLine("def foo(): # note", "python").some((t) => t.type === "com"));
  assert.ok(tokenizeLine("POST /login HTTP/1.1", "http").some((t) => t.type === "kw"));
});

test("tryPrettyJson formats valid JSON and leaves plain text unchanged", () => {
  const ok = tryPrettyJson('{"a":1,"b":[2,3]}');
  assert.equal(ok.isJson, true);
  assert.equal(ok.text, '{\n  "a": 1,\n  "b": [\n    2,\n    3\n  ]\n}');

  const raw = tryPrettyJson("not json");
  assert.equal(raw.isJson, false);
  assert.equal(raw.text, "not json");
});

test("buildCurlCommand escapes single quotes and formats method, headers, and body", () => {
  const cmd = buildCurlCommand({
    url: "http://127.0.0.1:41234/api/items",
    method: "POST",
    headers: { "Content-Type": "application/json", "X-Note": "it's ok" },
    body: '{"name":"test\'s"}',
  });
  assert.match(cmd, /^curl -i/);
  assert.match(cmd, /-X 'POST'/);
  assert.match(cmd, /-H 'X-Note: it'\\''s ok'/);
  assert.match(cmd, /--data-raw '\{"name":"test'\\''s"\}'/);
  assert.match(cmd, /'http:\/\/127\.0\.0\.1:41234\/api\/items'$/);
  assert.equal(formatBytes(512), "512 B");
  assert.equal(formatBytes(2048), "2.0 KB");
});

test("clampDockWidth bounds persisted workbench width safely", () => {
  assert.equal(clampDockWidth(120), MIN_DOCK_WIDTH);
  assert.equal(clampDockWidth(2000), MAX_DOCK_WIDTH);
  assert.equal(clampDockWidth(512.4), 512);
  assert.equal(clampDockWidth(Number.NaN), DEFAULT_DOCK_WIDTH);
});

test("codec helpers round-trip UTF-8 strings and inspect JWT / Base64 JSON tokens", () => {
  const sample = '{"user":"alex","note":"café <script>&"}';
  const b64 = base64Encode(sample);
  assert.equal(b64.ok, true);
  assert.equal(base64Decode(b64.output).output, sample);

  const b64u = encodeBase64UrlJson(sample);
  assert.equal(b64u.ok, true);
  assert.equal(b64u.output.includes("="), false);

  const url = urlEncode("a=1&b=hello world");
  assert.equal(urlDecode(url.output).output, "a=1&b=hello world");

  const hex = hexEncode("NoeSIS!");
  assert.equal(hexDecode(hex.output).output, "NoeSIS!");

  const htm = htmlEncode('<a href="x">&\'</a>');
  assert.equal(htmlDecode(htm.output).output, '<a href="x">&\'</a>');

  const hdr = base64Encode('{"alg":"none","typ":"JWT"}', true).output;
  const pay = base64Encode('{"sub":"alex","exp":1700000000}', true).output;
  const inspected = inspectToken(`Bearer ${hdr}.${pay}.`, 1750000000 * 1000);
  assert.equal(inspected.ok, true);
  assert.equal(inspected.data.kind, "jwt");
  assert.equal(inspected.data.alg, "none");
  assert.ok(inspected.data.warnings.some((w) => /none/i.test(w)));
  assert.ok(inspected.data.claims.some((c) => c.key === "exp" && c.status === "expired"));

  const cookie = inspectToken(`session=${base64Encode('{"user":"guest","role":"learner"}', true).output}`);
  assert.equal(cookie.ok, true);
  assert.equal(cookie.data.kind, "base64_json");
  assert.equal(cookie.data.payload.role, "learner");
});

test("http-tools parse raw requests, merge cookies/headers, and diff lines", () => {
  const parsed = parseRawHttpRequest(
    "POST /api/admin/export HTTP/1.1\r\nHost: 127.0.0.1:41234\r\nContent-Length: 9\r\nX-Gateway-Role: admin\r\n\r\n{\"ok\":1}",
  );
  assert.equal(parsed.ok, true);
  assert.equal(parsed.data.method, "POST");
  assert.equal(parsed.data.path, "/api/admin/export");
  assert.equal(parsed.data.headersText, "X-Gateway-Role: admin");
  assert.equal(parsed.data.body, '{"ok":1}');

  const cookies = extractSetCookies([
    { name: "Set-Cookie", value: "session=abc123; HttpOnly; SameSite=Lax" },
    { name: "X-Other", value: "ignored" },
  ]);
  assert.equal(cookies.length, 1);
  assert.equal(cookies[0].pair, "session=abc123");

  const merged = mergeCookieHeader("X-Test: 1\nCookie: session=old; theme=dark", cookies);
  assert.equal(merged, "X-Test: 1\nCookie: session=abc123; theme=dark");

  const upserted = mergeHeaderLine("X-Role: guest", "x-role: admin");
  assert.equal(upserted, "x-role: admin");

  const diff = diffLines("line1\nold\nline3", "line1\nnew\nline3\nline4");
  assert.equal(diff.added, 2);
  assert.equal(diff.removed, 1);
  assert.equal(diff.truncated, false);
});

test("export writeup markdown includes honest notice, lab table, and artifact content", () => {
  const md = buildSessionWriteupMarkdown({
    title: "RBAC Drill",
    goal: "Audit proxy header trust",
    sessionId: "session_123",
    createdAt: Date.parse("2026-12-26T06:00:00Z"),
    ctfs: [{
      id: "live_1", session_id: "session_123", attempt_id: "att_1",
      status: "solved", lab_status: "stopped", runtime_mode: "builtin_loopback",
      lab_url: null, expires_at: null, points: 100, hints_used: 0, hint_cost: 5,
      flag_check_ready: false, source_files: ["rbac.py"], setup_required: null,
      created_at: "2026-12-26T06:00:00Z", completed_at: "2026-12-26T06:05:00Z",
      challenge: {
        id: "c1", title: "Proxy Role Header", description: "", path: "builtin/role-escalation-boundary",
        revision: "builtin", source_url: "", snapshot_hash: "", source_identity_hash: "",
        skill_id: "web.authorization", topic: "web", year: null, topic_match_verified: true,
        source_files: ["rbac.py"],
      },
    }],
    records: {
      ontology_version: "web-0.1",
      active_attempt_id: null,
      attempts: [{
        id: "att_1", title: "Proxy Role Header", challenge_key: "builtin:rbac",
        challenge_version: null, family_key: null, ontology_version: "web-0.1",
        objective: "Check X-Gateway-Role", skill_ids: ["web.authorization"],
        status: "closed", prior_exposure_snapshot: { status: "no_known_exposure", refs: [] },
        assistance_count: 0, assistance: [], exposures: [],
        artifacts: [{ id: "art_1", title: "OPTIONS probe", kind: "http_exchange", digest: "a".repeat(64), size: 42, share_with_agents: true, validation_status: "unvalidated" }],
        reflection: "", outcome: "stopped",
        independent_evidence: false, proficiency: null,
      }],
    },
    artifactContents: { art_1: "OPTIONS /api/admin/export HTTP/1.1" },
  });
  assert.match(md, /# RBAC Drill/);
  assert.match(md, /not.*independent proficiency/i);
  assert.match(md, /Proxy Role Header/);
  assert.match(md, /OPTIONS \/api\/admin\/export HTTP\/1\.1/);
});

test("renameSession, fetchSessionEvents, and fetchArtifactIntegrity call expected routes", async () => {
  const originalFetch = global.fetch;
  const calls = [];
  global.fetch = async (url, opts) => {
    calls.push({ url, method: opts?.method ?? "GET", body: opts?.body ? JSON.parse(opts.body) : null });
    return new Response("{}");
  };
  try {
    await renameSession("session_1", "New study goal");
    await fetchSessionEvents("session_1");
    await fetchArtifactIntegrity();
    assert.equal(calls[0].url, "/api/sessions/session_1");
    assert.equal(calls[0].method, "PATCH");
    assert.deepEqual(calls[0].body, { goal: "New study goal" });
    assert.equal(calls[1].url, "/api/sessions/session_1/events");
    assert.equal(calls[2].url, "/api/artifacts/integrity");
  } finally {
    global.fetch = originalFetch;
  }
});
