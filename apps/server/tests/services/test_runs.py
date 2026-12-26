import uuid

from solace.services.runs import RunRegistry


def test_run_registry_register_cancel_and_unregister() -> None:
    registry = RunRegistry()
    run_id = uuid.uuid4()

    assert registry.cancel(run_id) is False

    event = registry.register(run_id)
    assert event.is_set() is False

    assert registry.cancel(run_id) is True
    assert event.is_set() is True

    registry.unregister(run_id)
    # Idempotent unregister and cancelling a finished run returns False.
    registry.unregister(run_id)
    assert registry.cancel(run_id) is False
