import uuid

from fastapi import APIRouter, Depends, HTTPException, status

from solace.schemas.threads import RunCancelResponse
from solace.services.runs import RunRegistry, get_run_registry

router = APIRouter(prefix="/api/runs", tags=["runs"])


@router.post("/{run_id}/cancel", response_model=RunCancelResponse)
async def cancel_run(
    run_id: uuid.UUID,
    run_registry: RunRegistry = Depends(get_run_registry),
) -> RunCancelResponse:
    """Request mid-stream cancellation for an active generation run.

    Args:
        run_id: Identifier emitted in the SSE ``meta`` event when streaming began.
        run_registry: Application-scoped registry tracking active runs.

    Returns:
        Acknowledgement that cancellation has been signaled.

    Raises:
        HTTPException: 404 if the run does not exist or has already finished.
    """
    cancelled = run_registry.cancel(run_id)
    if not cancelled:
        raise HTTPException(
            status_code=status.HTTP_404_NOT_FOUND,
            detail="Active run not found",
        )
    return RunCancelResponse(run_id=run_id, status="cancelling")
