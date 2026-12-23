"""Research service wiring for the Archivist agent."""

from ..config import Settings
from .cache import ResearchCache
from .errors import ResearchError
from .firecrawl import FirecrawlClient
from .models import FetchedDocument, Paper, SearchResult
from .papers import OpenAlexClient


class ResearchService:
    """Coordinates Firecrawl, OpenAlex, and the local research cache."""

    def __init__(
        self,
        *,
        firecrawl: FirecrawlClient,
        openalex: OpenAlexClient,
        cache: ResearchCache,
    ) -> None:
        self.firecrawl = firecrawl
        self.openalex = openalex
        self.cache = cache

    @classmethod
    def from_settings(cls, settings: Settings) -> "ResearchService":
        allowlist = {
            item.strip().lower().rstrip(".")
            for item in (settings.fetch_allowlist or "").split(",")
            if item.strip()
        }
        return cls(
            firecrawl=FirecrawlClient(
                settings.firecrawl_url,
                api_key=settings.firecrawl_api_key or None,
                timeout=settings.firecrawl_timeout,
                allowlist=allowlist or None,
            ),
            openalex=OpenAlexClient(mailto=settings.openalex_mailto or None),
            cache=ResearchCache(settings.research_cache_path),
        )

    async def search_web(self, query: str, *, limit: int = 5) -> list[SearchResult]:
        query = query.strip()
        if not query:
            raise ResearchError("Web search query is empty.")
        limit = max(1, min(limit, 10))
        key = self.cache.key("firecrawl-search", query.lower(), limit)
        cached = self.cache.get("web-search", key, 900)
        if isinstance(cached, list):
            return [SearchResult.model_validate(item) for item in cached]

        results = await self.firecrawl.search(query, limit=limit)
        self.cache.set(
            "web-search",
            key,
            [result.model_dump(mode="json") for result in results],
            900,
        )
        return results

    async def fetch_page(self, url: str, *, max_chars: int = 20000) -> FetchedDocument:
        max_chars = max(1000, min(max_chars, 50000))
        key = self.cache.key("firecrawl-fetch", url.strip())
        cached = self.cache.get("web-fetch", key, 86400)
        if isinstance(cached, dict):
            return _truncate(FetchedDocument.model_validate(cached), max_chars)

        document = await self.firecrawl.scrape(url, max_chars=200_000)
        self.cache.set(
            "web-fetch",
            key,
            document.model_dump(mode="json"),
            86400,
        )
        return _truncate(document, max_chars)

    async def search_papers(
        self,
        query: str,
        *,
        limit: int = 5,
        year_from: int | None = None,
    ) -> list[Paper]:
        query = query.strip()
        if not query:
            raise ResearchError("Paper search query is empty.")
        limit = max(1, min(limit, 10))
        key = self.cache.key("openalex", query.lower(), limit, year_from or "")
        cached = self.cache.get("papers", key, 86400)
        if isinstance(cached, list):
            return [Paper.model_validate(item) for item in cached]

        papers = await self.openalex.search(query, limit=limit, year_from=year_from)
        self.cache.set(
            "papers",
            key,
            [paper.model_dump(mode="json") for paper in papers],
            86400,
        )
        return papers

    async def healthy(self) -> bool:
        return await self.firecrawl.health()


def _truncate(document: FetchedDocument, max_chars: int) -> FetchedDocument:
    if len(document.markdown) <= max_chars:
        return document
    return document.model_copy(
        update={
            "markdown": document.markdown[:max_chars].rstrip(),
            "truncated": True,
        }
    )
