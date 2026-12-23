import { useState } from "react";
import { probeLiveLab } from "../../lib/api";
import { errorMessage } from "../../lib/format";
import type { LabProbeRequest, LabProbeResponse } from "../../types";
import { Icon } from "../icons";

const METHODS: LabProbeRequest["method"][] = [
  "GET",
  "OPTIONS",
  "POST",
  "PATCH",
  "PUT",
  "DELETE",
  "HEAD",
];

function statusTone(code: number): string {
  if (code >= 200 && code < 300) return "border-success/40 bg-success/10 text-success";
  if (code >= 300 && code < 400) return "border-accent/40 bg-accent-soft text-accent";
  return "border-warn/40 bg-warn/10 text-warn";
}

function parseHeaderLines(raw: string): Record<string, string> {
  const headers: Record<string, string> = {};
  for (const line of raw.split("\n")) {
    const trimmed = line.trim();
    if (!trimmed) continue;
    const idx = trimmed.indexOf(":");
    if (idx <= 0) continue;
    const key = trimmed.slice(0, idx).trim();
    const val = trimmed.slice(idx + 1).trim();
    if (key) headers[key] = val;
  }
  return headers;
}

interface HttpRepeaterProps {
  sessionId: string;
  liveId: string;
  defaultPath?: string;
  onCaptureToNotebook?: (draft: { title: string; kind: string; content: string }) => void;
}

