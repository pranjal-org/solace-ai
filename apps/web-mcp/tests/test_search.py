from unittest.mock import patch

import pytest

from web_mcp import search


def test_format_search_results_general_and_empty() -> None:
    assert "No general search results found" in search.format_search_results("xyz", [])

    formatted = search.format_search_results(
        "python mcp",
        [
            {
                "title": "MCP Docs",
                "href": "https://modelcontextprotocol.io",
                "body": "Model Context Protocol documentation.",
            },
            {
                "title": "News Item",
                "url": "https://example.com/news",
                "source": "Example",
                "date": "2026-12-28",
                "body": "Summary snippet.",
            },
        ],
    )
    assert 'Search results for: "python mcp"' in formatted
    assert "1. **MCP Docs**" in formatted
    assert "URL: https://modelcontextprotocol.io" in formatted
    assert "Source: Example · 2026-12-28" in formatted


async def test_search_web_clamps_max_results_and_supports_news() -> None:
    captured: dict[str, object] = {}

    def _fake_ddgs(query: str, max_results: int, topic: str) -> list[dict[str, str]]:
        captured.update(query=query, max_results=max_results, topic=topic)
        return [
            {
                "title": "Result",
                "url": "https://example.com",
                "body": "Snippet text",
            }
        ]

    with patch.object(search, "_run_ddgs_search", side_effect=_fake_ddgs):
        output = await search.search_web("  ai news  ", max_results=99, topic="news")

    assert captured == {"query": "ai news", "max_results": 5, "topic": "news"}
    assert "1. **Result**" in output

    with patch.object(search, "_run_ddgs_search", side_effect=_fake_ddgs):
        await search.search_web("ai", max_results=0, topic="general")

    assert captured == {"query": "ai", "max_results": 1, "topic": "general"}


async def test_search_web_validation_and_error_wrapping() -> None:
    with pytest.raises(ValueError, match="empty"):
        await search.search_web("   ")

    with pytest.raises(ValueError, match="Unsupported topic"):
        await search.search_web("test", topic="videos")  # type: ignore[arg-type]

    with patch.object(search, "_run_ddgs_search", side_effect=OSError("rate limited")):
        err_msg = await search.search_web("test")
        assert "Search failed" in err_msg
        assert "rate limited" in err_msg
