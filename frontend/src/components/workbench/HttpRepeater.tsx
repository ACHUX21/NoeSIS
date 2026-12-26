import { useEffect, useMemo, useState, type FormEvent, type KeyboardEvent } from "react";
import { probeLiveLab } from "../../lib/api";
import { errorMessage } from "../../lib/format";
import { buildCurlCommand, formatBytes, tryPrettyJson } from "../../lib/highlight";
import {
  diffLines,
  extractSetCookies,
  mergeCookieHeader,
  mergeHeaderLine,
  parseRawHttpRequest,
} from "../../lib/http-tools";
import type { LabProbeRequest, LabProbeResponse } from "../../types";
import CodeViewer from "../CodeViewer";
import { useToast } from "../ToastHost";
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

const METHOD_COLORS: Record<LabProbeRequest["method"], string> = {
  GET: "text-accent",
  POST: "text-success",
  PUT: "text-warn",
  PATCH: "text-warn",
  DELETE: "text-danger",
  OPTIONS: "text-purple",
  HEAD: "text-purple",
};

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

function detectResponseLanguage(headers: { name: string; value: string }[], body: string): string {
  const ct = headers.find((h) => h.name.toLowerCase() === "content-type")?.value.toLowerCase() ?? "";
  if (ct.includes("json")) return "json";
  if (ct.includes("html") || ct.includes("xml") || ct.includes("svg")) return "html";
  if (ct.includes("javascript")) return "js";
  const trimmed = body.trim();
  if (trimmed.startsWith("<")) return "html";
  if (trimmed.startsWith("{") || trimmed.startsWith("[")) return "json";
  return "plain";
}

interface ProbeHistoryEntry {
  id: string;
  method: LabProbeRequest["method"];
  path: string;
  headers: string;
  body: string;
  status: number;
  response: LabProbeResponse;
}

interface HttpRepeaterProps {
  sessionId: string;
  liveId: string;
  labUrl?: string | null;
  defaultPath?: string;
  injectedHeader?: { key: number; headerLine: string } | null;
  onCaptureToNotebook?: (draft: { title: string; kind: string; content: string }) => void;
}

