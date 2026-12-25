import uuid

from fastapi import APIRouter, Depends, HTTPException, Query, Response, status
from sqlalchemy.ext.asyncio import AsyncSession

from solace.db.session import get_db_session
from solace.repositories import threads as threads_repo
from solace.schemas.threads import (
    MessageListResponse,
    ThreadCreateRequest,
    ThreadListResponse,
    ThreadModifyRequest,
    ThreadResponse,
)

router = APIRouter(prefix="/api/threads", tags=["threads"])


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
