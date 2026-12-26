export interface ParsedRawHttp {
  method: string;
  path: string;
  headersText: string;
  body: string;
}

const VALID_METHODS = new Set(["GET", "OPTIONS", "POST", "PATCH", "PUT", "DELETE", "HEAD"]);
const STRIPPED_HEADERS = new Set(["host", "content-length", "connection"]);

export function parseRawHttpRequest(
  raw: string,
): { ok: true; data: ParsedRawHttp } | { ok: false; error: string } {
  const normalized = raw.replace(/\r\n/g, "\n").trimStart();
  if (!normalized) return { ok: false, error: "Paste a raw HTTP request first." };

  const blankIdx = normalized.indexOf("\n\n");
  const headSection = blankIdx === -1 ? normalized : normalized.slice(0, blankIdx);
  const body = blankIdx === -1 ? "" : normalized.slice(blankIdx + 2);
  const lines = headSection.split("\n");
  const reqLine = lines[0]?.trim() ?? "";
  const match = /^([A-Za-z]+)\s+(\S+)(?:\s+HTTP\/\d(?:\.\d)?)?$/i.exec(reqLine);
  if (!match) {
    return { ok: false, error: "First line must look like: GET /api/path HTTP/1.1" };
  }

  const method = match[1].toUpperCase();
  if (!VALID_METHODS.has(method)) {
    return { ok: false, error: `Unsupported HTTP method: ${method}` };
  }

  let path = match[2];
  if (/^https?:\/\//i.test(path)) {
    try {
      const url = new URL(path);
      path = `${url.pathname || "/"}${url.search}`;
    } catch {
      return { ok: false, error: "Could not parse URL in request line." };
    }
  } else if (!path.startsWith("/")) {
    path = `/${path}`;
  }

  const keptHeaders: string[] = [];
  for (const line of lines.slice(1)) {
    const trimmed = line.trim();
    if (!trimmed) continue;
    const colon = trimmed.indexOf(":");
    if (colon <= 0) continue;
    const name = trimmed.slice(0, colon).trim();
    const value = trimmed.slice(colon + 1).trim();
    if (STRIPPED_HEADERS.has(name.toLowerCase())) continue;
    keptHeaders.push(`${name}: ${value}`);
  }

  return {
    ok: true,
    data: {
      method,
      path,
      headersText: keptHeaders.join("\n"),
      body: method === "GET" || method === "HEAD" ? "" : body,
    },
  };
}

export interface ParsedSetCookie {
  name: string;
  value: string;
  pair: string;
}

export function extractSetCookies(headers: { name: string; value: string }[]): ParsedSetCookie[] {
  const found: ParsedSetCookie[] = [];
  for (const header of headers) {
    if (header.name.toLowerCase() !== "set-cookie") continue;
    const firstPart = header.value.split(";")[0]?.trim() ?? "";
    const eq = firstPart.indexOf("=");
    if (eq <= 0) continue;
    const name = firstPart.slice(0, eq).trim();
    const value = firstPart.slice(eq + 1).trim();
    if (!name) continue;
    found.push({ name, value, pair: `${name}=${value}` });
  }
  return found;
}

export function mergeCookieHeader(
  headersText: string,
  cookies: { name: string; value: string }[],
): string {
  if (!cookies.length) return headersText;
  const lines = headersText
    .split("\n")
    .map((line) => line.trim())
    .filter(Boolean);

  const cookieIdx = lines.findIndex((line) => /^cookie\s*:/i.test(line));
  const map = new Map<string, string>();
  const order: string[] = [];

  if (cookieIdx >= 0) {
    const existing = lines[cookieIdx].slice(lines[cookieIdx].indexOf(":") + 1);
    for (const part of existing.split(";")) {
      const trimmed = part.trim();
      const eq = trimmed.indexOf("=");
      if (eq <= 0) continue;
      const k = trimmed.slice(0, eq).trim();
      const v = trimmed.slice(eq + 1).trim();
      if (!map.has(k)) order.push(k);
      map.set(k, v);
    }
  }

  for (const cookie of cookies) {
    if (!map.has(cookie.name)) order.push(cookie.name);
    map.set(cookie.name, cookie.value);
  }

  const mergedLine = `Cookie: ${order.map((k) => `${k}=${map.get(k) ?? ""}`).join("; ")}`;
  if (cookieIdx >= 0) {
    lines[cookieIdx] = mergedLine;
  } else {
    lines.push(mergedLine);
  }
  return lines.join("\n");
}

