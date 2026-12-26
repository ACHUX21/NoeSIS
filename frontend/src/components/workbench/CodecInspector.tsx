import { useMemo, useState } from "react";
import {
  base64Decode,
  base64Encode,
  encodeBase64UrlJson,
  hexDecode,
  hexEncode,
  htmlDecode,
  htmlEncode,
  inspectToken,
  urlDecode,
  urlEncode,
  type CodecResult,
} from "../../lib/codec";
import CodeViewer from "../CodeViewer";
import { useToast } from "../ToastHost";
import { Icon } from "../icons";

interface CodecInspectorProps {
  onSendHeader?: (headerLine: string) => void;
  onCaptureToNotebook?: (draft: { title: string; kind: string; content: string }) => void;
}

type TransformSpec = {
  id: string;
  label: string;
  run: (input: string) => CodecResult;
};

const TRANSFORMS: TransformSpec[] = [
  { id: "b64e", label: "B64 enc", run: (s) => base64Encode(s, false) },
  { id: "b64u", label: "B64URL enc", run: (s) => base64Encode(s, true) },
  { id: "b64d", label: "B64 dec", run: base64Decode },
  { id: "urle", label: "URL enc", run: urlEncode },
  { id: "urld", label: "URL dec", run: urlDecode },
  { id: "hexe", label: "Hex enc", run: hexEncode },
  { id: "hexd", label: "Hex dec", run: hexDecode },
  { id: "htmle", label: "HTML enc", run: htmlEncode },
  { id: "htmld", label: "HTML dec", run: htmlDecode },
];

