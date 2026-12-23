"""Structured results returned by the research tools."""

from pydantic import BaseModel, Field


class SearchResult(BaseModel):
    """One web search result from Firecrawl."""

    title: str
    url: str
    description: str = ""
    position: int | None = None


class FetchedDocument(BaseModel):
    """Readable page content returned by Firecrawl /scrape."""

    url: str
    final_url: str | None = None
    title: str | None = None
    markdown: str
    status_code: int | None = None
    retrieved_at: str
    content_hash: str
    truncated: bool = False


class Paper(BaseModel):
    """One academic result from OpenAlex."""

    title: str
    authors: list[str] = Field(default_factory=list)
    year: int | None = None
    venue: str | None = None
    doi: str | None = None
    url: str | None = None
    cited_by_count: int | None = None
    abstract: str = ""
