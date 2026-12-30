import asyncio
from typing import Literal

from ddgs import DDGS

SearchTopic = Literal["general", "news"]
MIN_RESULTS = 1
MAX_RESULTS = 5


def _run_ddgs_search(
    query: str,
    max_results: int,
    topic: SearchTopic,
) -> list[dict[str, str]]:
    """Run a synchronous DuckDuckGo search via ``ddgs``."""
    with DDGS() as ddgs:
        if topic == "news":
            raw = list(ddgs.news(query, max_results=max_results))
        else:
            raw = list(ddgs.text(query, max_results=max_results))
    return [item for item in raw if isinstance(item, dict)]


def _is_usable_url(url: str) -> bool:
    """Keep only direct http(s) result URLs (drop relative redirects and ads)."""
    lowered = url.lower()
    if not lowered.startswith(("http://", "https://")):
        return False
    return "bing.com/aclick" not in lowered and "doubleclick.net" not in lowered


def format_search_results(
    query: str,
    results: list[dict[str, str]],
    *,
    topic: SearchTopic = "general",
) -> str:
    """Format raw DuckDuckGo search hits into concise, citable Markdown."""
    usable = [
        item
        for item in results
        if _is_usable_url((item.get("href") or item.get("url") or "").strip())
    ]
    if not usable:
        return f'No {topic} search results found for: "{query}"'

    lines = [f'Search results for: "{query}"', ""]
    for index, item in enumerate(usable, start=1):
        title = (item.get("title") or "Untitled").strip()
        url = (item.get("href") or item.get("url") or "").strip()
        snippet = (item.get("body") or item.get("snippet") or "").strip()
        date = (item.get("date") or "").strip()
        source = (item.get("source") or "").strip()

        lines.append(f"{index}. **{title}**")
        if url:
            lines.append(f"   URL: {url}")
        meta_parts = [part for part in (source, date) if part]
        if meta_parts:
            lines.append(f"   Source: {' · '.join(meta_parts)}")
        if snippet:
            lines.append(f"   {snippet}")
        lines.append("")

    return "\n".join(lines).rstrip()


async def search_web(
    query: str,
    max_results: int = 5,
    topic: SearchTopic = "general",
) -> str:
    """Search the web via DuckDuckGo and return formatted Markdown results.

    Raises:
        ValueError: If ``query`` is empty or ``topic`` is unsupported.
        RuntimeError: If the upstream search request fails.
    """
    cleaned = query.strip()
    if not cleaned:
        raise ValueError("Search query cannot be empty.")
    if topic not in ("general", "news"):
        raise ValueError(f"Unsupported topic '{topic}'. Expected 'general' or 'news'.")

    clamped = max(MIN_RESULTS, min(max_results, MAX_RESULTS))
    last_exc: Exception | None = None
    for attempt in range(2):
        try:
            results = await asyncio.to_thread(_run_ddgs_search, cleaned, clamped, topic)
            return format_search_results(cleaned, results, topic=topic)
        except Exception as exc:
            last_exc = exc
            if attempt == 0:
                await asyncio.sleep(0.5)

    return f'Search failed for "{cleaned}": {last_exc}. Please retry or rephrase the query.'
