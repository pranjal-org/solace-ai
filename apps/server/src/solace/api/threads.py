import uuid
from collections.abc import AsyncGenerator
from datetime import date

from fastapi import APIRouter, Depends, HTTPException, Query, Request, Response, status
from fastapi.responses import StreamingResponse
from sqlalchemy.ext.asyncio import AsyncSession, async_sessionmaker

from solace.api.sse import format_sse_event
from solace.config import Settings, get_settings
from solace.db.session import get_db_session, get_db_session_factory
from solace.providers.base import LLMProvider
from solace.providers.openai_compat import OpenAICompatibleProvider
from solace.repositories import threads as threads_repo
from solace.schemas.threads import (
    MessageCreateRequest,
    MessageListResponse,
    ThreadCreateRequest,
    ThreadListResponse,
    ThreadModifyRequest,
    ThreadResponse,
    ThreadUsageResponse,
)
from solace.services.approvals import ApprovalRegistry, get_approval_registry
from solace.services.chat import stream_chat_turn
from solace.services.mcp_manager import McpManager, get_mcp_manager
from solace.services.runs import RunRegistry, get_run_registry

router = APIRouter(prefix="/api/threads", tags=["threads"])

DEEP_RESEARCH_TOOLS = frozenset({"web_search", "read_webpage"})
DEEP_RESEARCH_MAX_ITERATIONS = 15


def _build_deep_research_prompt(query: str) -> str:
    """Append minimal Deep Research date context (report rules sent after plan approval)."""
    today = date.today().isoformat()
    return (
        f"{query}\n\n"
        f"[Deep Research — Current date: {today}]\n"
        "Treat the current date above and retrieved web results as authoritative over your training cutoff."
    )


GEMINI_OPENAI_BASE_URL = "https://generativelanguage.googleapis.com/v1beta/openai/"
OPENROUTER_BASE_URL = "https://openrouter.ai/api/v1"


def get_llm_provider(
    request: MessageCreateRequest,
    http_request: Request,
) -> LLMProvider:
    """Resolve the active LLM provider for a streaming chat request.

    Routes Deep Research requests to OpenRouter when ``OPENROUTER_API_KEY`` is
    configured; otherwise uses Google AI Studio's OpenAI-compatible endpoint
    with ``GEMINI_API_KEY``.

    Raises:
        HTTPException: 503 if no usable API key is configured for the mode.
    """
    cfg: Settings = getattr(http_request.app.state, "settings", None) or get_settings()
    if request.mode == "deep_research" and cfg.openrouter_api_key:
        return OpenAICompatibleProvider(
            api_key=cfg.openrouter_api_key,
            model=cfg.openrouter_model,
            base_url=OPENROUTER_BASE_URL,
            provider_name="openrouter",
        )
    if not cfg.gemini_api_key:
        raise HTTPException(
            status_code=status.HTTP_503_SERVICE_UNAVAILABLE,
            detail="GEMINI_API_KEY is not configured on the server",
        )
    thinking_config: dict[str, object] = {"include_thoughts": True}
    if cfg.gemini_thinking_level is not None:
        thinking_config["thinking_level"] = cfg.gemini_thinking_level
    return OpenAICompatibleProvider(
        api_key=cfg.gemini_api_key,
        model=cfg.gemini_model,
        base_url=GEMINI_OPENAI_BASE_URL,
        provider_name="gemini",
        extra_body={"google": {"thinking_config": thinking_config}},
    )


@router.post("", response_model=ThreadResponse, status_code=status.HTTP_201_CREATED)
async def create_thread(
    request: ThreadCreateRequest | None = None,
    session: AsyncSession = Depends(get_db_session),
) -> ThreadResponse:
    """Create a new conversation thread.

    Args:
        request: Optional request body specifying an initial thread title.
        session: Database session injected by FastAPI.

    Returns:
        The newly created thread summary.
    """
    title = request.title if request is not None else None
    return await threads_repo.create_thread(session, title=title)


