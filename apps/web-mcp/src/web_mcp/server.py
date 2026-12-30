import argparse
from typing import Literal

from mcp.server import MCPServer

from web_mcp.reader import fetch_webpage_markdown
from web_mcp.search import search_web


def create_server() -> MCPServer:
    """Create and configure the Web Search + Reader ``MCPServer`` instance."""
    mcp = MCPServer(
        name="web-mcp",
        title="Web Search & Reader",
        instructions=(
            "Use web_search to discover relevant pages and current information, "
            "then call read_webpage on promising URLs to inspect full content."
        ),
    )

    @mcp.tool()
    async def web_search(
        query: str,
        max_results: int = 5,
        topic: Literal["general", "news"] = "general",
    ) -> str:
        """Search the web via DuckDuckGo and return titled results with URLs and snippets.

        Args:
            query: Search query string.
            max_results: Number of results to return (clamped to 1–5).
            topic: ``"general"`` for web pages or ``"news"`` for recent articles.
        """
        return await search_web(query, max_results=max_results, topic=topic)

    @mcp.tool()
    async def read_webpage(url: str) -> str:
        """Fetch a public webpage and extract clean readable Markdown content.

        Output is strictly capped at 40,000 characters.

        Args:
            url: Public ``http://`` or ``https://`` URL to fetch.
        """
        try:
            return await fetch_webpage_markdown(url)
        except (ValueError, RuntimeError) as exc:
            return f"Could not read webpage ({url}): {exc}"

    return mcp


def main() -> None:
    """Run the Web Search + Reader MCP server over Streamable HTTP."""
    parser = argparse.ArgumentParser(
        description="Web Search & Reader MCP server (Streamable HTTP)"
    )
    parser.add_argument("--host", default="127.0.0.1", help="Bind host (default: 127.0.0.1)")
    parser.add_argument("--port", type=int, default=8100, help="Bind port (default: 8100)")
    args = parser.parse_args()

    mcp = create_server()
    mcp.run(transport="streamable-http", host=args.host, port=args.port)


if __name__ == "__main__":
    main()
