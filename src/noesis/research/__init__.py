"""Local-first research tools for the Archivist agent."""

from .errors import ResearchError
from .formatting import format_fetched_document, format_papers, format_search_results
from .models import FetchedDocument, Paper, SearchResult
from .service import ResearchService

__all__ = [
    "FetchedDocument",
    "Paper",
    "ResearchError",
    "ResearchService",
    "SearchResult",
    "format_fetched_document",
    "format_papers",
    "format_search_results",
]
