import asyncio
import json

import httpx
import pytest
from pydantic_ai.messages import ToolReturnPart
from pydantic_ai.models.test import TestModel

from noesis.agents import NoesisDeps
from noesis.agents import archivist as archivist_module
from noesis.progress import LearnerStore
from noesis.research import (
    FetchedDocument,
    Paper,
    ResearchError,
    ResearchService,
    SearchResult,
    format_fetched_document,
    format_papers,
    format_search_results,
)
from noesis.research.cache import ResearchCache
from noesis.research.firecrawl import FirecrawlClient
from noesis.research.papers import OpenAlexClient
from noesis.research.security import validate_public_url


def run(coro):
    return asyncio.run(coro)


def test_validate_public_url_blocks_internal_targets():
    for url in [
        "http://127.0.0.1/",
        "http://10.0.0.1/",
        "http://169.254.169.254/latest/meta-data",
        "http://[::1]/",
        "http://localhost/",
        "http://host.docker.internal/",
        "file:///etc/passwd",
        "http://example.com:8080/",
        "http://user:pass@example.com/",
    ]:
        with pytest.raises(ResearchError):
            run(validate_public_url(url))


def test_validate_public_url_accepts_public_host_and_allowlist():
    async def resolver(host: str) -> list[str]:
        assert host == "docs.example.com"
        return ["93.184.216.34"]

    assert run(
        validate_public_url("https://docs.example.com/guide", resolver=resolver)
    ) == "https://docs.example.com/guide"

    with pytest.raises(ResearchError, match="allowlist"):
        run(
            validate_public_url(
                "https://other.example.net/",
                allowlist={"example.com"},
                resolver=resolver,
            )
        )


def test_firecrawl_search_parses_results():
    def handler(request: httpx.Request) -> httpx.Response:
        assert request.url.path == "/v2/search"
        payload = json.loads(request.content)
        assert payload["query"] == "sqli"
        assert payload["sources"] == ["web"]
        assert payload["highlights"] is False
        return httpx.Response(
            200,
            json={
                "success": True,
                "data": {
                    "web": [
                        {
                            "title": "SQL Injection",
                            "url": "https://example.com/sqli",
                            "description": "A guide.",
                        },
                        {
                            "title": "SQL Injection",
                            "url": "https://example.com/sqli",
                            "description": "Duplicate.",
                        },
                    ]
                },
            },
        )

    client = FirecrawlClient(
        "http://firecrawl:3002",
        api_key="local",
        transport=httpx.MockTransport(handler),
    )
    results = run(client.search("sqli", limit=5))

    assert len(results) == 2
    assert results[0].title == "SQL Injection"
    assert results[0].position == 1


def test_firecrawl_error_is_readable():
    def handler(request: httpx.Request) -> httpx.Response:
        return httpx.Response(500, json={"success": False, "error": "boom"})

    client = FirecrawlClient("http://firecrawl:3002", transport=httpx.MockTransport(handler))
    with pytest.raises(ResearchError, match="boom"):
        run(client.search("x"))


def test_firecrawl_scrape_extracts_and_truncates():
    def handler(request: httpx.Request) -> httpx.Response:
        assert request.url.path == "/v2/scrape"
        return httpx.Response(
            200,
            json={
                "success": True,
                "data": {
                    "markdown": "A" * 50,
                    "metadata": {
                        "title": "Example article",
                        "url": "http://93.184.216.34/article",
                        "statusCode": 200,
                    },
                },
            },
        )

    client = FirecrawlClient(
        "http://firecrawl:3002",
        transport=httpx.MockTransport(handler),
    )
    document = run(client.scrape("http://93.184.216.34/article", max_chars=10))

    assert document.title == "Example article"
    assert document.truncated is True
    assert document.status_code == 200
    assert document.content_hash
    assert document.markdown == "A" * 10
    assert "[content truncated by NoeSIS]" not in document.markdown