export default function HttpRepeater({
  sessionId,
  liveId,
  defaultPath = "/",
  onCaptureToNotebook,
}: HttpRepeaterProps) {
  const [method, setMethod] = useState<LabProbeRequest["method"]>("GET");
  const [path, setPath] = useState(defaultPath);
  const [headersText, setHeadersText] = useState("");
  const [body, setBody] = useState("");
  const [showBody, setShowBody] = useState(false);
  const [sending, setSending] = useState(false);
  const [error, setError] = useState<string | null>(null);
  const [response, setResponse] = useState<LabProbeResponse | null>(null);
  const [history, setHistory] = useState<
    { id: string; method: LabProbeRequest["method"]; path: string; headers: string; status: number }[]
  >([]);

  async function sendRequest(event?: React.FormEvent) {
    event?.preventDefault();
    if (sending) return;
    setSending(true);
    setError(null);
    const normalizedPath = path.startsWith("/") ? path : `/${path}`;
    try {
      const result = await probeLiveLab(sessionId, liveId, {
        method,
        path: normalizedPath,
        headers: parseHeaderLines(headersText),
        body: method === "GET" || method === "HEAD" ? null : body || null,
      });
      setResponse(result);
      setHistory((prev) =>
        [
          {
            id: crypto.randomUUID(),
            method,
            path: normalizedPath,
            headers: headersText,
            status: result.status_code,
          },
          ...prev,
        ].slice(0, 6),
      );
    } catch (failure) {
      setError(errorMessage(failure));
    } finally {
      setSending(false);
    }
  }

  function capture() {
    if (!response || !onCaptureToNotebook) return;
    const respHeaders = response.response_headers.map((h) => `${h.name}: ${h.value}`).join("\n");
    const content = [
      "=== REQUEST ===",
      response.request_raw,
      "",
      `=== RESPONSE (${response.status_code} ${response.reason} · ${response.elapsed_ms}ms) ===`,
      respHeaders,
      "",
      response.response_body,
    ].join("\n");
    onCaptureToNotebook({
      title: `HTTP ${response.method} ${path}`,
      kind: "http_exchange",
      content,
    });
  }

  return (
    <div className="space-y-2.5">
      <form onSubmit={(e) => void sendRequest(e)} className="space-y-2">
        <div className="flex gap-1.5">
          <select
            aria-label="HTTP method"
            value={method}
            onChange={(event) => {
              const next = event.target.value as LabProbeRequest["method"];
              setMethod(next);
              if (["POST", "PUT", "PATCH"].includes(next)) setShowBody(true);
            }}
            className="w-24 shrink-0 rounded-lg border border-line bg-app px-2 py-1.5 font-mono text-[11px] font-semibold text-accent focus:border-accent focus:outline-none"
          >
            {METHODS.map((m) => (
              <option key={m} value={m}>
                {m}
              </option>
            ))}
          </select>
          <input
            aria-label="Request path"
            value={path}
            onChange={(event) => setPath(event.target.value)}
            placeholder="/api/diagnostics"
            className="min-w-0 flex-1 rounded-lg border border-line bg-app px-2.5 py-1.5 font-mono text-[11px] text-ink placeholder:text-faint focus:border-accent focus:outline-none"
          />
          <button
            type="submit"
            disabled={sending}
            className="inline-flex shrink-0 items-center gap-1 rounded-lg bg-accent px-2.5 py-1.5 text-[11px] font-semibold text-on-accent transition-colors hover:bg-accent-hover disabled:opacity-40"
          >
            <Icon name="send" className="h-3 w-3" />
            {sending ? "…" : "Send"}
          </button>
        </div>

        <div className="space-y-1.5 rounded-lg border border-line bg-app/60 p-2">
          <label className="block font-mono text-[10px] text-faint">
            Headers <span className="text-faint/70">(one per line: Name: Value)</span>
            <textarea
              rows={2}
              value={headersText}
              onChange={(event) => setHeadersText(event.target.value)}
              placeholder={"X-Diagnostics-Token: ...\nCookie: session=..."}
              className="mt-1 w-full resize-y rounded border border-line bg-app px-2 py-1.5 font-mono text-[11px] text-ink placeholder:text-faint/70 focus:border-accent focus:outline-none"
            />
          </label>
          <div className="flex items-center justify-between">
            <button
              type="button"
              onClick={() => setShowBody((v) => !v)}
              className="font-mono text-[10px] text-faint hover:text-ink"
            >
              {showBody ? "▾ Hide body" : "▸ Add request body"}
            </button>
            <span className="font-mono text-[9px] text-faint">Loopback 127.0.0.1 only</span>
          </div>
          {showBody && (
            <textarea
              rows={3}
              aria-label="Request body"
              value={body}
              onChange={(event) => setBody(event.target.value)}
              placeholder='{"key": "value"}'
              className="w-full resize-y rounded border border-line bg-app px-2 py-1.5 font-mono text-[11px] text-ink placeholder:text-faint/70 focus:border-accent focus:outline-none"
            />
          )}
        </div>
      </form>

      {history.length > 0 && (
        <div className="flex flex-wrap gap-1">
          {history.map((item) => (
            <button
              key={item.id}
              type="button"
              onClick={() => {
                setMethod(item.method);
                setPath(item.path);
                setHeadersText(item.headers);
              }}
              className="inline-flex max-w-full items-center gap-1 rounded border border-line bg-app px-1.5 py-0.5 font-mono text-[9px] text-muted transition-colors hover:border-accent/40 hover:text-ink"
            >
              <span className="font-semibold text-accent">{item.method}</span>
              <span className="truncate max-w-28">{item.path}</span>
              <span className="text-faint">{item.status}</span>
            </button>
          ))}
        </div>
      )}

      {error && (
        <p role="alert" className="rounded-lg border border-warn/30 bg-warn/10 px-2.5 py-2 text-[11px] text-warn">
          {error}
        </p>
      )}

      {response && (
        <div className="space-y-2 rounded-xl border border-line bg-app p-2.5">
          <div className="flex items-center gap-2">
            <span
              className={`rounded-md border px-1.5 py-0.5 font-mono text-[10px] font-semibold ${statusTone(
                response.status_code,
              )}`}
            >
              {response.status_code} {response.reason}
            </span>
            <span className="font-mono text-[10px] text-faint">{response.elapsed_ms} ms</span>
            {response.truncated && (
              <span className="font-mono text-[10px] text-warn">truncated</span>
            )}
            {onCaptureToNotebook && (
              <button
                type="button"
                onClick={capture}
                className="ml-auto inline-flex items-center gap-1 rounded-md border border-accent/30 bg-accent-soft px-2 py-0.5 font-mono text-[10px] font-medium text-accent hover:bg-accent/20"
              >
                <Icon name="book" className="h-3 w-3" />
                Save to Notebook
              </button>
            )}
          </div>

          <div className="max-h-28 overflow-auto rounded border border-line bg-card/60 p-2 font-mono text-[10px] leading-4 text-muted">
            {response.response_headers.map((h, i) => (
              <div key={`${h.name}-${i}`} className="break-all">
                <span className="text-accent">{h.name}:</span> {h.value}
              </div>
            ))}
          </div>

          <pre className="max-h-56 overflow-auto rounded border border-line bg-card/80 p-2 font-mono text-[10px] leading-4 whitespace-pre-wrap break-words text-ink">
            {response.response_body || "(empty body)"}
          </pre>
        </div>
      )}
    </div>
  );
}