export function mergeHeaderLine(headersText: string, headerLine: string): string {
  const trimmed = headerLine.trim();
  const colon = trimmed.indexOf(":");
  if (colon <= 0) return headersText;
  const name = trimmed.slice(0, colon).trim();
  const value = trimmed.slice(colon + 1).trim();

  if (name.toLowerCase() === "cookie") {
    const cookies: { name: string; value: string }[] = [];
    for (const part of value.split(";")) {
      const eq = part.indexOf("=");
      if (eq <= 0) continue;
      const ck = part.slice(0, eq).trim();
      const cv = part.slice(eq + 1).trim();
      if (ck) cookies.push({ name: ck, value: cv });
    }
    return cookies.length ? mergeCookieHeader(headersText, cookies) : headersText;
  }

  const lines = headersText
    .split("\n")
    .map((line) => line.trim())
    .filter(Boolean);
  const idx = lines.findIndex((line) => {
    const c = line.indexOf(":");
    return c > 0 && line.slice(0, c).trim().toLowerCase() === name.toLowerCase();
  });
  const formatted = `${name}: ${value}`;
  if (idx >= 0) lines[idx] = formatted;
  else lines.push(formatted);
  return lines.join("\n");
}

export interface DiffRow {
  kind: "same" | "add" | "del";
  leftNum: number | null;
  rightNum: number | null;
  text: string;
}

const MAX_DIFF_LINES = 400;

export function diffLines(
  leftText: string,
  rightText: string,
): { rows: DiffRow[]; added: number; removed: number; truncated: boolean } {
  const leftAll = leftText.split("\n");
  const rightAll = rightText.split("\n");
  const truncated = leftAll.length > MAX_DIFF_LINES || rightAll.length > MAX_DIFF_LINES;
  const a = truncated ? leftAll.slice(0, MAX_DIFF_LINES) : leftAll;
  const b = truncated ? rightAll.slice(0, MAX_DIFF_LINES) : rightAll;
  const m = a.length;
  const n = b.length;

  // Compute LCS length table compactly with Uint16Array rows.
  const dp: Uint16Array[] = Array.from({ length: m + 1 }, () => new Uint16Array(n + 1));
  for (let i = m - 1; i >= 0; i -= 1) {
    const row = dp[i];
    const nextRow = dp[i + 1];
    for (let j = n - 1; j >= 0; j -= 1) {
      if (a[i] === b[j]) row[j] = nextRow[j + 1] + 1;
      else row[j] = nextRow[j] >= row[j + 1] ? nextRow[j] : row[j + 1];
    }
  }

  const rows: DiffRow[] = [];
  let i = 0;
  let j = 0;
  let added = 0;
  let removed = 0;
  while (i < m && j < n) {
    if (a[i] === b[j]) {
      rows.push({ kind: "same", leftNum: i + 1, rightNum: j + 1, text: a[i] });
      i += 1;
      j += 1;
    } else if (dp[i + 1][j] >= dp[i][j + 1]) {
      rows.push({ kind: "del", leftNum: i + 1, rightNum: null, text: a[i] });
      removed += 1;
      i += 1;
    } else {
      rows.push({ kind: "add", leftNum: null, rightNum: j + 1, text: b[j] });
      added += 1;
      j += 1;
    }
  }
  while (i < m) {
    rows.push({ kind: "del", leftNum: i + 1, rightNum: null, text: a[i] });
    removed += 1;
    i += 1;
  }
  while (j < n) {
    rows.push({ kind: "add", leftNum: null, rightNum: j + 1, text: b[j] });
    added += 1;
    j += 1;
  }

  return { rows, added, removed, truncated };
}
