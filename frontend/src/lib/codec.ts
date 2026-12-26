export type CodecResult = { ok: true; output: string } | { ok: false; error: string };

const encoder = new TextEncoder();
const decoder = new TextDecoder("utf-8", { fatal: true });

function bytesToBase64(bytes: Uint8Array): string {
  let binary = "";
  for (let i = 0; i < bytes.length; i += 1) {
    binary += String.fromCharCode(bytes[i]);
  }
  return btoa(binary);
}

function base64ToBytes(raw: string): Uint8Array {
  const normalized = raw.replace(/\s+/g, "").replaceAll("-", "+").replaceAll("_", "/");
  if (!normalized || /[^A-Za-z0-9+/=]/.test(normalized)) {
    throw new Error("Input contains invalid Base64 characters.");
  }
  const rem = normalized.length % 4;
  if (rem === 1) {
    throw new Error("Invalid Base64 length.");
  }
  const padded = rem === 0 ? normalized : normalized + "=".repeat(4 - rem);
  const binary = atob(padded);
  const bytes = new Uint8Array(binary.length);
  for (let i = 0; i < binary.length; i += 1) {
    bytes[i] = binary.charCodeAt(i);
  }
  return bytes;
}

export function base64Encode(input: string, urlSafe = false): CodecResult {
  try {
    let out = bytesToBase64(encoder.encode(input));
    if (urlSafe) {
      out = out.replaceAll("+", "-").replaceAll("/", "_").replace(/=+$/, "");
    }
    return { ok: true, output: out };
  } catch (err) {
    return { ok: false, error: err instanceof Error ? err.message : "Base64 encode failed." };
  }
}

export function base64Decode(input: string): CodecResult {
  try {
    const bytes = base64ToBytes(input);
    return { ok: true, output: decoder.decode(bytes) };
  } catch (err) {
    return { ok: false, error: err instanceof Error ? err.message : "Base64 decode failed." };
  }
}

export function urlEncode(input: string): CodecResult {
  try {
    return { ok: true, output: encodeURIComponent(input) };
  } catch (err) {
    return { ok: false, error: err instanceof Error ? err.message : "URL encode failed." };
  }
}

export function urlDecode(input: string): CodecResult {
  try {
    return { ok: true, output: decodeURIComponent(input.replaceAll("+", " ")) };
  } catch {
    return { ok: false, error: "Malformed percent-encoding in input." };
  }
}

export function hexEncode(input: string): CodecResult {
  const bytes = encoder.encode(input);
  let out = "";
  for (let i = 0; i < bytes.length; i += 1) {
    out += bytes[i].toString(16).padStart(2, "0");
  }
  return { ok: true, output: out };
}

export function hexDecode(input: string): CodecResult {
  const cleaned = input.replace(/0x/gi, "").replace(/[^0-9a-fA-F]/g, "");
  if (!cleaned) return { ok: false, error: "No hex digits found." };
  if (cleaned.length % 2 !== 0) return { ok: false, error: "Hex string must have an even number of digits." };
  const bytes = new Uint8Array(cleaned.length / 2);
  for (let i = 0; i < cleaned.length; i += 2) {
    bytes[i / 2] = parseInt(cleaned.slice(i, i + 2), 16);
  }
  try {
    return { ok: true, output: decoder.decode(bytes) };
  } catch {
    return { ok: false, error: "Decoded hex bytes are not valid UTF-8." };
  }
}

export function htmlEncode(input: string): CodecResult {
  return {
    ok: true,
    output: input
      .replaceAll("&", "&amp;")
      .replaceAll("<", "&lt;")
      .replaceAll(">", "&gt;")
      .replaceAll('"', "&quot;")
      .replaceAll("'", "&#39;"),
  };
}

export function htmlDecode(input: string): CodecResult {
  const named: Record<string, string> = {
    amp: "&",
    lt: "<",
    gt: ">",
    quot: '"',
    apos: "'",
    nbsp: " ",
  };
  const output = input.replace(/&(#x[0-9a-fA-F]+|#\d+|[a-zA-Z]+);/g, (match, entity: string) => {
    if (entity.startsWith("#x") || entity.startsWith("#X")) {
      const code = parseInt(entity.slice(2), 16);
      return Number.isFinite(code) && code >= 0 && code <= 0x10ffff ? String.fromCodePoint(code) : match;
    }
    if (entity.startsWith("#")) {
      const code = parseInt(entity.slice(1), 10);
      return Number.isFinite(code) && code >= 0 && code <= 0x10ffff ? String.fromCodePoint(code) : match;
    }
    return named[entity] ?? match;
  });
  return { ok: true, output };
}

export interface JwtClaimTime {
  key: string;
  label: string;
  iso: string;
  status: "expired" | "active" | "future";
}

export interface JwtInspection {
  kind: "jwt" | "base64_json";
  header: Record<string, unknown> | null;
  payload: Record<string, unknown>;
  signature: string | null;
  alg: string | null;
  warnings: string[];
  claims: JwtClaimTime[];
  normalizedToken: string;
}