def test_firecrawl_rejects_private_url_before_request():
    called = False

    def handler(request: httpx.Request) -> httpx.Response:
        nonlocal called
        called = True
        return httpx.Response(500)

    client = FirecrawlClient(
        "http://firecrawl:3002",
        transport=httpx.MockTransport(handler),
    )
    with pytest.raises(ResearchError):
        run(client.scrape("http://127.0.0.1/"))
    assert called is False


def test_firecrawl_rejects_private_redirect_target():
    def handler(request: httpx.Request) -> httpx.Response:
        return httpx.Response(
            200,
            json={
                "success": True,
                "data": {
                    "markdown": "content",
                    "metadata": {
                        "url": "http://127.0.0.1/internal",
                        "statusCode": 200,
                    },
                },
            },
        )

    client = FirecrawlClient(
        "http://firecrawl:3002",
        transport=httpx.MockTransport(handler),
    )
    with pytest.raises(ResearchError):
        run(client.scrape("http://93.184.216.34/article"))


def test_openalex_parses_papers_and_year_filter():
    def handler(request: httpx.Request) -> httpx.Response:
        assert request.url.host == "api.openalex.org"
        assert request.url.params["search"] == "sql injection"
        assert request.url.params["filter"] == "from_publication_date:2020-01-01"
        return httpx.Response(
            200,
            json={
                "results": [
                    {
                        "id": "https://openalex.org/W1",
                        "doi": "https://doi.org/10.1000/example",
                        "display_name": "A paper",
                        "publication_year": 2021,
                        "authorships": [
                            {"author": {"display_name": "Ada Lovelace"}},
                            {"author": {"display_name": "Alan Turing"}},
                        ],
                        "primary_location": {
                            "source": {"display_name": "USENIX Security"},
                            "landing_page_url": "https://example.org/paper",
                        },
                        "cited_by_count": 12,
                        "abstract_inverted_index": {
                            "Security": [0],
                            "matters.": [1],
                        },
                    }
                ]
            },
        )

    client = OpenAlexClient(transport=httpx.MockTransport(handler))
    papers = run(client.search("sql injection", limit=5, year_from=2020))

    assert len(papers) == 1
    paper = papers[0]
    assert paper.title == "A paper"
    assert paper.authors == ["Ada Lovelace", "Alan Turing"]
    assert paper.year == 2021
    assert paper.venue == "USENIX Security"
    assert paper.doi == "10.1000/example"
    assert paper.abstract == "Security matters."
    assert paper.cited_by_count == 12


def test_cache_roundtrip_and_expiry(tmp_path):
    cache = ResearchCache(tmp_path)
    key = cache.key("query", 3)
    cache.set("search", key, {"ok": True}, ttl_seconds=60)
    assert cache.get("search", key, 60) == {"ok": True}
    assert cache.get("search", key, -1) is None


def test_formatting_helpers():
    search = format_search_results(
        [SearchResult(title="OWASP", url="https://owasp.org", description="Guide")]
    )
    assert "OWASP" in search and "https://owasp.org" in search

    document = FetchedDocument(
        url="https://example.com",
        final_url="https://example.com/final",
        title="Example",
        markdown="# Heading",
        status_code=200,
        retrieved_at="2026-12-05T10:00:00+00:00",
        content_hash="a" * 64,
        truncated=True,
    )
    fetched = format_fetched_document(document)
    assert "UNTRUSTED EXTERNAL CONTENT" in fetched
    assert "# Heading" in fetched
    assert "Final URL" in fetched

    papers = format_papers(
        [
            Paper(
                title="A paper",
                authors=["Ada Lovelace"],
                year=2021,
                venue="USENIX",
                doi="10.1000/example",
                cited_by_count=12,
                abstract="Security matters.",
            )
        ]
    )
    assert "A paper (2021)" in papers
    assert "DOI: 10.1000/example" in papers
    assert "Security matters." in papers


