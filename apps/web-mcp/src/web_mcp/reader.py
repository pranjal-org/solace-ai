import asyncio
import ipaddress
import socket
from urllib.parse import urljoin, urlparse

import httpx
import trafilatura

MAX_CHARS = 40_000
MAX_BODY_BYTES = 2 * 1024 * 1024  # 2 MiB raw download cap before HTML extraction
MAX_REDIRECTS = 3
FETCH_TIMEOUT_SECONDS = 15.0
USER_AGENT = "solace-ai-web-mcp/0.1 (+https://github.com/pranjal-org/solace-ai)"

_BLOCKED_HOSTNAMES = {"localhost", "localhost.localdomain"}
_ALLOWED_CONTENT_TYPES = {"text/html", "application/xhtml+xml", "text/plain"}
_REDIRECT_STATUSES = {301, 302, 303, 307, 308}


def _check_ip_allowed(ip: ipaddress.IPv4Address | ipaddress.IPv6Address) -> None:
    """Reject loopback, private, link-local, multicast, or reserved IPs."""
    if (
        ip.is_private
        or ip.is_loopback
        or ip.is_link_local
        or ip.is_multicast
        or ip.is_reserved
        or ip.is_unspecified
    ):
        raise ValueError(f"Blocked non-public IP address: {ip}")


def _resolve_hostname_ips(hostname: str) -> list[ipaddress.IPv4Address | ipaddress.IPv6Address]:
    """Resolve ``hostname`` via DNS and return parsed IP addresses."""
    infos = socket.getaddrinfo(hostname, None, type=socket.SOCK_STREAM)
    ips: list[ipaddress.IPv4Address | ipaddress.IPv6Address] = []
    for info in infos:
        addr = info[4][0]
        if isinstance(addr, str):
            ips.append(ipaddress.ip_address(addr.split("%", 1)[0]))
    return ips


async def validate_public_url(url: str, *, resolve_dns: bool = True) -> str:
    """Validate that ``url`` is an ``http(s)`` URL targeting a public host.

    Raises:
        ValueError: If the scheme is invalid or the host is local/private/unresolvable.
    """
    cleaned = url.strip()
    parsed = urlparse(cleaned)
    if parsed.scheme not in ("http", "https") or not parsed.hostname:
        raise ValueError("URL must be a valid http:// or https:// URL.")

    hostname = parsed.hostname.lower().rstrip(".")
    if hostname in _BLOCKED_HOSTNAMES or hostname.endswith((".localhost", ".local")):
        raise ValueError(f"Blocked local hostname: {hostname}")

    try:
        ip = ipaddress.ip_address(hostname)
    except ValueError:
        ip = None

    if ip is not None:
        _check_ip_allowed(ip)
        return cleaned

    if resolve_dns:
        try:
            resolved_ips = await asyncio.to_thread(_resolve_hostname_ips, hostname)
        except socket.gaierror as exc:
            raise ValueError(f"Could not resolve hostname '{hostname}': {exc}") from exc
        if not resolved_ips:
            raise ValueError(f"Hostname '{hostname}' did not resolve to any IP address.")
        for resolved in resolved_ips:
            _check_ip_allowed(resolved)

    return cleaned


def _truncate_text(text: str, max_chars: int) -> str:
    """Truncate text cleanly while reporting how many characters were omitted."""
    if len(text) <= max_chars:
        return text
    omitted = len(text) - max_chars
    return f"{text[:max_chars]}\n\n[truncated — {omitted} chars omitted]"


def extract_readable_markdown(html: str, url: str) -> str:
    """Extract main article content from HTML as clean Markdown using trafilatura."""
    extracted = trafilatura.extract(
        html,
        url=url,
        output_format="markdown",
        include_links=True,
        include_formatting=True,
        include_tables=True,
    )
    if not extracted or not extracted.strip():
        return ""
    metadata = trafilatura.extract_metadata(html)
    title = (metadata.title or "").strip() if metadata is not None else ""
    header = f"# {title}\n\nSource: {url}\n\n" if title else f"Source: {url}\n\n"
    return f"{header}{extracted.strip()}"


async def _read_bounded_body(response: httpx.Response) -> tuple[bytes, bool]:
    """Read up to ``MAX_BODY_BYTES`` from a streaming HTTP response."""
    chunks: list[bytes] = []
    total = 0
    truncated = False
    async for chunk in response.aiter_bytes():
        remaining = MAX_BODY_BYTES - total
        if remaining <= 0:
            truncated = True
            break
        if len(chunk) > remaining:
            chunks.append(chunk[:remaining])
            total += remaining
            truncated = True
            break
        chunks.append(chunk)
        total += len(chunk)
    return b"".join(chunks), truncated


async def fetch_webpage_markdown(
    url: str,
    *,
    client: httpx.AsyncClient | None = None,
    resolve_dns: bool = True,
) -> str:
    """Fetch a public webpage safely and return clean extracted Markdown (capped at MAX_CHARS)."""
    current_url = await validate_public_url(url, resolve_dns=resolve_dns)

    owns_client = client is None
    http_client = client or httpx.AsyncClient(
        timeout=FETCH_TIMEOUT_SECONDS,
        headers={"User-Agent": USER_AGENT},
        follow_redirects=False,
    )
    try:
        for hop in range(MAX_REDIRECTS + 1):
            async with http_client.stream("GET", current_url) as response:
                if response.status_code in _REDIRECT_STATUSES:
                    location = response.headers.get("location")
                    if not location:
                        raise RuntimeError(
                            f"Redirect ({response.status_code}) missing Location header."
                        )
                    if hop >= MAX_REDIRECTS:
                        raise RuntimeError(
                            f"Exceeded maximum redirects ({MAX_REDIRECTS})."
                        )
                    next_url = urljoin(current_url, location)
                    current_url = await validate_public_url(
                        next_url, resolve_dns=resolve_dns
                    )
                    continue

                response.raise_for_status()
                raw_ct = response.headers.get("content-type", "")
                media_type = raw_ct.split(";", 1)[0].strip().lower()
                if media_type and media_type not in _ALLOWED_CONTENT_TYPES:
                    raise ValueError(
                        f"Unsupported content type '{media_type}'. "
                        "Only HTML and plain text pages are supported."
                    )

                body_bytes, body_truncated = await _read_bounded_body(response)
                encoding = response.encoding or "utf-8"
                text = body_bytes.decode(encoding, errors="replace")

                if media_type == "text/plain":
                    content = f"Source: {current_url}\n\n{text.strip()}"
                else:
                    content = await asyncio.to_thread(
                        extract_readable_markdown, text, current_url
                    )
                    if not content:
                        content = (
                            f"Source: {current_url}\n\n"
                            "(No readable article content could be extracted.)"
                        )

                if body_truncated:
                    content += "\n\n[page download capped at 2 MiB]"
                return _truncate_text(content, MAX_CHARS)
    except httpx.HTTPStatusError as exc:
        raise RuntimeError(
            f"HTTP {exc.response.status_code} while fetching {current_url}"
        ) from exc
    except httpx.RequestError as exc:
        raise RuntimeError(f"Request failed for {current_url}: {exc}") from exc
    finally:
        if owns_client:
            await http_client.aclose()

    raise RuntimeError("Failed to fetch webpage.")
