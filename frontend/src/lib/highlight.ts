export type TokenType = "plain" | "kw" | "str" | "num" | "fn" | "com" | "tag" | "key" | "op";

export interface CodeToken {
  type: TokenType;
  text: string;
}

const LANG_ALIASES: Record<string, string> = {
  py: "python",
  python: "python",
  python3: "python",
  js: "js",
  jsx: "js",
  ts: "js",
  tsx: "js",
  javascript: "js",
  typescript: "js",
  mjs: "js",
  cjs: "js",
  json: "json",
  jsonc: "json",
  http: "http",
  headers: "http",
  sql: "sql",
  sqlite: "sql",
  postgres: "sql",
  mysql: "sql",
  sh: "bash",
  bash: "bash",
  shell: "bash",
  zsh: "bash",
  curl: "bash",
  html: "html",
  htm: "html",
  xml: "html",
  svg: "html",
  yml: "yaml",
  yaml: "yaml",
  toml: "yaml",
  ini: "yaml",
  env: "yaml",
  dockerfile: "dockerfile",
  docker: "dockerfile",
  makefile: "yaml",
};

const KEYWORDS: Record<string, Set<string>> = {
  python: new Set([
    "def", "class", "return", "import", "from", "as", "if", "elif", "else", "for", "while",
    "try", "except", "finally", "with", "async", "await", "yield", "lambda", "pass", "break",
    "continue", "raise", "assert", "and", "or", "not", "in", "is", "None", "True", "False",
    "global", "nonlocal", "del", "match", "case",
  ]),
  js: new Set([
    "const", "let", "var", "function", "return", "import", "export", "from", "default", "if",
    "else", "for", "while", "do", "switch", "case", "break", "continue", "try", "catch",
    "finally", "throw", "new", "class", "extends", "super", "this", "async", "await", "yield",
    "typeof", "instanceof", "in", "of", "true", "false", "null", "undefined", "void", "delete",
    "interface", "type", "as", "readonly",
  ]),
  sql: new Set([
    "select", "from", "where", "insert", "into", "values", "update", "set", "delete", "create",
    "table", "drop", "alter", "join", "inner", "left", "right", "outer", "on", "as", "and",
    "or", "not", "null", "is", "in", "like", "order", "by", "group", "having", "limit",
    "offset", "union", "all", "distinct", "exists", "case", "when", "then", "else", "end",
    "primary", "key", "foreign", "references", "index", "count", "sum", "avg", "min", "max",
    "asc", "desc", "true", "false",
  ]),
  bash: new Set([
    "if", "then", "else", "elif", "fi", "for", "do", "done", "while", "case", "esac", "in",
    "function", "return", "exit", "export", "local", "echo", "cd", "curl", "python", "python3",
    "node", "npm", "uv", "docker", "grep", "awk", "sed", "cat", "ls", "chmod", "true", "false",
  ]),
  dockerfile: new Set([
    "FROM", "RUN", "CMD", "LABEL", "EXPOSE", "ENV", "ADD", "COPY", "ENTRYPOINT", "VOLUME",
    "USER", "WORKDIR", "ARG", "HEALTHCHECK", "SHELL", "STOPSIGNAL", "AS",
  ]),
  json: new Set(["true", "false", "null"]),
  generic: new Set([
    "def", "fn", "func", "function", "const", "let", "var", "return", "if", "else", "for",
    "while", "class", "import", "from", "export", "try", "catch", "except", "async", "await",
    "true", "false", "null", "none", "None", "True", "False",
  ]),
};

export function normalizeLanguage(lang?: string): string {
  if (!lang) return "plain";
  const clean = lang.trim().toLowerCase().replace(/^language-/, "");
  return LANG_ALIASES[clean] ?? clean;
}

function push(tokens: CodeToken[], type: TokenType, text: string): void {
  if (!text) return;
  const last = tokens[tokens.length - 1];
  if (last && last.type === type) {
    last.text += text;
  } else {
    tokens.push({ type, text });
  }
}

