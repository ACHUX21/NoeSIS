import { useMemo, useState } from "react";
import { downloadLiveSource, previewLiveSource } from "../../lib/api";
import { errorMessage } from "../../lib/format";
import { sourceRequirementBadge } from "../../lib/live-ctfs";
import type { SourcePreviewResponse, SourceRequirement } from "../../types";
import CodeViewer from "../CodeViewer";
import { useToast } from "../ToastHost";
import { Icon } from "../icons";

interface SourceExplorerProps {
  sessionId: string;
  liveId: string;
  files: string[];
  sourceRequirement?: SourceRequirement | null;
  writable: boolean;
  onCaptureToNotebook?: (draft: { title: string; kind: string; content: string }) => void;
}

export default function SourceExplorer({
  sessionId,
  liveId,
  files,
  sourceRequirement,
  writable,
  onCaptureToNotebook,
}: SourceExplorerProps) {
  const { toast } = useToast();
  const [selected, setSelected] = useState(files[0] ?? "");
  const [spoilers, setSpoilers] = useState(false);
  const [busy, setBusy] = useState(false);
  const [error, setError] = useState<string | null>(null);
  const [preview, setPreview] = useState<SourcePreviewResponse | null>(null);
  const [copied, setCopied] = useState(false);
  const [wrap, setWrap] = useState(false);
  const [search, setSearch] = useState("");

  const matchCount = useMemo(() => {
    const q = search.trim().toLowerCase();
    if (!q || !preview?.content) return 0;
    const text = preview.content.toLowerCase();
    let count = 0;
    let idx = text.indexOf(q);
    while (idx !== -1) {
      count += 1;
      idx = text.indexOf(q, idx + q.length);
    }
    return count;
  }, [preview?.content, search]);

  if (!files.length) {
    return (
      <p className="rounded-lg border border-dashed border-line px-3 py-4 text-center text-[11px] text-faint">
        No source files listed for this challenge.
      </p>
    );
  }

  async function loadPreview() {
    if (!selected || !spoilers || busy) return;
    setBusy(true);
    setError(null);
    try {
      const result = await previewLiveSource(sessionId, liveId, {
        request_id: crypto.randomUUID(),
        path: selected,
        acknowledge_spoilers: true,
      });
      setPreview(result);
      setSearch("");
    } catch (failure) {
      setError(errorMessage(failure));
    } finally {
      setBusy(false);
    }
  }

  async function download() {
    if (!selected || !spoilers || busy) return;
    setBusy(true);
    setError(null);
    try {
      const blob = await downloadLiveSource(sessionId, liveId, {
        request_id: crypto.randomUUID(),
        path: selected,
        acknowledge_spoilers: true,
      });
      const url = URL.createObjectURL(blob);
      const anchor = document.createElement("a");
      anchor.href = url;
      anchor.download = selected.split("/").at(-1) ?? "ctf-source.txt";
      anchor.click();
      URL.revokeObjectURL(url);
      toast({ title: "Source downloaded", detail: anchor.download, tone: "success", durationMs: 2200 });
    } catch (failure) {
      setError(errorMessage(failure));
    } finally {
      setBusy(false);
    }
  }

  async function copySource() {
    if (!preview) return;
    try {
      await navigator.clipboard.writeText(preview.content);
      setCopied(true);
      toast({ title: "Source copied", detail: preview.path, tone: "success", durationMs: 1800 });
      window.setTimeout(() => setCopied(false), 1500);
    } catch {
      toast({ title: "Clipboard unavailable", tone: "warn" });
    }
  }

  const sourceBadge = sourceRequirementBadge(sourceRequirement);

  return (
    <div className="space-y-2.5">
      {sourceBadge && (
        <div
          className={`rounded-xl border px-2.5 py-2 text-[11px] leading-4.5 ${sourceBadge.className}`}
        >
          <p className="font-mono text-[10px] font-semibold uppercase">{sourceBadge.label}</p>
          <p className="mt-0.5 text-muted">{sourceBadge.reason}</p>
        </div>
      )}

      <div className="ops-card space-y-2.5 rounded-xl border border-line bg-app/65 p-2.5">
        {files.length <= 8 ? (
          <div className="flex flex-wrap gap-1.5" role="group" aria-label="Challenge source files">
            {files.map((file) => {
              const active = file === selected;
              const baseName = file.split("/").at(-1) ?? file;
              return (
                <button
                  key={file}
                  type="button"
                  title={file}
                  onClick={() => {
                    setSelected(file);
                    setPreview(null);
                    setSearch("");
                  }}
                  className={`inline-flex max-w-full items-center gap-1 rounded-lg border px-2 py-1 font-mono text-[10.5px] transition-colors ${
                    active
                      ? "border-accent/50 bg-accent-soft font-medium text-accent"
                      : "border-line bg-card text-muted hover:border-line-strong hover:text-ink"
                  }`}
                >
                  <Icon name="code" className="h-3 w-3 shrink-0 opacity-75" />
                  <span className="truncate">{baseName}</span>
                </button>
              );
            })}
          </div>
        ) : (
          <select
            aria-label="Challenge source file"
            value={selected}
            onChange={(event) => {
              setSelected(event.target.value);
              setPreview(null);
              setSearch("");
            }}
            className="w-full rounded-lg border border-line bg-app px-2.5 py-1.5 font-mono text-[11px] text-ink focus:border-accent focus:outline-none"
          >
            {files.map((file) => (
              <option key={file} value={file}>
                {file}
              </option>
            ))}
          </select>
        )}

        <label className="flex cursor-pointer items-start gap-2 text-[11px] leading-4 text-muted">
          <input
            type="checkbox"
            className="mt-0.5 accent-accent"
            checked={spoilers}
            onChange={(event) => setSpoilers(event.target.checked)}
          />
          <span>
            {sourceBadge?.mode === "required"
              ? "Acknowledge archive source access (raw archive folders may still include spoilers or flags; logged on this attempt)."
              : "Acknowledge possible source/solution exposure (logged on this attempt)."}
          </span>
        </label>

        <div className="flex gap-1.5">
          <button
            type="button"
            disabled={!writable || !spoilers || !selected || busy}
            onClick={() => void loadPreview()}
            className="inline-flex flex-1 items-center justify-center gap-1.5 rounded-lg bg-accent px-2.5 py-1.5 text-[11px] font-semibold text-on-accent transition-colors hover:bg-accent-hover disabled:opacity-40"
          >
            <Icon name="eye" className="h-3.5 w-3.5" />
            {busy ? "Loading…" : "Inspect source"}
          </button>
          <button
            type="button"
            disabled={!writable || !spoilers || !selected || busy}
            onClick={() => void download()}
            className="inline-flex items-center justify-center gap-1 rounded-lg border border-line bg-card px-2.5 py-1.5 text-[11px] font-medium text-muted hover:border-line-strong hover:text-ink disabled:opacity-40"
            title="Download file"
          >
            <Icon name="download" className="h-3.5 w-3.5" />
            Download
          </button>
        </div>
      </div>

      {error && (
        <p role="alert" className="rounded-lg border border-warn/30 bg-warn/10 px-2.5 py-2 text-[11px] text-warn">
          {error}
        </p>
      )}

      {preview && (
        <div className="ops-card animate-fade-up overflow-hidden rounded-xl border border-line bg-app">
          <div className="flex flex-wrap items-center gap-1.5 border-b border-line bg-card/75 px-2.5 py-1.5">
            <span className="min-w-0 truncate font-mono text-[10px] font-semibold text-ink">
              {preview.path}
            </span>
            <span className="rounded border border-line bg-app px-1.5 py-0.5 font-mono text-[9px] text-accent uppercase">
              {preview.language}
            </span>
            <span className="font-mono text-[9px] text-faint tabular-nums">{preview.line_count}L</span>
            <div className="ml-auto flex items-center gap-1">
              <button
                type="button"
                onClick={() => setWrap((v) => !v)}
                title={wrap ? "Disable word wrap" : "Enable word wrap"}
                aria-label="Toggle word wrap"
                className={`rounded p-1 transition-colors ${
                  wrap ? "bg-accent-soft text-accent" : "text-faint hover:bg-hover hover:text-ink"
                }`}
              >
                <Icon name="wrap-text" className="h-3 w-3" />
              </button>
              <button
                type="button"
                onClick={() => void copySource()}
                className="rounded px-1.5 py-0.5 font-mono text-[9.5px] text-muted hover:bg-hover hover:text-ink"
              >
                {copied ? "Copied" : "Copy"}
              </button>
              {onCaptureToNotebook && (
                <button
                  type="button"
                  onClick={() =>
                    onCaptureToNotebook({
                      title: `Source notes: ${preview.path}`,
                      kind: "code_snippet",
                      content: `File: ${preview.path}\n\n${preview.content}`,
                    })
                  }
                  className="rounded border border-accent/30 bg-accent-soft px-1.5 py-0.5 font-mono text-[9.5px] text-accent hover:bg-accent/20"
                >
                  To Notebook
                </button>
              )}
            </div>
          </div>

          <div className="flex items-center gap-2 border-b border-line/70 bg-sidebar/50 px-2.5 py-1.5">
            <Icon name="search" className="h-3 w-3 shrink-0 text-faint" />
            <input
              aria-label="Search inside source file"
              value={search}
              onChange={(event) => setSearch(event.target.value)}
              placeholder="Find in file…"
              className="min-w-0 flex-1 bg-transparent font-mono text-[10.5px] text-ink placeholder:text-faint focus:outline-none"
            />
            {search.trim() && (
              <>
                <span className="shrink-0 font-mono text-[9.5px] text-warn tabular-nums">
                  {matchCount} match{matchCount === 1 ? "" : "es"}
                </span>
                <button
                  type="button"
                  onClick={() => setSearch("")}
                  className="rounded p-0.5 text-faint hover:text-ink"
                  aria-label="Clear search"
                >
                  <Icon name="x" className="h-3 w-3" />
                </button>
              </>
            )}
          </div>

          <CodeViewer
            code={preview.content}
            language={preview.language}
            showLineNumbers
            wrap={wrap}
            searchQuery={search}
            maxHeightClass="max-h-80"
            className="py-2 text-[10.5px] leading-4.5"
          />

          {preview.truncated && (
            <p className="border-t border-line bg-warn/10 px-2.5 py-1 font-mono text-[10px] text-warn">
              Preview truncated at 200 KB — use Download for the full file.
            </p>
          )}
        </div>
      )}
    </div>
  );
}