def test_research_service_caches_search(tmp_path):
    calls = 0

    def handler(request: httpx.Request) -> httpx.Response:
        nonlocal calls
        calls += 1
        return httpx.Response(
            200,
            json={"success": True, "data": {"web": [{"title": "T", "url": "https://x.test"}]}},
        )

    service = ResearchService(
        firecrawl=FirecrawlClient(
            "http://firecrawl:3002",
            transport=httpx.MockTransport(handler),
        ),
        openalex=OpenAlexClient(transport=httpx.MockTransport(handler)),
        cache=ResearchCache(tmp_path),
    )
    first = run(service.search_web("x"))
    second = run(service.search_web("x"))
    assert first == second
    assert calls == 1


def test_research_service_truncates_cached_fetch(tmp_path):
    calls = 0

    def handler(request: httpx.Request) -> httpx.Response:
        nonlocal calls
        calls += 1
        return httpx.Response(
            200,
            json={
                "success": True,
                "data": {
                    "markdown": "A" * 5000,
                    "metadata": {
                        "title": "Example",
                        "url": "http://93.184.216.34/article",
                    },
                },
            },
        )

    service = ResearchService(
        firecrawl=FirecrawlClient(
            "http://firecrawl:3002",
            transport=httpx.MockTransport(handler),
        ),
        openalex=OpenAlexClient(transport=httpx.MockTransport(handler)),
        cache=ResearchCache(tmp_path),
    )
    short = run(service.fetch_page("http://93.184.216.34/article", max_chars=1000))
    longer = run(service.fetch_page("http://93.184.216.34/article", max_chars=2000))

    assert short.truncated is True
    assert short.markdown == "A" * 1000
    assert longer.markdown == "A" * 2000
    assert calls == 1


class FakeResearch:
    def __init__(self) -> None:
        self.fetched: list[str] = []

    async def search_web(self, query: str, *, limit: int = 5):
        return [
            SearchResult(
                title="Example result",
                url="https://example.com",
                description=f"query={query}",
            )
        ]

    async def fetch_page(self, url: str, *, max_chars: int = 20000):
        self.fetched.append(url)
        return FetchedDocument(
            url=url,
            final_url=url,
            title="Fetched",
            markdown="# Fetched content",
            status_code=200,
            retrieved_at="2026-12-05T10:00:00+00:00",
            content_hash="b" * 64,
        )

    async def search_papers(self, query: str, *, limit: int = 5, year_from=None):
        return [
            Paper(
                title="A paper",
                authors=["Ada Lovelace"],
                year=2021,
                doi="10.1000/example",
                abstract="Security matters.",
            )
        ]


def test_archivist_prompt_only_mentions_enabled_research_tools():
    prompt = archivist_module.system_prompt({"web_search"})
    assert "Use web_search" in prompt
    assert "Use web_fetch" not in prompt
    assert "Use search_papers" not in prompt


def tool_returns(result):
    return [
        part
        for message in result.all_messages()
        for part in getattr(message, "parts", ())
        if isinstance(part, ToolReturnPart)
    ]


@pytest.mark.parametrize(
    ("tool", "expected"),
    [
        ("web_search", "Example result"),
        ("web_fetch", "UNTRUSTED EXTERNAL CONTENT"),
        ("search_papers", "A paper"),
    ],
)
def test_archivist_research_tools(tmp_path, tool, expected):
    store = LearnerStore(tmp_path / "progress.jsonl")
    agent = archivist_module.build(
        TestModel(custom_output_text="done", call_tools=[tool]),
        enabled={tool},
    )
    deps = NoesisDeps(learner=store, research=FakeResearch())
    result = agent.run_sync("research", deps=deps)
    returns = tool_returns(result)
    assert returns
    assert expected in str(returns[0].content)


def test_archivist_tools_report_missing_service(tmp_path):
    store = LearnerStore(tmp_path / "progress.jsonl")
    agent = archivist_module.build(
        TestModel(custom_output_text="done", call_tools=["web_search"]),
        enabled={"web_search"},
    )
    result = agent.run_sync("research", deps=NoesisDeps(learner=store))
    returns = tool_returns(result)
    assert returns
    envelope = json.loads(returns[0].content)
    assert envelope["status"] == "failed"
    assert envelope["error_code"] == "tool_execution_failed"