export default function HttpRepeater({
  sessionId,
  liveId,
  labUrl,
  defaultPath = "/",
  injectedHeader,
  onCaptureToNotebook,
}: HttpRepeaterProps) {
  const { toast } = useToast();
  const [method, setMethod] = useState<LabProbeRequest["method"]>("GET");
  const [path, setPath] = useState(defaultPath);
  const [headersText, setHeadersText] = useState("");
  const [body, setBody] = useState("");
  const [showBody, setShowBody] = useState(false);
  const [showRawImport, setShowRawImport] = useState(false);
  const [rawImportText, setRawImportText] = useState("");
  const [sending, setSending] = useState(false);
  const [error, setError] = useState<string | null>(null);
  const [response, setResponse] = useState<LabProbeResponse | null>(null);
  const [pinnedBaseline, setPinnedBaseline] = useState<{
    label: string;
    status: number;
    body: string;
  } | null>(null);
  const [respTab, setRespTab] = useState<"pretty" | "raw" | "headers" | "diff">("pretty");
  const [history, setHistory] = useState<ProbeHistoryEntry[]>([]);
  const [lastInjectedKey, setLastInjectedKey] = useState<number | null>(null);

  useEffect(() => {
    if (!injectedHeader || injectedHeader.key === lastInjectedKey) return;
    setLastInjectedKey(injectedHeader.key);
    setHeadersText((prev) => mergeHeaderLine(prev, injectedHeader.headerLine));
    toast({
      title: "Header added to Repeater",
      detail: injectedHeader.headerLine.slice(0, 64),
      tone: "success",
      durationMs: 2200,
    });
  }, [injectedHeader, lastInjectedKey, toast]);

  async function sendRequest(event?: FormEvent) {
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
      setRespTab("pretty");
      setHistory((prev) =>
        [
          {
            id: crypto.randomUUID(),
            method,
            path: normalizedPath,
            headers: headersText,
            body,
            status: result.status_code,
            response: result,
          },
          ...prev,
        ].slice(0, 8),
      );
    } catch (failure) {
      setError(errorMessage(failure));
    } finally {
      setSending(false);
    }
  }

  function handleShortcut(event: KeyboardEvent<HTMLElement>) {
    if ((event.metaKey || event.ctrlKey) && event.key === "Enter") {
      event.preventDefault();
      void sendRequest();
    }
  }

  function parseRawInput() {
    const parsed = parseRawHttpRequest(rawImportText);
    if (!parsed.ok) {
      setError(parsed.error);
      return;
    }
    setError(null);
    setMethod(parsed.data.method as LabProbeRequest["method"]);
    setPath(parsed.data.path);
    setHeadersText(parsed.data.headersText);
    setBody(parsed.data.body);
    if (parsed.data.body) setShowBody(true);
    setShowRawImport(false);
    setRawImportText("");
    toast({
      title: "Raw request parsed",
      detail: `${parsed.data.method} ${parsed.data.path}`,
      tone: "success",
      durationMs: 2200,
    });
  }

  async function copyAsCurl() {
    const normalizedPath = path.startsWith("/") ? path : `/${path}`;
    const base = (labUrl ?? "http://127.0.0.1:PORT").replace(/\/$/, "");
    const curl = buildCurlCommand({
      url: `${base}${normalizedPath}`,
      method,
      headers: parseHeaderLines(headersText),
      body,
    });
    try {
      await navigator.clipboard.writeText(curl);
      toast({ title: "Copied as cURL", detail: `${method} ${normalizedPath}`, tone: "success", durationMs: 2200 });
    } catch {
      toast({ title: "Clipboard unavailable", tone: "warn" });
    }
  }

  async function copyText(text: string, label: string) {
    try {
      await navigator.clipboard.writeText(text);
      toast({ title: label, tone: "success", durationMs: 1800 });
    } catch {
      toast({ title: "Clipboard unavailable", tone: "warn" });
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

  const prettyInfo = response ? tryPrettyJson(response.response_body) : { text: "", isJson: false };
  const detectedLang = response
    ? prettyInfo.isJson
      ? "json"
      : detectResponseLanguage(response.response_headers, response.response_body)
    : "plain";
  const bodyBytes = response ? new Blob([response.response_body]).size : 0;
  const setCookies = response ? extractSetCookies(response.response_headers) : [];

  // Use pinned baseline if set, otherwise compare against previous probe in history.
  const diffTarget = useMemo(() => {
    if (!response) return null;
    if (pinnedBaseline) return pinnedBaseline;
    if (history.length >= 2) {
      const prev = history[1];
      return {
        label: `${prev.method} ${prev.path}`,
        status: prev.status,
        body: tryPrettyJson(prev.response.response_body).text,
      };
    }
    return null;
  }, [response, pinnedBaseline, history]);

  const diffResult = useMemo(() => {
    if (!diffTarget || !response || respTab !== "diff") return null;
    return diffLines(diffTarget.body, prettyInfo.text);
  }, [diffTarget, response, respTab, prettyInfo.text]);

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
            className={`w-24 shrink-0 rounded-lg border border-line bg-app px-2 py-1.5 font-mono text-[11px] font-bold focus:border-accent focus:outline-none ${METHOD_COLORS[method]}`}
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
            onKeyDown={handleShortcut}
            placeholder="/api/diagnostics"
            className="min-w-0 flex-1 rounded-lg border border-line bg-app px-2.5 py-1.5 font-mono text-[11px] text-ink placeholder:text-faint focus:border-accent focus:outline-none"
          />
          <button
            type="submit"
            disabled={sending}
            title="Send probe (Ctrl/⌘+Enter)"
            className="ops-card inline-flex shrink-0 items-center gap-1 rounded-lg bg-accent px-2.5 py-1.5 text-[11px] font-semibold text-on-accent transition-colors hover:bg-accent-hover disabled:opacity-40"
          >
            <Icon name="send" className="h-3 w-3" />
            {sending ? "…" : "Send"}
          </button>
        </div>

        <div className="space-y-1.5 rounded-xl border border-line bg-app/65 p-2.5">
          <label className="block font-mono text-[10px] text-faint">
            Headers <span className="text-faint/70">(one per line: Name: Value)</span>
            <textarea
              rows={2}
              value={headersText}
              onChange={(event) => setHeadersText(event.target.value)}
              onKeyDown={handleShortcut}
              placeholder={"X-Diagnostics-Token: ...\nCookie: session=..."}
              className="mt-1 w-full resize-y rounded-md border border-line bg-app px-2 py-1.5 font-mono text-[11px] text-ink placeholder:text-faint/70 focus:border-accent focus:outline-none"
            />
          </label>
          <div className="flex flex-wrap items-center gap-1.5 pt-0.5">
            <button
              type="button"
              onClick={() => setShowBody((v) => !v)}
              className={`rounded-md border px-2 py-0.5 font-mono text-[10px] transition-colors ${
                showBody
                  ? "border-accent/40 bg-accent-soft text-accent"
                  : "border-line bg-card text-muted hover:text-ink"
              }`}
            >
              {showBody ? "▾ Body" : "▸ Body"}
            </button>
            <button
              type="button"
              onClick={() => setShowRawImport((v) => !v)}
              className={`rounded-md border px-2 py-0.5 font-mono text-[10px] transition-colors ${
                showRawImport
                  ? "border-accent/40 bg-accent-soft text-accent"
                  : "border-line bg-card text-muted hover:text-ink"
              }`}
            >
              Paste raw
            </button>
            <button
              type="button"
              onClick={() => void copyAsCurl()}
              className="inline-flex items-center gap-1 rounded-md border border-line bg-card px-2 py-0.5 font-mono text-[10px] text-muted transition-colors hover:border-line-strong hover:text-ink"
            >
              <Icon name="terminal" className="h-2.5 w-2.5" />
              cURL
            </button>
            {(headersText || body || path !== defaultPath) && (
              <button
                type="button"
                onClick={() => {
                  setMethod("GET");
                  setPath(defaultPath);
                  setHeadersText("");
                  setBody("");
                  setShowBody(false);
                }}
                className="inline-flex items-center gap-1 rounded-md px-1.5 py-0.5 font-mono text-[10px] text-faint hover:bg-hover hover:text-ink"
              >
                <Icon name="rotate-ccw" className="h-2.5 w-2.5" />
                Reset
              </button>
            )}
            <span className="ml-auto font-mono text-[9px] text-faint">⌘↵ send</span>
          </div>

          {showRawImport && (
            <div className="animate-fade-up space-y-1.5 rounded-lg border border-accent/30 bg-accent-soft/20 p-2">
              <textarea
                rows={4}
                aria-label="Paste raw HTTP request"
                value={rawImportText}
                onChange={(event) => setRawImportText(event.target.value)}
                placeholder={"POST /api/admin/export HTTP/1.1\nX-Gateway-Role: admin\n\n{}"}
                className="w-full resize-y rounded-md border border-line bg-app px-2 py-1.5 font-mono text-[10.5px] text-ink placeholder:text-faint/70 focus:border-accent focus:outline-none"
              />
              <div className="flex justify-end gap-1.5">
                <button
                  type="button"
                  onClick={() => {
                    setShowRawImport(false);
                    setRawImportText("");
                  }}
                  className="rounded-md border border-line bg-card px-2 py-1 font-mono text-[10px] text-muted hover:text-ink"
                >
                  Cancel
                </button>
                <button
                  type="button"
                  disabled={!rawImportText.trim()}
                  onClick={parseRawInput}
                  className="rounded-md bg-accent px-2.5 py-1 font-mono text-[10px] font-semibold text-on-accent hover:bg-accent-hover disabled:opacity-40"
                >
                  Parse &amp; fill
                </button>
              </div>
            </div>
          )}

          {showBody && (
            <textarea
              rows={3}
              aria-label="Request body"
              value={body}
              onChange={(event) => setBody(event.target.value)}
              onKeyDown={handleShortcut}
              placeholder='{"key": "value"}'
              className="w-full resize-y rounded-md border border-line bg-app px-2 py-1.5 font-mono text-[11px] text-ink placeholder:text-faint/70 focus:border-accent focus:outline-none"
            />
          )}
        </div>
      </form>

      {history.length > 0 && (
        <div className="flex flex-wrap gap-1" aria-label="Recent probes">
          {history.map((item) => (
            <button
              key={item.id}
              type="button"
              onClick={() => {
                setMethod(item.method);
                setPath(item.path);
                setHeadersText(item.headers);
                setBody(item.body);
                setResponse(item.response);
                if (item.body) setShowBody(true);
              }}
              className="inline-flex max-w-full items-center gap-1 rounded-md border border-line bg-app px-1.5 py-0.5 font-mono text-[9.5px] text-muted transition-colors hover:border-accent/40 hover:text-ink"
            >
              <span className={`font-bold ${METHOD_COLORS[item.method]}`}>{item.method}</span>
              <span className="max-w-28 truncate">{item.path}</span>
              <span
                className={
                  item.status >= 200 && item.status < 300
                    ? "text-success"
                    : item.status >= 400
                      ? "text-warn"
                      : "text-faint"
                }
              >
                {item.status}
              </span>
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
        <div className="ops-card animate-fade-up overflow-hidden rounded-xl border border-line bg-app">
          <div className="flex flex-wrap items-center gap-2 border-b border-line bg-card/70 px-2.5 py-2">
            <span
              className={`rounded-md border px-1.5 py-0.5 font-mono text-[10px] font-bold ${statusTone(
                response.status_code,
              )}`}
            >
              {response.status_code} {response.reason}
            </span>
            <span className="font-mono text-[10px] text-faint tabular-nums">
              {response.elapsed_ms} ms
            </span>
            <span className="font-mono text-[10px] text-faint tabular-nums">
              {formatBytes(bodyBytes)}
            </span>
            {response.truncated && (
              <span className="font-mono text-[10px] text-warn">truncated</span>
            )}
            <div className="ml-auto flex items-center gap-1">
              <button
                type="button"
                onClick={() => {
                  if (pinnedBaseline?.body === prettyInfo.text && pinnedBaseline?.status === response.status_code) {
                    setPinnedBaseline(null);
                  } else {
                    setPinnedBaseline({
                      label: `${response.method} ${path}`,
                      status: response.status_code,
                      body: prettyInfo.text,
                    });
                    toast({ title: "Baseline pinned for Diff", tone: "info", durationMs: 2000 });
                  }
                }}
                className={`inline-flex items-center gap-1 rounded-md border px-1.5 py-0.5 font-mono text-[9.5px] transition-colors ${
                  pinnedBaseline
                    ? "border-purple/40 bg-purple/10 text-purple"
                    : "border-transparent text-muted hover:border-line hover:text-ink"
                }`}
                title="Pin current response as Diff baseline"
              >
                <Icon name="diff" className="h-2.5 w-2.5" />
                {pinnedBaseline ? "Pinned" : "Pin"}
              </button>
              <button
                type="button"
                onClick={() => void copyText(response.response_body, "Response body copied")}
                className="rounded-md px-1.5 py-0.5 font-mono text-[10px] text-muted transition-colors hover:bg-hover hover:text-ink"
                title="Copy response body"
              >
                Copy
              </button>
              {onCaptureToNotebook && (
                <button
                  type="button"
                  onClick={capture}
                  className="inline-flex items-center gap-1 rounded-md border border-accent/30 bg-accent-soft px-2 py-0.5 font-mono text-[10px] font-medium text-accent transition-colors hover:bg-accent/20"
                >
                  <Icon name="book" className="h-3 w-3" />
                  Save
                </button>
              )}
            </div>
          </div>

          {setCookies.length > 0 && (
            <div className="flex flex-wrap items-center gap-2 border-b border-success/25 bg-success/10 px-2.5 py-1.5 text-[10.5px]">
              <span className="truncate font-mono text-success">
                Set-Cookie: {setCookies.map((c) => c.name).join(", ")}
              </span>
              <button
                type="button"
                onClick={() => {
                  setHeadersText((prev) => mergeCookieHeader(prev, setCookies));
                  toast({
                    title: "Cookie added to request",
                    detail: setCookies.map((c) => c.name).join(", "),
                    tone: "success",
                    durationMs: 2200,
                  });
                }}
                className="ml-auto shrink-0 rounded-md border border-success/40 bg-success/15 px-2 py-0.5 font-mono text-[10px] font-semibold text-success transition-colors hover:bg-success/25"
              >
                Use cookie
              </button>
            </div>
          )}

          <div
            className="flex items-center gap-3 border-b border-line bg-sidebar/40 px-3"
            role="tablist"
            aria-label="Response view"
          >
            {(
              [
                { id: "pretty" as const, label: prettyInfo.isJson ? "Pretty JSON" : "Pretty" },
                { id: "raw" as const, label: "Raw" },
                { id: "headers" as const, label: `Headers (${response.response_headers.length})` },
                ...(diffTarget ? [{ id: "diff" as const, label: "Diff" }] : []),
              ]
            ).map((t) => (
              <button
                key={t.id}
                type="button"
                role="tab"
                aria-selected={respTab === t.id}
                onClick={() => setRespTab(t.id)}
                className={`border-b-2 py-1.5 font-mono text-[10px] font-medium transition-colors ${
                  respTab === t.id
                    ? "border-accent text-ink"
                    : "border-transparent text-faint hover:text-ink"
                }`}
              >
                {t.label}
              </button>
            ))}
          </div>

          {respTab === "headers" ? (
            <div className="max-h-60 divide-y divide-line/50 overflow-auto">
              {response.response_headers.map((h, i) => (
                <button
                  key={`${h.name}-${i}`}
                  type="button"
                  onClick={() => void copyText(`${h.name}: ${h.value}`, `Copied ${h.name}`)}
                  className="flex w-full items-start gap-2 px-3 py-1.5 text-left font-mono text-[10.5px] transition-colors hover:bg-hover/50"
                  title="Click to copy header"
                >
                  <span className="shrink-0 font-semibold text-accent">{h.name}:</span>
                  <span className="min-w-0 flex-1 break-all text-muted">{h.value}</span>
                </button>
              ))}
            </div>
          ) : respTab === "diff" && diffTarget && diffResult ? (
            <div className="space-y-0">
              <div className="flex flex-wrap items-center gap-2 border-b border-line/60 bg-card/50 px-3 py-1.5 font-mono text-[9.5px] text-faint">
                <span className="truncate">
                  vs {diffTarget.label} ({diffTarget.status} → {response.status_code})
                </span>
                <span className="ml-auto shrink-0 text-success">+{diffResult.added}</span>
                <span className="shrink-0 text-danger">−{diffResult.removed}</span>
              </div>
              <div className="max-h-64 overflow-auto py-1 font-mono text-[10.5px] leading-4.5">
                {diffResult.rows.map((row, idx) => (
                  <div
                    key={idx}
                    className={`flex px-2.5 ${
                      row.kind === "add"
                        ? "bg-success/12 text-success"
                        : row.kind === "del"
                          ? "bg-danger/12 text-danger"
                          : "text-muted"
                    }`}
                  >
                    <span className="w-4 shrink-0 select-none opacity-75">
                      {row.kind === "add" ? "+" : row.kind === "del" ? "−" : " "}
                    </span>
                    <span className="min-w-0 flex-1 whitespace-pre-wrap break-words">
                      {row.text || " "}
                    </span>
                  </div>
                ))}
              </div>
              {diffResult.truncated && (
                <p className="border-t border-line bg-warn/10 px-3 py-1 font-mono text-[9.5px] text-warn">
                  Diff truncated at 400 lines per response.
                </p>
              )}
            </div>
          ) : response.response_body ? (
            <CodeViewer
              code={respTab === "pretty" ? prettyInfo.text : response.response_body}
              language={respTab === "pretty" ? detectedLang : "plain"}
              showLineNumbers
              wrap={respTab === "pretty"}
              maxHeightClass="max-h-64"
              className="py-2 text-[11px] leading-5"
            />
          ) : (
            <p className="px-3 py-4 text-center font-mono text-[10.5px] text-faint">
              (empty response body)
            </p>
          )}
        </div>
      )}
    </div>
  );
}
