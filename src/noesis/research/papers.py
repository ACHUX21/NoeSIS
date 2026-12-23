"""OpenAlex client for academic cybersecurity research."""

from typing import Any

import httpx

from .errors import ResearchError
from .models import Paper


def _abstract(inverted: Any) -> str:
    if not isinstance(inverted, dict):
        return ""
    positions: dict[int, str] = {}
    for word, indexes in inverted.items():
        if not isinstance(word, str) or not isinstance(indexes, list):
            continue
        for index in indexes:
            if isinstance(index, int) and index >= 0:
                positions[index] = word
    return " ".join(positions[index] for index in sorted(positions))


class OpenAlexClient:
    """Search OpenAlex works without requiring an API key."""

    def __init__(
        self,
        *,
        mailto: str | None = None,
        timeout: float = 30.0,
        transport: httpx.AsyncBaseTransport | None = None,
    ) -> None:
        self.mailto = mailto
        self.timeout = timeout
        self._transport = transport

    async def search(
        self,
        query: str,
        *,
        limit: int = 5,
        year_from: int | None = None,
    ) -> list[Paper]:
        query = query.strip()
        if not query:
            raise ResearchError("Paper search query is empty.")

        params: dict[str, Any] = {
            "search": query,
            "per-page": max(1, min(limit, 20)),
            "select": (
                "id,doi,display_name,publication_year,authorships,"
                "primary_location,cited_by_count,"
                "abstract_inverted_index"
            ),
        }
        if year_from:
            params["filter"] = f"from_publication_date:{int(year_from)}-01-01"
        if self.mailto:
            params["mailto"] = self.mailto

        headers = {"User-Agent": "NoeSIS/0.1 research"}
        if self.mailto:
            headers["User-Agent"] = f"NoeSIS/0.1 (mailto:{self.mailto})"

        try:
            async with httpx.AsyncClient(
                transport=self._transport,
                timeout=self.timeout,
            ) as client:
                response = await client.get(
                    "https://api.openalex.org/works",
                    params=params,
                    headers=headers,
                )
        except httpx.HTTPError as exc:
            raise ResearchError(f"Could not reach OpenAlex: {exc}") from exc

        if response.status_code >= 400:
            raise ResearchError(
                f"OpenAlex returned HTTP {response.status_code}."
            )
        try:
            data = response.json()
        except ValueError as exc:
            raise ResearchError("OpenAlex returned invalid JSON.") from exc

        items = data.get("results") if isinstance(data, dict) else None
        if not isinstance(items, list):
            return []

        papers: list[Paper] = []
        seen: set[str] = set()
        for item in items:
            if not isinstance(item, dict):
                continue
            title = str(item.get("display_name") or "").strip()
            if not title:
                continue
            doi = item.get("doi")
            if isinstance(doi, str):
                doi = doi.removeprefix("https://doi.org/").strip() or None
            else:
                doi = None

            dedupe = (doi or title).lower()
            if dedupe in seen:
                continue
            seen.add(dedupe)

            authors: list[str] = []
            for authorship in item.get("authorships") or []:
                if not isinstance(authorship, dict):
                    continue
                author = authorship.get("author")
                name = author.get("display_name") if isinstance(author, dict) else None
                if isinstance(name, str) and name.strip():
                    authors.append(name.strip())

            primary = item.get("primary_location") or {}
            source = primary.get("source") if isinstance(primary, dict) else None
            host = item.get("host_venue") or {}
            venue = None
            if isinstance(source, dict):
                venue = source.get("display_name")
            if not venue and isinstance(host, dict):
                venue = host.get("display_name")

            url = None
            if isinstance(primary, dict):
                url = primary.get("landing_page_url")
            if not url and doi:
                url = f"https://doi.org/{doi}"
            if not url and item.get("id"):
                url = str(item["id"])

            year = item.get("publication_year")
            citations = item.get("cited_by_count")

            papers.append(
                Paper(
                    title=title,
                    authors=authors,
                    year=year if isinstance(year, int) else None,
                    venue=str(venue).strip() if isinstance(venue, str) and venue.strip() else None,
                    doi=doi,
                    url=str(url) if url else None,
                    cited_by_count=citations if isinstance(citations, int) else None,
                    abstract=_abstract(item.get("abstract_inverted_index")),
                )
            )
            if len(papers) >= limit:
                break

        return papers
