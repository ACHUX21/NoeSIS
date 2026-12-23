"""Client for a locally hosted Firecrawl v2 API."""

import hashlib
from datetime import UTC, datetime
from typing import Any

import httpx

from .errors import ResearchError
from .models import FetchedDocument, SearchResult
from .security import validate_public_url


class FirecrawlClient:
    """Thin async client for Firecrawl /v2/search and /v2/scrape."""

    def __init__(
        self,
        base_url: str,
        *,
        api_key: str | None = None,
        timeout: float = 90.0,
        transport: httpx.AsyncBaseTransport | None = None,
        allowlist: set[str] | None = None,
    ) -> None:
        self.base_url = base_url.rstrip("/")
        self.api_key = api_key
        self.timeout = timeout
        self._transport = transport
        self._allowlist = allowlist

    def _headers(self) -> dict[str, str]:
        headers = {"Content-Type": "application/json"}
        if self.api_key:
            headers["Authorization"] = f"Bearer {self.api_key}"
        return headers

    def _timeout_ms(self) -> int:
        return max(1000, min(int(self.timeout * 1000), 300000))

    async def _post(self, path: str, payload: dict[str, Any]) -> dict[str, Any]:
        url = f"{self.base_url}{path}"
        try:
            async with httpx.AsyncClient(
                transport=self._transport,
                timeout=self.timeout,
                follow_redirects=True,
            ) as client:
                response = await client.post(url, json=payload, headers=self._headers())
        except httpx.HTTPError as exc:
            raise ResearchError(
                f"Firecrawl is not reachable at {self.base_url}. "
                "Start the local stack with infra/firecrawl/scripts/up.sh."
            ) from exc

        try:
            data = response.json()
        except ValueError as exc:
            raise ResearchError(
                f"Firecrawl returned HTTP {response.status_code} with invalid JSON."
            ) from exc

        if not isinstance(data, dict):
            raise ResearchError("Firecrawl returned an unexpected response.")
        if response.status_code >= 400 or data.get("success") is False:
            detail = data.get("error") or data.get("details") or response.reason_phrase
            raise ResearchError(f"Firecrawl error: {detail}")
        return data

    async def search(self, query: str, *, limit: int = 5) -> list[SearchResult]:
        query = query.strip()
        if not query:
            raise ResearchError("Web search query is empty.")
        data = await self._post(
            "/v2/search",
            {
                "query": query[:500],
                "limit": max(1, min(limit, 20)),
                "sources": ["web"],
                "highlights": False,
                "ignoreInvalidURLs": True,
                "timeout": self._timeout_ms(),
            },
        )
        body = data.get("data") or {}
        if isinstance(body, list):
            items = body
        elif isinstance(body, dict):
            items = body.get("web") or []
        else:
            items = []

        results: list[SearchResult] = []
        for index, item in enumerate(items, start=1):
            if not isinstance(item, dict):
                continue
            title = str(item.get("title") or "").strip()
            url = str(item.get("url") or "").strip()
            if not title or not url:
                continue
            description = str(
                item.get("description") or item.get("snippet") or ""
            ).strip()
            results.append(
                SearchResult(
                    title=title,
                    url=url,
                    description=description,
                    position=index,
                )
            )
        return results[:limit]

    async def scrape(self, url: str, *, max_chars: int = 20000) -> FetchedDocument:
        safe_url = await validate_public_url(url, allowlist=self._allowlist)
        data = await self._post(
            "/v2/scrape",
            {
                "url": safe_url,
                "formats": ["markdown"],
                "onlyMainContent": True,
                "removeBase64Images": True,
                "blockAds": True,
                "maxAge": 86400000,
                "storeInCache": True,
                "timeout": self._timeout_ms(),
            },
        )
        page = data.get("data") or {}
        if not isinstance(page, dict):
            raise ResearchError("Firecrawl returned no page data.")

        markdown = page.get("markdown")
        if not isinstance(markdown, str) or not markdown.strip():
            markdown = page.get("content")
        if not isinstance(markdown, str) or not markdown.strip():
            raise ResearchError("Firecrawl could not extract readable content.")

        metadata = page.get("metadata") or {}
        if not isinstance(metadata, dict):
            metadata = {}
        final_url = (
            metadata.get("url")
            or metadata.get("sourceURL")
            or safe_url
        )
        if isinstance(final_url, str) and final_url:
            await validate_public_url(final_url, allowlist=self._allowlist)
        else:
            final_url = safe_url

        full_markdown = markdown.strip()
        content_hash = hashlib.sha256(full_markdown.encode("utf-8")).hexdigest()
        truncated = len(full_markdown) > max_chars
        if truncated:
            full_markdown = full_markdown[:max_chars].rstrip()

        status_code = metadata.get("statusCode")
        if not isinstance(status_code, int):
            status_code = None

        return FetchedDocument(
            url=safe_url,
            final_url=str(final_url),
            title=str(metadata.get("title") or "").strip() or None,
            markdown=full_markdown,
            status_code=status_code,
            retrieved_at=datetime.now(UTC).isoformat(timespec="seconds"),
            content_hash=content_hash,
            truncated=truncated,
        )

    async def health(self) -> bool:
        try:
            async with httpx.AsyncClient(
                transport=self._transport,
                timeout=min(self.timeout, 10.0),
            ) as client:
                response = await client.get(
                    f"{self.base_url}/v0/health/readiness",
                    headers=self._headers(),
                )
            return response.status_code == 200
        except httpx.HTTPError:
            return False
