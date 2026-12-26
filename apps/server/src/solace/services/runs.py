import asyncio
import uuid

from fastapi import Request


class RunRegistry:
    """In-memory registry tracking active streaming runs for cancellation.

    Suitable for single-process deployments (``local`` and MVP ``hosted``).
    Multi-worker deployments can replace this with a shared store such as Redis.
    """

    def __init__(self) -> None:
        """Initialize an empty run registry."""
        self._events: dict[uuid.UUID, asyncio.Event] = {}

    def register(self, run_id: uuid.UUID) -> asyncio.Event:
        """Register a new active run and return its cancellation event.

        Args:
            run_id: Unique identifier of the streaming run.

        Returns:
            An ``asyncio.Event`` that is set when cancellation is requested.
        """
        event = asyncio.Event()
        self._events[run_id] = event
        return event

    def cancel(self, run_id: uuid.UUID) -> bool:
        """Signal cancellation for an active run.

        Args:
            run_id: Unique identifier of the run to cancel.

        Returns:
            ``True`` if the run was active and signaled, ``False`` otherwise.
        """
        event = self._events.get(run_id)
        if event is None:
            return False
        event.set()
        return True

    def unregister(self, run_id: uuid.UUID) -> None:
        """Remove a run from the registry once it has finished.

        Safe to call multiple times for the same ``run_id``.

        Args:
            run_id: Unique identifier of the finished run.
        """
        self._events.pop(run_id, None)


def get_run_registry(request: Request) -> RunRegistry:
    """Return the application-scoped ``RunRegistry`` stored on app state."""
    return request.app.state.run_registry
