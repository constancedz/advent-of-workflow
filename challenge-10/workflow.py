"""Challenge 10: batch fan-out with a Dapr-enforced activity limit."""

from datetime import timedelta
from urllib.parse import quote

from dapr.clients import DaprClient
from dapr.ext.workflow import RetryPolicy, when_all

STATE_STORE = "statestore"
PARENT_WORKFLOW_NAME = "batch-assembly-parent"
CHILD_WORKFLOW_NAME = "assemble-crate-child"
ASSEMBLE_ACTIVITY_NAME = "assemble"

TOY_WEIGHTS_GRAMS = {
    "TRAIN": 1200,
    "DOLL": 450,
    "KITE": 300,
    "ROBOT": 2100,
    "DRUM": 950,
    "BLOCKS": 600,
    "PUZZLE": 350,
}

# One retry after the deliberately failing first ROBOT attempt.
ASSEMBLE_RETRY_POLICY = RetryPolicy(
    first_retry_interval=timedelta(seconds=1),
    max_number_of_attempts=2,
    backoff_coefficient=1.0,
    max_retry_interval=timedelta(seconds=1),
    retry_timeout=timedelta(seconds=10),
)


def normalize_batch_input(payload):
    """Validate and normalize the public challenge input without side effects."""
    if not isinstance(payload, dict):
        raise ValueError("input must be a JSON object")
    batch_id = payload.get("batchId")
    crates = payload.get("crates")
    if not isinstance(batch_id, str) or not batch_id.strip():
        raise ValueError("batchId must be a non-empty string")
    if not isinstance(crates, list) or not crates:
        raise ValueError("crates must be a non-empty list")

    normalized_crates = []
    for index, crate in enumerate(crates):
        if not isinstance(crate, dict):
            raise ValueError(f"crates[{index}] must be an object")
        crate_id = crate.get("crateId")
        toys = crate.get("toys")
        if not isinstance(crate_id, str) or not crate_id.strip():
            raise ValueError(f"crates[{index}].crateId must be a non-empty string")
        if not isinstance(toys, list):
            raise ValueError(f"crates[{index}].toys must be a list")
        if any(not isinstance(toy, str) or toy not in TOY_WEIGHTS_GRAMS for toy in toys):
            raise ValueError(f"crates[{index}].toys contains an unknown toy")
        normalized_crates.append({"crateId": crate_id.strip(), "toys": list(toys)})

    return {"batchId": batch_id.strip(), "crates": normalized_crates}


def expected_batch_output(payload):
    """Calculate the expected aggregate independently of workflow execution."""
    batch = normalize_batch_input(payload)
    crate_results = []
    for crate in batch["crates"]:
        crate_results.append({
            "crateId": crate["crateId"],
            "itemCount": len(crate["toys"]),
            "totalWeightGrams": sum(TOY_WEIGHTS_GRAMS[toy] for toy in crate["toys"]),
        })
    return {
        "batchId": batch["batchId"],
        "crates": crate_results,
        "totalItemCount": sum(crate["itemCount"] for crate in crate_results),
        "totalWeightGrams": sum(crate["totalWeightGrams"] for crate in crate_results),
    }


def batch_assembly_parent(ctx, workflow_input):
    """Start every crate child before awaiting all child results together."""
    batch = normalize_batch_input(workflow_input)
    child_tasks = []
    for crate in batch["crates"]:
        child_tasks.append(ctx.call_child_workflow(
            assemble_crate_child,
            input={"batchId": batch["batchId"], **crate},
        ))

    crate_results = yield when_all(child_tasks)
    return {
        "batchId": batch["batchId"],
        "crates": crate_results,
        "totalItemCount": sum(crate["itemCount"] for crate in crate_results),
        "totalWeightGrams": sum(crate["totalWeightGrams"] for crate in crate_results),
    }


def assemble_crate_child(ctx, child_input):
    """Fan out all toy assemblies for one crate, then fan in their results."""
    crate_id = child_input["crateId"]
    child_instance_id = ctx.instance_id
    activity_tasks = []
    for toy in child_input["toys"]:
        activity_tasks.append(ctx.call_activity(
            assemble_activity,
            input={"toy": toy, "childWorkflowInstanceId": child_instance_id},
            retry_policy=ASSEMBLE_RETRY_POLICY,
        ))

    assembled_items = yield when_all(activity_tasks)
    return {
        "crateId": crate_id,
        "itemCount": len(assembled_items),
        "totalWeightGrams": sum(item["weightGrams"] for item in assembled_items),
    }


def assemble_activity(ctx, activity_input):
    """Read and persist per-child/per-toy attempts in Dapr's statestore."""
    toy = activity_input.get("toy")
    if toy not in TOY_WEIGHTS_GRAMS:
        raise ValueError(f"unknown toy: {toy!r}")

    # Python's WorkflowActivityContext exposes workflow_id. The child also passes
    # its own ID explicitly, so the state key is unambiguously scoped to the child.
    context_instance_id = getattr(ctx, "workflow_id", None)
    child_instance_id = activity_input.get("childWorkflowInstanceId") or context_instance_id
    if not isinstance(child_instance_id, str) or not child_instance_id:
        raise ValueError("assemble requires the child workflow instance ID")
    if context_instance_id and context_instance_id != child_instance_id:
        raise ValueError("activity and child workflow instance IDs do not match")

    key = (
        f"challenge-10:assemble:{quote(child_instance_id, safe='')}:"
        f"{quote(toy, safe='')}:attempt-count"
    )
    with DaprClient() as client:
        response = client.get_state(store_name=STATE_STORE, key=key)
        raw_count = getattr(response, "data", None)
        try:
            attempt_count = int(raw_count) if raw_count not in (None, "", b"") else 0
        except (TypeError, ValueError) as exc:
            raise RuntimeError(f"invalid persisted attempt count for {toy}") from exc

        attempt_number = attempt_count + 1
        client.save_state(
            store_name=STATE_STORE,
            key=key,
            value=str(attempt_number),
        )

    if toy == "ROBOT" and attempt_number == 1:
        raise RuntimeError("ROBOT assembly deliberately fails on its first attempt")

    return {"toy": toy, "weightGrams": TOY_WEIGHTS_GRAMS[toy]}
