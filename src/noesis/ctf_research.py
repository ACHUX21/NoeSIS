"""Public writeup discovery and conservative challenge-value signals.

Writeup text is untrusted and may contain solutions. It is returned only to the
researching agent for evaluation, never embedded in learner cards or ordinary
hints. The displayed assessment is explicitly heuristic, not expert review.
"""

import asyncio
import html
import json
import re
import time
from concurrent.futures import ThreadPoolExecutor
from difflib import SequenceMatcher
from html.parser import HTMLParser
from urllib.parse import quote, urljoin

import httpx

from .archive import assess_source_requirement
from .research.errors import ResearchError
from .research.security import validate_public_url

TAGS = ("xss", "sqli", "ssrf", "ssti", "csrf", "idor", "xxe", "jwt", "rce", "deserialization")
TECHNIQUES = (
    "dom", "csp", "sanitizer", "mutation", "cookie", "bot", "iframe", "postmessage",
    "redirect", "parser", "encoding", "filter", "bypass", "session", "token", "cors",
    "prototype", "template", "deserialization", "traversal", "upload", "race",
)


def topic_for(query):
    words = set(re.findall(r"[a-z0-9]+", query.casefold()))
    return next((tag for tag in TAGS if tag in words), "web")


def _normalized(value):
    return re.sub(r"[^a-z0-9]+", "", value.casefold())


def _similarity(left, right):
    a, b = _normalized(left), _normalized(right)
    if not a or not b:
        return 0.0
    if a == b:
        return 1.0
    if a in b or b in a:
        return 0.9
    return SequenceMatcher(None, a, b).ratio()


class _Text(HTMLParser):
    def __init__(self):
        super().__init__()
        self.parts = []
        self.skip = 0
        self.code = 0

    def handle_starttag(self, tag, attrs):
        if tag in {"script", "style", "svg", "nav", "header", "footer", "form"}:
            self.skip += 1
        if tag in {"pre", "code"}:
            self.code += 1
        if tag in {"p", "br", "li", "h1", "h2", "h3", "h4", "tr"}:
            self.parts.append("\n")

    def handle_endtag(self, tag):
        if tag in {"script", "style", "svg", "nav", "header", "footer", "form"}:
            self.skip = max(0, self.skip - 1)
        if tag in {"p", "li", "h1", "h2", "h3", "h4"}:
            self.parts.append("\n")

    def handle_data(self, data):
        if not self.skip:
            self.parts.append(data)


def page_text(markup):
    parser = _Text()
    try:
        parser.feed(markup)
    except Exception:
        return "", 0
    text = html.unescape(" ".join(parser.parts))
    text = re.sub(r"[ \t\r\f\v]+", " ", text)
    return re.sub(r"\n\s*\n+", "\n", text).strip(), parser.code


