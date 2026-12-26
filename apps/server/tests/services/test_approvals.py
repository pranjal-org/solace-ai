import asyncio
import uuid

from solace.services.approvals import ApprovalRegistry


async def test_approval_registry_resolve_and_double_resolve() -> None:
    registry = ApprovalRegistry()
    approval_id = uuid.uuid4()
    tool_call_id = uuid.uuid4()

    registry.register(
        approval_id=approval_id,
        tool_call_id=tool_call_id,
        mcp_server_id=uuid.uuid4(),
        server_name="Echo",
        tool_name="echo",
    )

    resolved = registry.resolve(approval_id, "allow_once")
    assert resolved is not None
    assert resolved.decision == "allow_once"

    # Second resolve returns None because it is already resolved.
    assert registry.resolve(approval_id, "deny") is None

    decision = await registry.wait(approval_id, asyncio.Event())
    assert decision == "allow_once"

    registry.unregister(approval_id)
    registry.unregister(approval_id)  # idempotent
    assert registry.get_pending(approval_id) is None


async def test_approval_registry_wait_races_cancel_event() -> None:
    registry = ApprovalRegistry()
    approval_id = uuid.uuid4()
    registry.register(
        approval_id=approval_id,
        tool_call_id=uuid.uuid4(),
        mcp_server_id=None,
        server_name="Echo",
        tool_name="echo",
    )
    cancel_event = asyncio.Event()

    async def _cancel_soon() -> None:
        await asyncio.sleep(0.02)
        cancel_event.set()

    asyncio.create_task(_cancel_soon())
    decision = await registry.wait(approval_id, cancel_event)
    assert decision == "cancelled"
    registry.unregister(approval_id)
