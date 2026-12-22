"""Activities registered only by the ``southern-workshop`` Dapr app."""

from dapr.clients import DaprClient

WORKSHOP_APP_ID = "southern-workshop"
STATE_STORE_NAME = "statestore"
STATE_KEY_PREFIX = "advent-workflow:challenge-11:paint"


def _decode_attempt_count(value):
    if value is None:
        return 0
    if isinstance(value, bytes):
        value = value.decode("utf-8")
    return int(value)


def paint_activity(ctx, activity_input):
    toy = activity_input["toy"]
    colour = activity_input["colour"]
    workflow_id = activity_input.get("workflowInstanceId") or getattr(ctx, "workflow_id", None)
    if not workflow_id:
        raise ValueError("paint requires the workflow instance ID")

    state_key = f"{STATE_KEY_PREFIX}:{workflow_id}:{toy}"
    with DaprClient() as client:
        response = client.get_state(store_name=STATE_STORE_NAME, key=state_key)
        attempts = _decode_attempt_count(response.data) + 1
        # Persist before throwing: the scheduled retry sees the durable count,
        # even if southern-workshop restarts between attempts.
        client.save_state(
            store_name=STATE_STORE_NAME,
            key=state_key,
            value=str(attempts),
        )

    if toy == "KITE" and attempts == 1:
        raise RuntimeError("KITE paint booth jammed on its first attempt")

    return {
        "toy": toy,
        "colour": colour,
        "paintedBy": WORKSHOP_APP_ID,
        "attempts": attempts,
    }


def quality_check_activity(_ctx, activity_input):
    requested_colour = activity_input["colour"]
    painted_toys = activity_input["paintedToys"]
    passed = all(item.get("colour") == requested_colour for item in painted_toys)
    return {"passed": passed, "checkedBy": WORKSHOP_APP_ID}