class CtfResearch:
    def __init__(self):
        self._cache = {}

    @staticmethod
    def _get_sync(url):
        # Public research only; redirects are revalidated, not followed blindly.
        async def fetch():
            current = url
            async with httpx.AsyncClient(timeout=20, follow_redirects=False, trust_env=False) as client:
                for _ in range(4):
                    await validate_public_url(current)
                    response = await client.get(current, headers={"User-Agent": "NoeSIS/0.1 educational research"})
                    if response.status_code in {301, 302, 303, 307, 308}:
                        current = urljoin(current, response.headers["location"])
                        continue
                    response.raise_for_status()
                    if len(response.content) > 800_000:
                        raise ResearchError("Research page is too large.")
                    return response.text
            raise ResearchError("Too many research redirects.")
        return asyncio.run(fetch())

    def _writeup_rows(self, topic):
        cached = self._cache.get(topic)
        if cached and time.monotonic() - cached[0] < 1800:
            return cached[1]
        url = "https://ctftime.org/writeups?hidden-tags=" + quote(topic)
        try:
            markup = self._get_sync(url)
            rows = []
            pattern = re.compile(
                r'<tr>\s*<td><a href="(/event/\d+)">(.*?)</a></td>\s*'
                r'<td><a href="(/task/\d+)">(.*?)</a></td>\s*<td>(.*?)</td>\s*'
                r'<td>.*?</td>\s*<td><a href="(/writeup/\d+)"', re.S,
            )
            for match in pattern.finditer(markup):
                tags = [html.unescape(re.sub("<.*?>", "", tag)).strip()
                        for tag in re.findall(r'label-info">(.*?)<', match.group(5))]
                rows.append({
                    "event": html.unescape(re.sub("<.*?>", "", match.group(2))).strip(),
                    "event_url": "https://ctftime.org" + match.group(1),
                    "task": html.unescape(re.sub("<.*?>", "", match.group(4))).strip(),
                    "tags": tags,
                    "url": "https://ctftime.org" + match.group(6),
                    "task_url": "https://ctftime.org" + match.group(3),
                })
            self._cache[topic] = (time.monotonic(), rows)
            return rows
        except (ResearchError, OSError, ValueError, httpx.HTTPError):
            return []

    @staticmethod
    def _match(entry, row):
        path = entry["path"].split("/")
        event = path[1] if len(path) > 1 else ""
        year = next((part for part in path if re.fullmatch(r"20\d{2}", part)), "")
        titles = {entry["title"], path[-1], path[-1].replace("_", " ")}
        events = {event, f"{event} {year}"}
        title_score = max(_similarity(title, row["task"]) for title in titles)
        event_score = max(_similarity(name, row["event"]) for name in events)
        tag_score = 1.0 if entry.get("topic") in row["tags"] else 0.0
        return 0.5 * title_score + 0.4 * event_score + 0.1 * tag_score, title_score, event_score

    def _read_writeup(self, row):
        try:
            landing = self._get_sync(row["url"])
            marker = landing.find('id="id_description"')
            segment = landing[marker:] if marker >= 0 else landing
            for end_marker in ("Comments", "<footer", "comment-form"):
                end = segment.find(end_marker)
                if end >= 0:
                    segment = segment[:end]
            embedded_text, embedded_code = page_text(segment)
            original = None
            if embedded_text.startswith("http") or len(embedded_text.split()) < 80:
                original = re.search(r'href="([^"]+)"', segment, re.I)
                if not original:
                    original = re.search(r'\[Original Writeup\]\((https?[^)]+)\)', landing, re.I)
            source_url = row["url"]
            text, code = embedded_text, embedded_code
            if original:
                candidate = html.unescape(original.group(1)).strip()
                candidate = re.sub(r"\\u([0-9a-fA-F]{4})", lambda m: chr(int(m.group(1), 16)), candidate)
                if candidate.startswith("http"):
                    source_url = candidate
                    try:
                        text, code = page_text(self._get_sync(source_url))
                    except (ResearchError, OSError, ValueError, httpx.HTTPError):
                        text, code = embedded_text, embedded_code
            # Only enough context for value assessment; never persist this body.
            return source_url, text[:20000], len(text.split()), code
        except (ResearchError, OSError, ValueError, httpx.HTTPError):
            return row["url"], "", 0, 0

    @staticmethod
    def _assessment(entry, row, url, text, words, code):
        topic = entry.get("topic", "web")
        haystack = " ".join([entry.get("title", ""), entry.get("description", ""),
                             " ".join(row["tags"] if row else []), text[:5000]]).casefold()
        topic_match = topic == "web" or topic in haystack
        techniques = sorted({term for term in TECHNIQUES if term in haystack})
        year = entry.get("year") or 0
        recent = year >= 2025
        meaningful = words >= 550 and (len(techniques) >= 2 or code >= 2)
        very_short = 0 < words < 250
        verdict = ("strong" if topic_match and recent and meaningful
                   else "worth_a_look" if topic_match and (recent or meaningful)
                   else "unclear")
        reasons = []
        if year:
            reasons.append(f"{year} archive entry")
        if topic_match:
            depth = f" ({len(techniques)} technique signals)" if techniques else ""
            reasons.append(f"Matches {topic.upper()} topic metadata{depth}")
        if row and words:
            reasons.append(f"Read a public writeup: {words:,} words, {code} code/preformatted sections")
            if meaningful:
                reasons.append("The writeup shows multiple technical steps rather than a one-line dummy")
            elif very_short:
                reasons.append("Short writeup—inspect it before investing time")
        elif row:
            reasons.append("A writeup exists, but its full text could not be read")
        else:
            reasons.append("No matching public writeup found; assess it as new/unproven")
        if very_short or not topic_match:
            verdict = "unclear"
        return {
            "verdict": verdict, "educational_value": {
                "strong": "promising", "worth_a_look": "worth a look", "unclear": "needs your judgment",
            }[verdict],
            "reasons": reasons, "topic_match": topic_match, "recent": recent,
            "writeup_reviewed": bool(row and words),
            "writeup": {"url": url, "title": row["task"], "event": row["event"],
                        "tags": row["tags"], "word_count": words, "code_sections": code} if row else None,
            "caution": "Heuristic assessment from public metadata/writeups, not expert review or a working-lab check.",
        }

    def enrich(self, topic, entries, *, read_limit=3):
        """Attach public value metadata; raw writeup text is separate and ephemeral."""
        rows = self._writeup_rows(topic)
        contexts = {}
        ranked = []
        for index, entry in enumerate(entries):
            candidate = max(rows, key=lambda row: self._match(entry, row)[0], default=None)
            if candidate is not None:
                score, title_score, event_score = self._match(entry, candidate)
                if score < 0.7 or title_score < 0.6 or event_score < 0.55:
                    candidate = None
                else:
                    score = round(score, 2)
            else:
                score = 0
            row = candidate
            entry["topic"] = topic
            if row:
                entry["writeup_match_score"] = round(score, 2)
            ranked.append((row is not None, index, row))
        # Read a bounded number, prioritizing actual matches. This prevents a
        # slow or adversarial site from turning discovery into a crawl.
        read = [item for item in ranked if item[0]][:read_limit]
        texts = {}
        if read:
            with ThreadPoolExecutor(max_workers=min(3, len(read))) as pool:
                futures = {index: pool.submit(self._read_writeup, row) for _, index, row in read}
                for index, future in futures.items():
                    texts[index] = future.result()
        for index, entry in enumerate(entries):
            row = ranked[index][2]
            if row:
                url, text, words, code = texts.get(index, (row["url"], "", 0, 0))
                source_req = assess_source_requirement(
                    entry.get("source_files", []),
                    description=entry.get("description", ""),
                    writeup_text=text[:5000],
                )
                entry["source_requirement"] = source_req
                entry["assessment"] = self._assessment(entry, row, url, text, words, code)
                if source_req["basis"] == "writeup_signal":
                    entry["assessment"]["reasons"].append(str(source_req["reason"]))
                if text:
                    contexts[entry.get("id", str(index))] = {
                        "writeup_url": url,
                        "untrusted_writeup_excerpt": text[:12000],
                        "instruction": "Assess educational value only. Do not reveal flags, payloads or solve steps.",
                    }
            else:
                if "source_requirement" not in entry:
                    entry["source_requirement"] = assess_source_requirement(
                        entry.get("source_files", []),
                        description=entry.get("description", ""),
                    )
                entry["assessment"] = self._assessment(entry, None, "", "", 0, 0)
        return entries, contexts