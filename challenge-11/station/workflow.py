"""Workflow hosted only by the Dapr app whose ID is ``station``."""

from datetime import timedelta

import dapr.ext.workflow as wf

WORKFLOW_NAME = "station-shipment"
WORKSHOP_APP_ID = "southern-workshop"
SHIPMENT_CONFIRMED_EVENT = "shipment-confirmed"
TIMER_SECONDS = 30

PAINT_RETRY_POLICY = wf.RetryPolicy(
    max_number_of_attempts=2,
    first_retry_interval=timedelta(seconds=1),
    backoff_coefficient=1.0,
    max_retry_interval=timedelta(seconds=1),
)


def validate_shipment(shipment):
    if not isinstance(shipment, dict):
        raise ValueError("shipment input must be an object")
    if not isinstance(shipment.get("shipmentId"), str) or not shipment["shipmentId"]:
        raise ValueError("shipmentId must be a non-empty string")
    toys = shipment.get("toys")
    if not isinstance(toys, list) or not toys or any(not isinstance(toy, str) or not toy for toy in toys):
        raise ValueError("toys must be a non-empty list of non-empty strings")
    if len(set(toys)) != len(toys):
        raise ValueError("toys must be unique so each state counter is per toy")
    if not isinstance(shipment.get("colour"), str) or not shipment["colour"]:
        raise ValueError("colour must be a non-empty string")


def station_shipment_workflow(ctx, shipment):
    """Fan out remote painting, race confirmation against a durable timer, then QC."""
    validate_shipment(shipment)

    paint_tasks = [
        ctx.call_activity(
            "paint",
            input={
                "toy": toy,
                "colour": shipment["colour"],
                # Pass the workflow instance ID explicitly so the workshop's
                # statestore key remains stable across activity retries/restarts.
                "workflowInstanceId": ctx.instance_id,
            },
            retry_policy=PAINT_RETRY_POLICY,
            app_id=WORKSHOP_APP_ID,
        )
        for toy in shipment["toys"]
    ]
    painted_toys = yield wf.when_all(paint_tasks)

    confirmation_event = ctx.wait_for_external_event(SHIPMENT_CONFIRMED_EVENT)
    timeout_timer = ctx.create_timer(timedelta(seconds=TIMER_SECONDS))
    winner = yield wf.when_any([confirmation_event, timeout_timer])
    if winner == timeout_timer:
        carrier = "unconfirmed"
    else:
        confirmation = confirmation_event.get_result()
        carrier = confirmation["carrier"]

    quality_check = yield ctx.call_activity(
        "quality-check",
        input={"paintedToys": painted_toys, "colour": shipment["colour"]},
        app_id=WORKSHOP_APP_ID,
    )

    return {
        "shipmentId": shipment["shipmentId"],
        "paintedToys": painted_toys,
        "carrier": carrier,
        "qualityCheck": quality_check,
        "paintAttempts": sum(item["attempts"] for item in painted_toys),
    }


def expected_shipment_output(shipment, carrier="polar-express"):
    """Expected result for the official rules, used by the runner and tests."""
    toys = [
        {
            "toy": toy,
            "colour": shipment["colour"],
            "paintedBy": WORKSHOP_APP_ID,
            "attempts": 2 if toy == "KITE" else 1,
        }
        for toy in shipment["toys"]
    ]
    return {
        "shipmentId": shipment["shipmentId"],
        "paintedToys": toys,
        "carrier": carrier,
        "qualityCheck": {"passed": True, "checkedBy": WORKSHOP_APP_ID},
        "paintAttempts": sum(item["attempts"] for item in toys),
    }