function readQuoted(line: string, start: number, quote: string): number {
  let i = start + 1;
  while (i < line.length) {
    const ch = line[i];
    if (ch === "\\" && i + 1 < line.length) {
      i += 2;
      continue;
    }
    if (ch === quote) return i + 1;
    i += 1;
  }
  return line.length;
}

function tokenizeHttpLine(line: string): CodeToken[] {
  const tokens: CodeToken[] = [];
  const reqMatch = /^(GET|POST|PUT|PATCH|DELETE|HEAD|OPTIONS|CONNECT|TRACE)(\s+)(\S+)(\s+)(HTTP\/\d(?:\.\d)?)(.*)$/.exec(
    line,
  );
  if (reqMatch) {
    push(tokens, "kw", reqMatch[1]);
    push(tokens, "plain", reqMatch[2]);
    push(tokens, "str", reqMatch[3]);
    push(tokens, "plain", reqMatch[4]);
    push(tokens, "num", reqMatch[5]);
    push(tokens, "plain", reqMatch[6]);
    return tokens;
  }
  const respMatch = /^(HTTP\/\d(?:\.\d)?)(\s+)(\d{3})(.*)$/.exec(line);
  if (respMatch) {
    push(tokens, "kw", respMatch[1]);
    push(tokens, "plain", respMatch[2]);
    push(tokens, "num", respMatch[3]);
    push(tokens, "fn", respMatch[4]);
    return tokens;
  }
  const headerMatch = /^([A-Za-z0-9-]+)(:)(\s?)(.*)$/.exec(line);
  if (headerMatch) {
    push(tokens, "key", headerMatch[1]);
    push(tokens, "op", headerMatch[2]);
    push(tokens, "plain", headerMatch[3]);
    push(tokens, "str", headerMatch[4]);
    return tokens;
  }
  return [{ type: "plain", text: line }];
}

function tokenizeJsonLine(line: string): CodeToken[] {
  const tokens: CodeToken[] = [];
  let i = 0;
  while (i < line.length) {
    const ch = line[i];
    if (ch === '"') {
      const end = readQuoted(line, i, '"');
      const raw = line.slice(i, end);
      let k = end;
      while (k < line.length && (line[k] === " " || line[k] === "\t")) k += 1;
      push(tokens, line[k] === ":" ? "key" : "str", raw);
      i = end;
      continue;
    }
    if ((ch >= "0" && ch <= "9") || (ch === "-" && i + 1 < line.length && line[i + 1] >= "0" && line[i + 1] <= "9")) {
      const m = /^-?\d+(?:\.\d+)?(?:[eE][+-]?\d+)?/.exec(line.slice(i));
      if (m) {
        push(tokens, "num", m[0]);
        i += m[0].length;
        continue;
      }
    }
    if ((ch >= "a" && ch <= "z") || (ch >= "A" && ch <= "Z")) {
      const m = /^[A-Za-z]+/.exec(line.slice(i));
      if (m) {
        push(tokens, KEYWORDS.json.has(m[0]) ? "kw" : "plain", m[0]);
        i += m[0].length;
        continue;
      }
    }
    if ("{}[]:,".includes(ch)) {
      push(tokens, "op", ch);
      i += 1;
      continue;
    }
    push(tokens, "plain", ch);
    i += 1;
  }
  return tokens;
}