@router.get("", response_model=ThreadListResponse)
async def list_threads(
    q: str | None = Query(default=None),
    limit: int = Query(default=50, ge=1, le=100),
    offset: int = Query(default=0, ge=0),
    session: AsyncSession = Depends(get_db_session),
) -> ThreadListResponse:
    """List threads ordered by most recent activity, optionally filtered by search query.

    Args:
        q: Optional search string matched against thread titles and message content.
        limit: Maximum number of threads to return (1–100).
        offset: Number of threads to skip for pagination.
        session: Database session injected by FastAPI.

    Returns:
        Paginated list of thread summaries.
    """
    return await threads_repo.list_threads(
        session,
        query=q,
        limit=limit,
        offset=offset,
    )


@router.get("/{thread_id}", response_model=ThreadResponse)
async def get_thread(
    thread_id: uuid.UUID,
    session: AsyncSession = Depends(get_db_session),
) -> ThreadResponse:
    """Fetch metadata for a single thread by ID.

    Args:
        thread_id: UUID of the target thread.
        session: Database session injected by FastAPI.

    Returns:
        The thread summary.

    Raises:
        HTTPException: 404 if the thread does not exist.
    """
    thread = await threads_repo.get_thread(session, thread_id)
    if thread is None:
        raise HTTPException(
            status_code=status.HTTP_404_NOT_FOUND,
            detail="Thread not found",
        )
    return thread


@router.get("/{thread_id}/messages", response_model=MessageListResponse)
async def list_thread_messages(
    thread_id: uuid.UUID,
    limit: int = Query(default=100, ge=1, le=500),
    offset: int = Query(default=0, ge=0),
    session: AsyncSession = Depends(get_db_session),
) -> MessageListResponse:
    """List messages belonging to a thread in chronological order.

    Args:
        thread_id: UUID of the parent thread.
        limit: Maximum number of messages to return (1–500).
        offset: Number of messages to skip for pagination.
        session: Database session injected by FastAPI.

    Returns:
        Paginated list of messages.

    Raises:
        HTTPException: 404 if the thread does not exist.
    """
    messages = await threads_repo.list_thread_messages(
        session,
        thread_id,
        limit=limit,
        offset=offset,
    )
    if messages is None:
        raise HTTPException(
            status_code=status.HTTP_404_NOT_FOUND,
            detail="Thread not found",
        )
    return messages


@router.get("/{thread_id}/usage", response_model=ThreadUsageResponse)
async def get_thread_usage(
    thread_id: uuid.UUID,
    session: AsyncSession = Depends(get_db_session),
) -> ThreadUsageResponse:
    """Return aggregated token counts and estimated USD cost for a thread.

    Args:
        thread_id: UUID of the target thread.
        session: Database session injected by FastAPI.

    Returns:
        Token and cost totals summed across assistant messages in the thread.

    Raises:
        HTTPException: 404 if the thread does not exist.
    """
    usage = await threads_repo.get_thread_usage(session, thread_id)
    if usage is None:
        raise HTTPException(
            status_code=status.HTTP_404_NOT_FOUND,
            detail="Thread not found",
        )
    return usage


