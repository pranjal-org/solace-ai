import httpx
import pytest

from web_mcp import reader


@pytest.mark.parametrize(
    "bad_url",
    [
        "ftp://example.com/file",
        "file:///etc/passwd",
        "http://localhost:8000/api/health",
        "http://sub.localhost/secret",
        "http://printer.local/status",
        "http://127.0.0.1:5432/",
        "http://10.0.0.5/internal",
        "http://192.168.1.1/admin",
        "http://169.254.169.254/latest/meta-data/",
        "http://[::1]:8000/",
        "not-a-url",
    ],
)
async def test_validate_public_url_blocks_non_public_targets(bad_url: str) -> None:
    with pytest.raises(ValueError):
        await reader.validate_public_url(bad_url, resolve_dns=False)


async def test_fetch_webpage_extracts_html_markdown() -> None:
    html = """
    <html>
      <head><title>Sample Article</title></head>
      <body>
        <nav>Skip me navigation</nav>
        <article>
          <h1>Sample Article</h1>
          <p>This is a clean main paragraph explaining how MCP servers work in practice.</p>
          <p>It contains enough text for trafilatura to extract cleanly without boilerplate.</p>
        </article>
      </body>
    </html>
    """

    def handler(request: httpx.Request) -> httpx.Response:
        return httpx.Response(
            200,
            headers={"content-type": "text/html; charset=utf-8"},
            text=html,
        )

    async with httpx.AsyncClient(transport=httpx.MockTransport(handler)) as client:
        output = await reader.fetch_webpage_markdown(
            "https://example.com/article",
            client=client,
            resolve_dns=False,
        )

    assert "Source: https://example.com/article" in output
    assert "clean main paragraph" in output


async def test_fetch_webpage_blocks_redirect_to_private_host() -> None:
    def handler(request: httpx.Request) -> httpx.Response:
        return httpx.Response(
            302,
            headers={"location": "http://127.0.0.1:8000/api/config"},
        )

    async with httpx.AsyncClient(transport=httpx.MockTransport(handler)) as client:
        with pytest.raises(ValueError, match="Blocked non-public IP"):
            await reader.fetch_webpage_markdown(
                "https://example.com/redirect",
                client=client,
                resolve_dns=False,
            )


async def test_fetch_webpage_rejects_binary_and_truncates_plain_text() -> None:
    def binary_handler(request: httpx.Request) -> httpx.Response:
        return httpx.Response(
            200,
            headers={"content-type": "application/pdf"},
            content=b"%PDF-1.7",
        )

    async with httpx.AsyncClient(transport=httpx.MockTransport(binary_handler)) as client:
        with pytest.raises(ValueError, match="Unsupported content type"):
            await reader.fetch_webpage_markdown(
                "https://example.com/doc.pdf",
                client=client,
                resolve_dns=False,
            )

    def plain_handler(request: httpx.Request) -> httpx.Response:
        return httpx.Response(
            200,
            headers={"content-type": "text/plain"},
            text="A" * (reader.MAX_CHARS + 500),
        )

    async with httpx.AsyncClient(transport=httpx.MockTransport(plain_handler)) as client:
        output = await reader.fetch_webpage_markdown(
            "https://example.com/note.txt",
            client=client,
            resolve_dns=False,
        )

    assert output.endswith("chars omitted]")
    assert len(output) < reader.MAX_CHARS + 100
