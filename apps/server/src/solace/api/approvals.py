import uuid

from fastapi import APIRouter, Depends, HTTPException, status
from pydantic import BaseModel
from sqlalchemy.ext.asyncio import AsyncSession

from solace.db.session import get_db_session
from solace.repositories import mcp as mcp_repo
from solace.schemas.mcp import ToolApprovalDecision, ToolApprovalDecisionRequest
from solace.services.approvals import ApprovalRegistry, get_approval_registry

router = APIRouter(prefix="/api/approvals", tags=["approvals"])


class ToolApprovalDecisionResponse(BaseModel):
    """Response confirming a pending tool approval decision was accepted."""

    approval_id: uuid.UUID
    tool_call_id: uuid.UUID
    decision: ToolApprovalDecision


@router.post(
    "/{approval_id}",
    response_model=ToolApprovalDecisionResponse,
)
async def submit_tool_approval(
    approval_id: uuid.UUID,
    request: ToolApprovalDecisionRequest,
    session: AsyncSession = Depends(get_db_session),
    approval_registry: ApprovalRegistry = Depends(get_approval_registry),
) -> ToolApprovalDecisionResponse:
    """Submit a user decision (``allow_once`` | ``always`` | ``deny``) for a tool call.

    When ``decision == "always"``, persists a global rule for
    ``(mcp_server_id, tool_name)`` before waking the paused SSE stream.
    """
    pending = approval_registry.get_pending(approval_id)
    if pending is None:
        raise HTTPException(
            status_code=status.HTTP_404_NOT_FOUND,
            detail="Pending approval not found or already resolved",
        )

    if request.decision == "always" and pending.mcp_server_id is not None:
        await mcp_repo.add_approval_rule(
            session,
            pending.mcp_server_id,
            pending.tool_name,
        )

    resolved = approval_registry.resolve(approval_id, request.decision)
    if resolved is None:
        raise HTTPException(
            status_code=status.HTTP_404_NOT_FOUND,
            detail="Pending approval not found or already resolved",
        )

    return ToolApprovalDecisionResponse(
        approval_id=approval_id,
        tool_call_id=resolved.tool_call_id,
        decision=request.decision,
    )
