"""Challenge 06 activities and workflow orchestration.

The activities are deterministic except for test_tube's required Dapr state-store
counter. Retry scheduling belongs to the workflow runtime, not these activities.
"""

from datetime import timedelta

STATE_STORE_NAME = "statestore"
STATE_KEY_PREFIX = "advent-of-workflow:challenge-06"


class TubeFlakyError(RuntimeError):
    """A tube failed an attempt that the workflow runtime should retry."""


class ReplacementOrderError(RuntimeError):
    """A replacement order failure that is not worth retrying."""


def _validate_tube_request(request: dict) -> tuple[str, int]:
    tube_id = request.get("tubeId")
    fail_first = request.get("failFirst")
    if not isinstance(tube_id, str) or not tube_id.strip():
        raise ValueError("tubeId must be a non-empty string")
    if isinstance(fail_first, bool) or not isinstance(fail_first, int) or fail_first < 0:
        raise ValueError("failFirst must be a non-negative integer")
    return tube_id, fail_first


def test_tube_with_state(ctx, request: dict, client) -> dict:
    """Increment the persisted attempt count, then fail/succeed per input rules."""
    tube_id, fail_first = _validate_tube_request(request)
    workflow_id = getattr(ctx, "workflow_id", None)
    if not isinstance(workflow_id, str) or not workflow_id:
        raise ValueError("activity context must provide its workflow instance ID")

    state_key = f"{STATE_KEY_PREFIX}:{workflow_id}:{tube_id}"
    stored = client.get_state(store_name=STATE_STORE_NAME, key=state_key).data
    if stored in (None, b"", ""):
        previous_attempts = 0
    elif isinstance(stored, bytes):
        previous_attempts = int(stored.decode("utf-8"))
    else:
        previous_attempts = int(stored)

    attempts = previous_attempts + 1
    client.save_state(
        store_name=STATE_STORE_NAME,
        key=state_key,
        value=str(attempts),
    )

    if attempts <= fail_first:
        raise TubeFlakyError(f"tube {tube_id} flickered on attempt {attempts}")
    return {"tubeId": tube_id, "attempts": attempts}


def test_tube(ctx, request: dict) -> dict:
    """Dapr activity wrapper; Dapr state is the only external interaction."""
    from dapr.clients import DaprClient

    with DaprClient() as client:
        return test_tube_with_state(ctx, request, client)


def order_replacement(_ctx, request: dict) -> dict:
    """Order replacements from input only; a closed supplier is not retryable."""
    worn_tubes = request.get("wornTubes")
    supplier = request.get("supplier")
    if not isinstance(worn_tubes, list) or any(not isinstance(tube, str) for tube in worn_tubes):
        raise ValueError("wornTubes must be a list of tube IDs")
    if not isinstance(supplier, str) or not supplier.strip():
        raise ValueError("supplier must be a non-empty string")
    if supplier == "closed":
        raise ReplacementOrderError("supplier closed")
    return {"status": "ordered", "wornTubes": worn_tubes}


def vacuum_tube_bank_workflow(ctx, bank_input: dict, workflow_api):
    """Fan out tube tests, wait for all, then record any replacement-order failure."""
    tubes = bank_input.get("tubes")
    if not isinstance(tubes, list) or not tubes:
        raise ValueError("tubes must be a non-empty list")

    retry_policy = workflow_api.RetryPolicy(
        max_number_of_attempts=3,
        first_retry_interval=timedelta(seconds=1),
        backoff_coefficient=2.0,
        max_retry_interval=timedelta(seconds=4),
    )

    # Schedule every tube before the single fan-in wait below.
    tube_tasks = [
        ctx.call_activity(
            test_tube,
            input={
                "tubeId": tube["tubeId"],
                "failFirst": tube["failFirst"],
            },
            retry_policy=retry_policy,
        )
        for tube in tubes
    ]
    tube_results = yield workflow_api.when_all(tube_tasks)

    worn_tubes = [result["tubeId"] for result in tube_results if result["attempts"] > 1]
    replacement_input = {
        "wornTubes": worn_tubes,
        "supplier": bank_input["supplier"],
    }
    try:
        # Intentionally no retry_policy: a closed supplier will not reopen on retry.
        replacement_order = yield ctx.call_activity(
            order_replacement,
            input=replacement_input,
        )
    except Exception as error:
        reason = str(error) or "replacement order failed"
        # Dapr may wrap activity exceptions; retain the deterministic activity reason.
        if bank_input["supplier"] == "closed":
            reason = "supplier closed"
        replacement_order = {"status": "failed", "reason": reason}

    return {
        "bankId": bank_input["bankId"],
        "tubes": tube_results,
        "totalAttempts": sum(result["attempts"] for result in tube_results),
        "wornTubes": worn_tubes,
        "wornCount": len(worn_tubes),
        "replacementOrder": replacement_order,
    }
