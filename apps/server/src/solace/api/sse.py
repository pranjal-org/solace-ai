import json
from typing import Any


def format_sse_event(event: str, data: dict[str, Any]) -> str:
    """Format a named Server-Sent Event frame with a JSON payload.

    Args:
        event: SSE event name (e.g., ``meta``, ``text_delta``, ``done``).
        data: JSON-serializable payload dictionary.

    Returns:
        Properly terminated SSE frame ending with a blank line.
    """
    payload = json.dumps(data, ensure_ascii=False)
    return f"event: {event}\ndata: {payload}\n\n"
