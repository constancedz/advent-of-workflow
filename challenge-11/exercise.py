"""Run one fresh official Challenge 11 shipment against the local station app."""

import json
import time
import uuid
from pathlib import Path

from dapr.ext.workflow import DaprWorkflowClient
from station.workflow import (
    SHIPMENT_CONFIRMED_EVENT,
    WORKFLOW_NAME,
    expected_shipment_output,
)

HERE = Path(__file__).resolve().parent
INPUT_PATH = HERE / "input.json"
RECORD_PATH = HERE / "run-record.json"
CONFIRMATION_DELAY_SECONDS = 3
COMPLETION_TIMEOUT_SECONDS = 180


def main():
    shipment = json.loads(INPUT_PATH.read_text(encoding="utf-8"))
    instance_id = str(uuid.uuid4())
    client = DaprWorkflowClient()

    client.schedule_new_workflow(
        workflow=WORKFLOW_NAME,
        input=shipment,
        instance_id=instance_id,
    )
    print(f"Started station workflow: {instance_id}", flush=True)

    # Give the paint fan-out and the one-second KITE retry time to run first.
    # If they take longer, Dapr durably queues this event until the workflow waits.
    time.sleep(CONFIRMATION_DELAY_SECONDS)
    client.raise_workflow_event(
        instance_id=instance_id,
        event_name=SHIPMENT_CONFIRMED_EVENT,
        data={"carrier": "polar-express"},
    )
    print("Raised shipment-confirmed with carrier polar-express", flush=True)

    try:
        state = client.wait_for_workflow_completion(
            instance_id,
            timeout_in_seconds=COMPLETION_TIMEOUT_SECONDS,
        )
    except TimeoutError as exc:
        raise SystemExit(
            f"Workflow {instance_id} did not finish within "
            f"{COMPLETION_TIMEOUT_SECONDS}s. Check both workers and the Dapr Dashboard."
        ) from exc

    if state is None:
        raise SystemExit(f"No workflow state was returned for instance {instance_id}.")

    status = getattr(state.runtime_status, "name", str(state.runtime_status))
    if status != "COMPLETED":
        raise SystemExit(f"Workflow {instance_id} finished with status {status}.")

    output = json.loads(state.serialized_output)
    expected = expected_shipment_output(shipment)
    if output != expected:
        raise SystemExit(
            "The workflow completed, but its output did not match the challenge rules.\n"
            f"Expected: {json.dumps(expected, indent=2)}\n"
            f"Actual: {json.dumps(output, indent=2)}"
        )

    record = {
        "instanceId": instance_id,
        "status": status,
        "input": shipment,
        "output": output,
    }
    RECORD_PATH.write_text(json.dumps(record, indent=2) + "\n", encoding="utf-8")
    print(f"Verified output saved to {RECORD_PATH.name}:", flush=True)
    print(json.dumps(output, indent=2), flush=True)
    print(
        "For submission evidence, capture the real Event History and both-app list "
        f"in the Dev Dashboard for instance {instance_id}.",
        flush=True,
    )


if __name__ == "__main__":
    main()