@router.post("/{thread_id}/messages")
async def stream_thread_message(
    thread_id: uuid.UUID,
    request: MessageCreateRequest,
    http_request: Request,
    provider: LLMProvider = Depends(get_llm_provider),
    run_registry: RunRegistry = Depends(get_run_registry),
    approval_registry: ApprovalRegistry = Depends(get_approval_registry),
    mcp_manager: McpManager = Depends(get_mcp_manager),
    session_factory: async_sessionmaker[AsyncSession] = Depends(
        get_db_session_factory
    ),
) -> StreamingResponse:
    """Persist a user message and stream the assistant response via SSE.

    Uses short-lived DB sessions for setup and finalization so no pooled
    PostgreSQL connection is held open during LLM streaming.

    Args:
        thread_id: UUID of the target thread.
        request: Request body containing the user message content.
        http_request: Incoming FastAPI request object.
        provider: Active LLM provider resolved by FastAPI dependency injection.
        run_registry: Application-scoped registry tracking cancellable runs.
        session_factory: Async session factory for short-lived transactions.

    Returns:
        ``StreamingResponse`` emitting normalized SSE events (``meta``,
        optional ``title``, ``thinking_delta``, ``text_delta``, optional
        ``usage``, and terminal ``done`` or ``error``).

    Raises:
        HTTPException: 404 if the thread does not exist; 503 if no Gemini API
            key is configured.
    """
    cfg: Settings = getattr(http_request.app.state, "settings", None) or get_settings()

    is_deep_research = request.mode == "deep_research"
    if is_deep_research:
        available = {tool.name for tool in mcp_manager.list_active_tools()}
        if not DEEP_RESEARCH_TOOLS.issubset(available):
            raise HTTPException(
                status_code=status.HTTP_409_CONFLICT,
                detail=(
                    "Deep Research requires the Web Search MCP server to be "
                    "connected (Tools & MCP)."
                ),
            )

    prompt_content = (
        _build_deep_research_prompt(request.content)
        if is_deep_research
        else request.content
    )

    async with session_factory() as setup_session:
        prepared = await threads_repo.prepare_message_turn(
            setup_session,
            thread_id,
            content=prompt_content,
            model=provider.model,
        )

    if prepared is None:
        raise HTTPException(
            status_code=status.HTTP_404_NOT_FOUND,
            detail="Thread not found",
        )

    title_provider: LLMProvider | None = None
    if isinstance(provider, OpenAICompatibleProvider):
        if cfg.gemini_api_key:
            title_provider = OpenAICompatibleProvider(
                api_key=cfg.gemini_api_key,
                model=cfg.gemini_model,
                base_url=GEMINI_OPENAI_BASE_URL,
                provider_name="gemini",
            )
        else:
            title_provider = provider

    async def _sse_stream() -> AsyncGenerator[str, None]:
        async for item in stream_chat_turn(
            thread_id=thread_id,
            prepared=prepared,
            provider=provider,
            run_registry=run_registry,
            session_factory=session_factory,
            sanitize_errors=cfg.runtime_mode == "hosted",
            mcp_manager=mcp_manager,
            approval_registry=approval_registry,
            max_tool_iterations=(
                DEEP_RESEARCH_MAX_ITERATIONS
                if is_deep_research
                else cfg.mcp_max_tool_iterations
            ),
            tool_timeout_seconds=cfg.mcp_tool_timeout_seconds,
            mode=request.mode,
            allowed_tool_names=DEEP_RESEARCH_TOOLS if is_deep_research else None,
            auto_approve_tool_names=(
                DEEP_RESEARCH_TOOLS if is_deep_research else frozenset()
            ),
            title_provider=title_provider,
            title_source_text=request.content,
        ):
            yield format_sse_event(item.event, item.data)

    return StreamingResponse(
        _sse_stream(),
        media_type="text/event-stream; charset=utf-8",
        headers={
            "Cache-Control": "no-cache",
            "Connection": "keep-alive",
            "X-Accel-Buffering": "no",
        },
    )


@router.patch("/{thread_id}", response_model=ThreadResponse)
async def modify_thread(
    thread_id: uuid.UUID,
    request: ThreadModifyRequest,
    session: AsyncSession = Depends(get_db_session),
) -> ThreadResponse:
    """Rename an existing thread and mark its title as user-defined.

    Args:
        thread_id: UUID of the target thread.
        request: Request body containing the new title.
        session: Database session injected by FastAPI.

    Returns:
        The updated thread summary.

    Raises:
        HTTPException: 404 if the thread does not exist.
    """
    thread = await threads_repo.modify_thread(session, thread_id, title=request.title)
    if thread is None:
        raise HTTPException(
            status_code=status.HTTP_404_NOT_FOUND,
            detail="Thread not found",
        )
    return thread


@router.delete("/{thread_id}", status_code=status.HTTP_204_NO_CONTENT)
async def delete_thread(
    thread_id: uuid.UUID,
    session: AsyncSession = Depends(get_db_session),
) -> Response:
    """Delete a thread and all of its associated messages.

    Args:
        thread_id: UUID of the target thread.
        session: Database session injected by FastAPI.

    Returns:
        Empty 204 No Content response.

    Raises:
        HTTPException: 404 if the thread does not exist.
    """
    deleted = await threads_repo.delete_thread(session, thread_id)
    if not deleted:
        raise HTTPException(
            status_code=status.HTTP_404_NOT_FOUND,
            detail="Thread not found",
        )
    return Response(status_code=status.HTTP_204_NO_CONTENT)