function tokenizeHtmlLine(line: string): CodeToken[] {
  const tokens: CodeToken[] = [];
  let i = 0;
  while (i < line.length) {
    if (line.startsWith("<!--", i)) {
      const end = line.indexOf("-->", i + 4);
      const sliceEnd = end === -1 ? line.length : end + 3;
      push(tokens, "com", line.slice(i, sliceEnd));
      i = sliceEnd;
      continue;
    }
    if (line[i] === "<") {
      const close = line.indexOf(">", i + 1);
      const tagEnd = close === -1 ? line.length : close + 1;
      const chunk = line.slice(i, tagEnd);
      const tagMatch = /^(<\/?[A-Za-z0-9:_-]+)([\s\S]*?)(\/?>?)$/.exec(chunk);
      if (tagMatch) {
        push(tokens, "tag", tagMatch[1]);
        const attrs = tagMatch[2];
        let j = 0;
        while (j < attrs.length) {
          const c = attrs[j];
          if (c === '"' || c === "'") {
            const end = readQuoted(attrs, j, c);
            push(tokens, "str", attrs.slice(j, end));
            j = end;
            continue;
          }
          if (/[A-Za-z_:@-]/.test(c)) {
            const m = /^[A-Za-z0-9_:@.-]+/.exec(attrs.slice(j));
            if (m) {
              push(tokens, "key", m[0]);
              j += m[0].length;
              continue;
            }
          }
          push(tokens, c === "=" ? "op" : "plain", c);
          j += 1;
        }
        push(tokens, "tag", tagMatch[3]);
      } else {
        push(tokens, "tag", chunk);
      }
      i = tagEnd;
      continue;
    }
    const nextLt = line.indexOf("<", i);
    const end = nextLt === -1 ? line.length : nextLt;
    push(tokens, "plain", line.slice(i, end));
    i = end;
  }
  return tokens;
}

function tokenizeYamlLine(line: string): CodeToken[] {
  const tokens: CodeToken[] = [];
  const trimmedStart = line.length - line.trimStart().length;
  const indent = line.slice(0, trimmedStart);
  const rest = line.slice(trimmedStart);
  if (indent) push(tokens, "plain", indent);
  if (rest.startsWith("#")) {
    push(tokens, "com", rest);
    return tokens;
  }
  const kvMatch = /^(-\s+)?([A-Za-z0-9_.-]+)(\s*[:=]\s?)(.*)$/.exec(rest);
  if (kvMatch) {
    if (kvMatch[1]) push(tokens, "op", kvMatch[1]);
    push(tokens, "key", kvMatch[2]);
    push(tokens, "op", kvMatch[3]);
    const val = kvMatch[4];
    if (val.startsWith('"') || val.startsWith("'")) {
      push(tokens, "str", val);
    } else if (/^(?:true|false|null|~)$/i.test(val.trim())) {
      push(tokens, "kw", val);
    } else if (/^-?\d+(?:\.\d+)?$/.test(val.trim())) {
      push(tokens, "num", val);
    } else {
      push(tokens, "plain", val);
    }
    return tokens;
  }
  push(tokens, "plain", rest);
  return tokens;
}

/**
 * Lossless single-pass tokenizer for code & HTTP previews.
 * Invariant: `tokenizeLine(line, lang).map(t => t.text).join("") === line`.
 */