function isPlainObject(value: unknown): value is Record<string, unknown> {
  return value !== null && typeof value === "object" && !Array.isArray(value);
}

function extractClaims(payload: Record<string, unknown>, nowSec: number): JwtClaimTime[] {
  const specs: { key: string; label: string }[] = [
    { key: "iat", label: "Issued at" },
    { key: "nbf", label: "Not before" },
    { key: "exp", label: "Expires" },
  ];
  const claims: JwtClaimTime[] = [];
  for (const spec of specs) {
    const val = payload[spec.key];
    if (typeof val !== "number" || !Number.isFinite(val)) continue;
    const status: JwtClaimTime["status"] =
      spec.key === "exp"
        ? val <= nowSec
          ? "expired"
          : "active"
        : spec.key === "nbf" && val > nowSec
          ? "future"
          : "active";
    claims.push({
      key: spec.key,
      label: spec.label,
      iso: new Date(val * 1000).toISOString().replace("T", " ").slice(0, 19) + "Z",
      status,
    });
  }
  return claims;
}

export function inspectToken(raw: string, nowMs = Date.now()): { ok: true; data: JwtInspection } | { ok: false; error: string } {
  let token = raw.trim();
  if (!token) return { ok: false, error: "Paste a JWT or Base64 JSON cookie to inspect." };
  // Strip optional Authorization: Bearer / Cookie: name= prefixes
  token = token.replace(/^authorization:\s*/i, "").replace(/^bearer\s+/i, "").trim();
  token = token.replace(/^cookie:\s*/i, "").trim();
  if (token.includes("=") && !token.includes(".")) {
    const eq = token.indexOf("=");
    const prefix = token.slice(0, eq).trim();
    if (/^[A-Za-z0-9_.-]+$/.test(prefix)) {
      token = token.slice(eq + 1).split(";")[0].trim();
    }
  } else if (/^[A-Za-z0-9_.-]+=/.test(token)) {
    token = token.slice(token.indexOf("=") + 1).split(";")[0].trim();
  }

  const nowSec = nowMs / 1000;
  const parts = token.split(".");
  if (parts.length === 3) {
    const hdrDecoded = base64Decode(parts[0]);
    const payDecoded = base64Decode(parts[1]);
    if (!hdrDecoded.ok || !payDecoded.ok) {
      return { ok: false, error: "Could not Base64URL-decode JWT header or payload." };
    }
    try {
      const header: unknown = JSON.parse(hdrDecoded.output);
      const payload: unknown = JSON.parse(payDecoded.output);
      if (!isPlainObject(header) || !isPlainObject(payload)) {
        return { ok: false, error: "JWT header and payload must be JSON objects." };
      }
      const alg = typeof header.alg === "string" ? header.alg : null;
      const warnings: string[] = [];
      if (!alg || alg.toLowerCase() === "none") {
        warnings.push("Algorithm is 'none' or missing — signature is not verified.");
      }
      if (!parts[2]) {
        warnings.push("Signature segment is empty.");
      }
      const claims = extractClaims(payload, nowSec);
      if (claims.some((c) => c.key === "exp" && c.status === "expired")) {
        warnings.push("Token exp claim is in the past.");
      }
      return {
        ok: true,
        data: {
          kind: "jwt",
          header,
          payload,
          signature: parts[2] || null,
          alg,
          warnings,
          claims,
          normalizedToken: token,
        },
      };
    } catch {
      return { ok: false, error: "JWT header or payload is not valid JSON." };
    }
  }

  if (parts.length === 1) {
    const decoded = base64Decode(token);
    if (!decoded.ok) {
      return { ok: false, error: "Not a valid 3-part JWT or Base64 JSON cookie." };
    }
    try {
      const payload: unknown = JSON.parse(decoded.output);
      if (!isPlainObject(payload)) {
        return { ok: false, error: "Decoded Base64 value is not a JSON object." };
      }
      return {
        ok: true,
        data: {
          kind: "base64_json",
          header: null,
          payload,
          signature: null,
          alg: null,
          warnings: [
            "Unsigned Base64 JSON cookie — Base64 provides encoding only, not integrity or authenticity.",
          ],
          claims: extractClaims(payload, nowSec),
          normalizedToken: token,
        },
      };
    } catch {
      return { ok: false, error: "Decoded Base64 value is not valid JSON." };
    }
  }

  return { ok: false, error: "Expected a 3-part JWT (a.b.c) or single Base64 JSON cookie." };
}

export function encodeBase64UrlJson(jsonText: string): CodecResult {
  try {
    const parsed: unknown = JSON.parse(jsonText);
    const compact = JSON.stringify(parsed);
    return base64Encode(compact, true);
  } catch {
    return { ok: false, error: "Payload must be valid JSON before encoding." };
  }
}