export default function CodecInspector({
  onSendHeader,
  onCaptureToNotebook,
}: CodecInspectorProps) {
  const { toast } = useToast();
  const [mode, setMode] = useState<"codec" | "jwt">("codec");
  const [input, setInput] = useState("");
  const [output, setOutput] = useState("");
  const [lastOp, setLastOp] = useState<string | null>(null);
  const [error, setError] = useState<string | null>(null);

  const [tokenInput, setTokenInput] = useState("");
  const [jsonEdit, setJsonEdit] = useState("");

  const inspection = useMemo(() => {
    if (!tokenInput.trim()) return null;
    return inspectToken(tokenInput);
  }, [tokenInput]);

  function applyTransform(spec: TransformSpec) {
    if (!input) {
      setError("Enter text to transform first.");
      return;
    }
    const res = spec.run(input);
    if (res.ok) {
      setOutput(res.output);
      setLastOp(spec.label);
      setError(null);
    } else {
      setError(res.error);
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

  function encodeEditedJson() {
    const res = encodeBase64UrlJson(jsonEdit);
    if (!res.ok) {
      setError(res.error);
      return;
    }
    setError(null);
    setTokenInput(res.output);
    toast({ title: "Encoded JSON → Base64URL", tone: "success", durationMs: 1800 });
  }

  return (
    <div className="space-y-2.5">
      <div className="flex items-center gap-1 rounded-xl border border-line bg-app/80 p-1" role="tablist" aria-label="Codec mode">
        <button
          type="button"
          role="tab"
          aria-selected={mode === "codec"}
          onClick={() => {
            setMode("codec");
            setError(null);
          }}
          className={`flex-1 rounded-lg px-2 py-1 font-mono text-[10px] font-medium transition-colors ${
            mode === "codec" ? "bg-card text-ink shadow-xs" : "text-faint hover:text-ink"
          }`}
        >
          Codec
        </button>
        <button
          type="button"
          role="tab"
          aria-selected={mode === "jwt"}
          onClick={() => {
            setMode("jwt");
            setError(null);
          }}
          className={`flex-1 rounded-lg px-2 py-1 font-mono text-[10px] font-medium transition-colors ${
            mode === "jwt" ? "bg-card text-ink shadow-xs" : "text-faint hover:text-ink"
          }`}
        >
          JWT / Cookie
        </button>
      </div>

      {mode === "codec" ? (
        <div className="space-y-2.5">
          <div className="ops-card space-y-2 rounded-xl border border-line bg-app/65 p-2.5">
            <div className="flex items-center justify-between">
              <label htmlFor="codec-input" className="font-mono text-[10px] font-semibold tracking-wider text-faint uppercase">
                Input
              </label>
              <span className="font-mono text-[9.5px] text-faint tabular-nums">
                {input.length} chars
              </span>
            </div>
            <textarea
              id="codec-input"
              rows={3}
              value={input}
              onChange={(event) => setInput(event.target.value)}
              placeholder="Paste Base64, URL-encoded payload, hex, or HTML…"
              className="w-full resize-y rounded-lg border border-line bg-app px-2.5 py-2 font-mono text-[11px] text-ink placeholder:text-faint/70 focus:border-accent focus:outline-none"
            />
            <div className="grid grid-cols-3 gap-1">
              {TRANSFORMS.map((spec) => (
                <button
                  key={spec.id}
                  type="button"
                  onClick={() => applyTransform(spec)}
                  className={`rounded-md border px-2 py-1 font-mono text-[10px] transition-colors ${
                    lastOp === spec.label
                      ? "border-accent/45 bg-accent-soft text-accent"
                      : "border-line bg-card text-muted hover:border-line-strong hover:text-ink"
                  }`}
                >
                  {spec.label}
                </button>
              ))}
            </div>
          </div>

          {error && (
            <p role="alert" className="rounded-lg border border-warn/30 bg-warn/10 px-2.5 py-2 text-[11px] text-warn">
              {error}
            </p>
          )}

          {output && (
            <div className="ops-card animate-fade-up space-y-2 rounded-xl border border-line bg-app/75 p-2.5">
              <div className="flex items-center gap-1.5">
                <span className="font-mono text-[10px] font-semibold tracking-wider text-accent uppercase">
                  Output {lastOp ? `· ${lastOp}` : ""}
                </span>
                <div className="ml-auto flex items-center gap-1">
                  <button
                    type="button"
                    onClick={() => {
                      setInput(output);
                      setOutput("");
                      setLastOp(null);
                    }}
                    className="rounded border border-line bg-card px-1.5 py-0.5 font-mono text-[9.5px] text-muted hover:text-ink"
                    title="Move output back into input for chaining"
                  >
                    ↑ Swap
                  </button>
                  <button
                    type="button"
                    onClick={() => void copyText(output, "Decoded output copied")}
                    className="rounded border border-line bg-card px-1.5 py-0.5 font-mono text-[9.5px] text-muted hover:text-ink"
                  >
                    Copy
                  </button>
                  {onCaptureToNotebook && (
                    <button
                      type="button"
                      onClick={() =>
                        onCaptureToNotebook({
                          title: `Codec (${lastOp ?? "transform"})`,
                          kind: "note",
                          content: `Input:\n${input}\n\nOutput (${lastOp ?? "transform"}):\n${output}`,
                        })
                      }
                      className="rounded border border-accent/30 bg-accent-soft px-1.5 py-0.5 font-mono text-[9.5px] text-accent hover:bg-accent/20"
                    >
                      Save
                    </button>
                  )}
                </div>
              </div>
              <pre className="max-h-40 overflow-auto rounded-lg border border-line bg-card/70 p-2 font-mono text-[11px] whitespace-pre-wrap break-all text-ink">
                {output}
              </pre>
            </div>
          )}
        </div>
      ) : (
        <div className="space-y-2.5">
          <div className="ops-card space-y-2 rounded-xl border border-line bg-app/65 p-2.5">
            <label htmlFor="jwt-input" className="block font-mono text-[10px] font-semibold tracking-wider text-faint uppercase">
              JWT or Base64 JSON cookie
            </label>
            <textarea
              id="jwt-input"
              rows={3}
              value={tokenInput}
              onChange={(event) => {
                setTokenInput(event.target.value);
                setError(null);
              }}
              placeholder="Paste eyJ... JWT, Bearer token, or session=eyJ... cookie"
              className="w-full resize-y rounded-lg border border-line bg-app px-2.5 py-2 font-mono text-[11px] text-ink placeholder:text-faint/70 focus:border-accent focus:outline-none"
            />
          </div>

          {error && (
            <p role="alert" className="rounded-lg border border-warn/30 bg-warn/10 px-2.5 py-2 text-[11px] text-warn">
              {error}
            </p>
          )}

          {inspection && !inspection.ok && (
            <p className="rounded-lg border border-warn/30 bg-warn/10 px-2.5 py-2 text-[11px] text-warn">
              {inspection.error}
            </p>
          )}

          {inspection?.ok && (
            <div className="animate-fade-up space-y-2.5">
              <div className="flex flex-wrap items-center gap-1.5">
                <span className="rounded-md border border-accent/30 bg-accent-soft px-1.5 py-0.5 font-mono text-[10px] font-semibold text-accent uppercase">
                  {inspection.data.kind === "jwt" ? "JWT" : "Base64 JSON"}
                </span>
                {inspection.data.alg && (
                  <span className="rounded-md border border-line bg-card px-1.5 py-0.5 font-mono text-[10px] text-ink">
                    alg: {inspection.data.alg}
                  </span>
                )}
                {inspection.data.claims.map((claim) => (
                  <span
                    key={claim.key}
                    title={claim.iso}
                    className={`rounded-md border px-1.5 py-0.5 font-mono text-[9.5px] ${
                      claim.status === "expired"
                        ? "border-danger/35 bg-danger/10 text-danger"
                        : claim.status === "future"
                          ? "border-warn/35 bg-warn/10 text-warn"
                          : "border-success/35 bg-success/10 text-success"
                    }`}
                  >
                    {claim.key}: {claim.iso.slice(0, 16)}
                  </span>
                ))}
              </div>

              {inspection.data.warnings.map((w) => (
                <p
                  key={w}
                  className="flex items-start gap-1.5 rounded-lg border border-warn/30 bg-warn/10 px-2.5 py-1.5 text-[11px] leading-4 text-warn"
                >
                  <Icon name="alert" className="mt-0.5 h-3 w-3 shrink-0" />
                  <span>{w}</span>
                </p>
              ))}

              {inspection.data.header && (
                <div className="overflow-hidden rounded-xl border border-line bg-app">
                  <div className="border-b border-line bg-card/70 px-2.5 py-1 font-mono text-[9.5px] font-semibold tracking-wider text-faint uppercase">
                    Header
                  </div>
                  <CodeViewer
                    code={JSON.stringify(inspection.data.header, null, 2)}
                    language="json"
                    wrap
                    maxHeightClass="max-h-32"
                    className="py-1.5 text-[10.5px]"
                  />
                </div>
              )}

              <div className="overflow-hidden rounded-xl border border-line bg-app">
                <div className="flex items-center justify-between border-b border-line bg-card/70 px-2.5 py-1">
                  <span className="font-mono text-[9.5px] font-semibold tracking-wider text-faint uppercase">
                    Payload
                  </span>
                  <button
                    type="button"
                    onClick={() => setJsonEdit(JSON.stringify(inspection.data.payload, null, 2))}
                    className="font-mono text-[9.5px] text-accent hover:underline"
                  >
                    Load into encoder
                  </button>
                </div>
                <CodeViewer
                  code={JSON.stringify(inspection.data.payload, null, 2)}
                  language="json"
                  wrap
                  maxHeightClass="max-h-40"
                  className="py-1.5 text-[10.5px]"
                />
              </div>

              {onSendHeader && (
                <div className="flex flex-wrap gap-1.5">
                  <button
                    type="button"
                    onClick={() => onSendHeader(`Cookie: session=${inspection.data.normalizedToken}`)}
                    className="inline-flex flex-1 items-center justify-center gap-1 rounded-lg border border-accent/35 bg-accent-soft px-2 py-1.5 font-mono text-[10px] font-medium text-accent transition-colors hover:bg-accent/20"
                  >
                    → Cookie: session=…
                  </button>
                  {inspection.data.kind === "jwt" && (
                    <button
                      type="button"
                      onClick={() =>
                        onSendHeader(`Authorization: Bearer ${inspection.data.normalizedToken}`)
                      }
                      className="inline-flex flex-1 items-center justify-center gap-1 rounded-lg border border-line bg-card px-2 py-1.5 font-mono text-[10px] font-medium text-ink transition-colors hover:border-line-strong"
                    >
                      → Bearer Header
                    </button>
                  )}
                </div>
              )}
            </div>
          )}

          <div className="ops-card space-y-2 rounded-xl border border-line bg-app/50 p-2.5">
            <label htmlFor="jwt-json-encode" className="block font-mono text-[10px] font-semibold tracking-wider text-faint uppercase">
              Encode JSON → Base64URL
            </label>
            <textarea
              id="jwt-json-encode"
              rows={2}
              value={jsonEdit}
              onChange={(event) => setJsonEdit(event.target.value)}
              placeholder='{"user": "alex", "role": "admin"}'
              className="w-full resize-y rounded-lg border border-line bg-app px-2.5 py-1.5 font-mono text-[11px] text-ink placeholder:text-faint/70 focus:border-accent focus:outline-none"
            />
            <button
              type="button"
              disabled={!jsonEdit.trim()}
              onClick={encodeEditedJson}
              className="w-full rounded-lg border border-line bg-card px-2.5 py-1.5 font-mono text-[10.5px] font-medium text-ink transition-colors hover:border-accent/45 hover:text-accent disabled:opacity-40"
            >
              Encode &amp; inspect ↑
            </button>
          </div>
        </div>
      )}
    </div>
  );
}
