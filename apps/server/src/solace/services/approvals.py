import asyncio
import uuid
from dataclasses import dataclass, field
from typing import Literal

from fastapi import Request

from solace.schemas.mcp import ToolApprovalDecision

ResolvedApprovalDecision = Literal["allow_once", "always", "deny", "cancelled"]


@dataclass
class PendingApproval:
    """In-flight tool approval request awaiting user decision or cancellation."""

    approval_id: uuid.UUID
    tool_call_id: uuid.UUID
    mcp_server_id: uuid.UUID | None
    server_name: str
    tool_name: str
    event: asyncio.Event = field(default_factory=asyncio.Event)
    decision: ToolApprovalDecision | None = None


class ApprovalRegistry:
    """In-memory registry coordinating pause/resume for tool approval prompts.

    Like ``RunRegistry``, suitable for single-process deployments without
    holding a PostgreSQL connection open while waiting on user input.
    """

    def __init__(self) -> None:
        """Initialize an empty approval registry."""
        self._pending: dict[uuid.UUID, PendingApproval] = {}

    def register(
        self,
        *,
        approval_id: uuid.UUID,
        tool_call_id: uuid.UUID,
        mcp_server_id: uuid.UUID | None,
        server_name: str,
        tool_name: str,
    ) -> PendingApproval:
        """Register a new pending tool approval prompt."""
        entry = PendingApproval(
            approval_id=approval_id,
            tool_call_id=tool_call_id,
            mcp_server_id=mcp_server_id,
            server_name=server_name,
            tool_name=tool_name,
        )
        self._pending[approval_id] = entry
        return entry

    def get_pending(self, approval_id: uuid.UUID) -> PendingApproval | None:
        """Return an unresolved pending approval entry, or ``None`` if absent."""
        entry = self._pending.get(approval_id)
        if entry is None or entry.event.is_set():
            return None
        return entry

    def resolve(
        self,
        approval_id: uuid.UUID,
        decision: ToolApprovalDecision,
    ) -> PendingApproval | None:
        """Record the user's decision and wake the paused streaming task.

        Returns:
            The resolved ``PendingApproval`` entry, or ``None`` if unknown or
            already resolved.
        """
        entry = self._pending.get(approval_id)
        if entry is None or entry.event.is_set():
            return None
        entry.decision = decision
        entry.event.set()
        return entry

    async def wait(
        self,
        approval_id: uuid.UUID,
        cancel_event: asyncio.Event,
    ) -> ResolvedApprovalDecision:
        """Wait until the user decides or the parent run is cancelled.

        Races ``entry.event.wait()`` against ``cancel_event.wait()`` so
        mid-approval Stop clicks or disconnects unblock immediately.
        """
        entry = self._pending.get(approval_id)
        if entry is None:
            return "cancelled"
        if cancel_event.is_set():
            return "cancelled"
        if entry.event.is_set():
            return entry.decision or "cancelled"

        approval_task = asyncio.create_task(entry.event.wait())
        cancel_task = asyncio.create_task(cancel_event.wait())
        try:
            _done, pending = await asyncio.wait(
                {approval_task, cancel_task},
                return_when=asyncio.FIRST_COMPLETED,
            )
            for task in pending:
                task.cancel()
            if pending:
                await asyncio.gather(*pending, return_exceptions=True)

            if cancel_event.is_set() and not entry.event.is_set():
                return "cancelled"
            return entry.decision or "cancelled"
        finally:
            if not approval_task.done():
                approval_task.cancel()
            if not cancel_task.done():
                cancel_task.cancel()

    def unregister(self, approval_id: uuid.UUID) -> None:
        """Remove a pending approval entry once handled or cancelled."""
        self._pending.pop(approval_id, None)


def get_approval_registry(request: Request) -> ApprovalRegistry:
    """Return the application-scoped ``ApprovalRegistry`` stored on app state."""
    return request.app.state.approval_registry
