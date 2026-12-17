"""Versioned route-planning workflows for Diagrid Advent of Workflow Challenge 09."""

from datetime import timedelta

from dapr.clients import DaprClient
from dapr.ext.workflow import RetryPolicy

DISPATCH_EVENT = "dispatch"
STATE_STORE = "statestore"
REGION_LEGS = {"north": 4, "east": 3, "south": 5, "west": 2}

# Declared through the Dapr Workflow SDK and applied to check-airspace.
CHECK_AIRSPACE_RETRY_POLICY = RetryPolicy(
    first_retry_interval=timedelta(seconds=1),
    max_number_of_attempts=3,
    backoff_coefficient=1,
    max_retry_interval=timedelta(seconds=1),
    retry_timeout=timedelta(seconds=10),
)


def plan_region_activity(_ctx, activity_input):
    """Return the deterministic legs count for a known region."""
    region = activity_input["region"]
    if region not in REGION_LEGS:
        raise ValueError(f"unknown region: {region}")
    return {"region": region, "legs": REGION_LEGS[region]}


def plan_region_child(ctx, activity_input):
    """Plan one region in a child workflow (v2 only)."""
    result = yield ctx.call_activity(plan_region_activity, input=activity_input)
    return result


def check_airspace_activity(ctx, _activity_input):
    """Fail once, persisting attempts in Dapr state under this workflow ID."""
    workflow_id = getattr(ctx, "workflow_id", None)
    if not workflow_id:
        raise ValueError("Dapr activity context has no workflow instance ID")

    state_key = f"challenge-09:check-airspace:{workflow_id}"
    with DaprClient() as client:
        response = client.get_state(store_name=STATE_STORE, key=state_key)
        raw_count = response.data
        if raw_count in (None, b"", ""):
            attempts = 0
        elif isinstance(raw_count, bytes):
            attempts = int(raw_count.decode("utf-8"))
        else:
            attempts = int(raw_count)
        attempts += 1
        client.save_state(store_name=STATE_STORE, key=state_key, value=str(attempts))

    print(f"check-airspace attempt {attempts} for {workflow_id}", flush=True)
    if attempts == 1:
        raise RuntimeError("airspace check intentionally fails on the first attempt")
    return {"status": "clear", "attempts": attempts}


def route_planner_v1(ctx, wf_input):
    """Version 1: ordered plan-region activity calls after dispatch."""
    yield ctx.wait_for_external_event(DISPATCH_EVENT)
    planned_regions = []
    for region in wf_input["regions"]:
        result = yield ctx.call_activity(
            plan_region_activity,
            input={"routeId": wf_input["routeId"], "region": region},
        )
        planned_regions.append(result)

    return {
        "routeId": wf_input["routeId"],
        "version": "v1",
        "regions": planned_regions,
        "totalLegs": sum(item["legs"] for item in planned_regions),
    }


def route_planner_v2(ctx, wf_input):
    """Version 2: child workflow per region, then a retried airspace check."""
    yield ctx.wait_for_external_event(DISPATCH_EVENT)
    planned_regions = []
    for region in wf_input["regions"]:
        result = yield ctx.call_child_workflow(
            plan_region_child,
            input={"routeId": wf_input["routeId"], "region": region},
        )
        planned_regions.append(result)

    airspace = yield ctx.call_activity(
        check_airspace_activity,
        input={"routeId": wf_input["routeId"]},
        retry_policy=CHECK_AIRSPACE_RETRY_POLICY,
    )
    return {
        "routeId": wf_input["routeId"],
        "version": "v2",
        "regions": planned_regions,
        "airspace": airspace,
        "totalLegs": sum(item["legs"] for item in planned_regions),
    }
