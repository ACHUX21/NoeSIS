import { useState } from "react";
import { downloadLiveSource, previewLiveSource } from "../../lib/api";
import { errorMessage } from "../../lib/format";
import { sourceRequirementBadge } from "../../lib/live-ctfs";
import type { SourcePreviewResponse, SourceRequirement } from "../../types";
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
  const [selected, setSelected] = useState(files[0] ?? "");
  const [spoilers, setSpoilers] = useState(false);
  const [busy, setBusy] = useState(false);
  const [error, setError] = useState<string | null>(null);
  const [preview, setPreview] = useState<SourcePreviewResponse | null>(null);
  const [copied, setCopied] = useState(false);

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
    } catch (failure) {
      setError(errorMessage(failure));
    } finally {
      setBusy(false);
    }
  }

  const lines = preview?.content.split("\n") ?? [];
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
      <div className="space-y-2 rounded-xl border border-line bg-app/60 p-2.5">
        <select
          aria-label="Challenge source file"
          value={selected}
          onChange={(event) => {
            setSelected(event.target.value);
            setPreview(null);
          }}
          className="w-full rounded-lg border border-line bg-app px-2.5 py-1.5 font-mono text-[11px] text-ink focus:border-accent focus:outline-none"
        >
          {files.map((file) => (
            <option key={file} value={file}>
              {file}
            </option>
          ))}
        </select>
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
        <div className="overflow-hidden rounded-xl border border-line bg-app">
          <div className="flex items-center gap-2 border-b border-line bg-card/70 px-2.5 py-1.5">
            <span className="truncate font-mono text-[10px] font-semibold text-ink">
              {preview.path}
            </span>
            <span className="rounded bg-app px-1.5 py-0.5 font-mono text-[9px] text-faint uppercase">
              {preview.language}
            </span>
            <span className="font-mono text-[9px] text-faint">{preview.line_count}L</span>
            <div className="ml-auto flex items-center gap-1">
              <button
                type="button"
                onClick={() => {
                  void navigator.clipboard.writeText(preview.content);
                  setCopied(true);
                  window.setTimeout(() => setCopied(false), 1500);
                }}
                className="rounded px-1.5 py-0.5 font-mono text-[9px] text-muted hover:bg-hover hover:text-ink"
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
                  className="rounded border border-accent/30 bg-accent-soft px-1.5 py-0.5 font-mono text-[9px] text-accent hover:bg-accent/20"
                >
                  To Notebook
                </button>
              )}
            </div>
          </div>
          <div className="max-h-72 overflow-auto p-2 font-mono text-[10px] leading-4.5">
            {lines.map((line, index) => (
              <div key={index} className="flex gap-3">
                <span className="w-6 shrink-0 select-none text-right text-faint/60">
                  {index + 1}
                </span>
                <span className="whitespace-pre text-ink">{line || " "}</span>
              </div>
            ))}
          </div>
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