export function tokenizeLine(line: string, language?: string): CodeToken[] {
  if (!line) return [];
  const lang = normalizeLanguage(language);
  if (lang === "plain" || lang === "text" || lang === "txt") {
    return [{ type: "plain", text: line }];
  }
  if (lang === "http") return tokenizeHttpLine(line);
  if (lang === "json") return tokenizeJsonLine(line);
  if (lang === "html") return tokenizeHtmlLine(line);
  if (lang === "yaml") return tokenizeYamlLine(line);

  const kwSet = KEYWORDS[lang] ?? KEYWORDS.generic;
  const usesHashComment = lang === "python" || lang === "bash" || lang === "dockerfile";
  const usesDashComment = lang === "sql";
  const usesSlashComment = lang === "js" || lang === "generic" || lang === "c" || lang === "go" || lang === "rust" || lang === "java" || lang === "php";
  const tokens: CodeToken[] = [];

  let i = 0;
  while (i < line.length) {
    const ch = line[i];

    // Line comments
    if (usesHashComment && ch === "#") {
      push(tokens, "com", line.slice(i));
      break;
    }
    if (usesDashComment && ch === "-" && line[i + 1] === "-") {
      push(tokens, "com", line.slice(i));
      break;
    }
    if (usesSlashComment && ch === "/" && line[i + 1] === "/") {
      push(tokens, "com", line.slice(i));
      break;
    }
    if (usesSlashComment && ch === "/" && line[i + 1] === "*") {
      const end = line.indexOf("*/", i + 2);
      const sliceEnd = end === -1 ? line.length : end + 2;
      push(tokens, "com", line.slice(i, sliceEnd));
      i = sliceEnd;
      continue;
    }

    // Strings
    if (ch === '"' || ch === "'" || (lang === "js" && ch === "`")) {
      const end = readQuoted(line, i, ch);
      push(tokens, "str", line.slice(i, end));
      i = end;
      continue;
    }

    // Decorators / shell flags / variables
    if (lang === "python" && ch === "@") {
      const m = /^@[A-Za-z_][A-Za-z0-9_.]*/.exec(line.slice(i));
      if (m) {
        push(tokens, "fn", m[0]);
        i += m[0].length;
        continue;
      }
    }
    if (lang === "bash" && ch === "$") {
      const m = /^\$(?:\{[^}]*\}|[A-Za-z_][A-Za-z0-9_]*|\d|[?*@#])/.exec(line.slice(i));
      if (m) {
        push(tokens, "key", m[0]);
        i += m[0].length;
        continue;
      }
    }

    // Numbers
    if (ch >= "0" && ch <= "9") {
      const m = /^(?:0x[0-9a-fA-F]+|\d+(?:\.\d+)?)/.exec(line.slice(i));
      if (m) {
        push(tokens, "num", m[0]);
        i += m[0].length;
        continue;
      }
    }

    // Identifiers, keywords, and function calls
    if ((ch >= "a" && ch <= "z") || (ch >= "A" && ch <= "Z") || ch === "_") {
      const m = /^[A-Za-z_][A-Za-z0-9_]*/.exec(line.slice(i));
      if (m) {
        const word = m[0];
        const nextChar = line[i + word.length];
        const isKw = lang === "sql" ? kwSet.has(word.toLowerCase()) : kwSet.has(word);
        if (isKw) {
          push(tokens, "kw", word);
        } else if (nextChar === "(") {
          push(tokens, "fn", word);
        } else {
          push(tokens, "plain", word);
        }
        i += word.length;
        continue;
      }
    }

    // Operators / punctuation
    if ("=+-*/%<>!&|^~?:;.,()[]{}".includes(ch)) {
      push(tokens, "op", ch);
      i += 1;
      continue;
    }

    push(tokens, "plain", ch);
    i += 1;
  }

  return tokens;
}

export function tryPrettyJson(raw: string): { text: string; isJson: boolean } {
  const trimmed = raw.trim();
  if (!trimmed || (trimmed[0] !== "{" && trimmed[0] !== "[")) {
    return { text: raw, isJson: false };
  }
  try {
    const parsed: unknown = JSON.parse(trimmed);
    return { text: JSON.stringify(parsed, null, 2), isJson: true };
  } catch {
    return { text: raw, isJson: false };
  }
}

export function formatBytes(bytes: number): string {
  if (!Number.isFinite(bytes) || bytes < 0) return "0 B";
  if (bytes < 1024) return `${Math.round(bytes)} B`;
  if (bytes < 1024 * 1024) return `${(bytes / 1024).toFixed(1)} KB`;
  return `${(bytes / (1024 * 1024)).toFixed(2)} MB`;
}

function shellQuote(value: string): string {
  return `'${value.replaceAll("'", "'\\''")}'`;
}

export function buildCurlCommand(opts: {
  url: string;
  method: string;
  headers: Record<string, string>;
  body?: string | null;
}): string {
  const method = opts.method.toUpperCase();
  const parts: string[] = ["curl -i"];
  if (method !== "GET") {
    parts.push(`-X ${shellQuote(method)}`);
  }
  for (const [key, value] of Object.entries(opts.headers)) {
    const name = key.trim();
    if (!name) continue;
    parts.push(`-H ${shellQuote(`${name}: ${value}`)}`);
  }
  if (opts.body && method !== "GET" && method !== "HEAD") {
    parts.push(`--data-raw ${shellQuote(opts.body)}`);
  }
  parts.push(shellQuote(opts.url));
  return parts.join(" \\\n  ");
}
