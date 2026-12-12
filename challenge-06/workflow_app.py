"""Dapr Workflow host for Challenge 06: Vacuum Tube Failure."""

import argparse
import json
from pathlib import Path
from threading import Event
from time import sleep

import dapr.ext.workflow as wf

from vacuum_tubes import order_replacement, test_tube, vacuum_tube_bank_workflow as build_workflow

runtime = wf.WorkflowRuntime()
runtime.activity(name="test-tube")(test_tube)
runtime.activity(name="order-replacement")(order_replacement)


def vacuum_tube_bank_workflow(ctx, bank_input: dict):
    """Registered workflow entry point with the SDK's retry policy support."""
    return (yield from build_workflow(ctx, bank_input, wf))


runtime.workflow(name="vacuum_tube_bank_workflow")(vacuum_tube_bank_workflow)


def main() -> int:
    parser = argparse.ArgumentParser(description="Run Challenge 06 Vacuum Tube Failure")
    parser.add_argument("--input", default=str(Path(__file__).with_name("input.json")))
    parser.add_argument(
        "--keep-alive",
        action="store_true",
        help="Keep the app available while inspecting the dashboard",
    )
    args = parser.parse_args()
    bank_input = json.loads(Path(args.input).read_text(encoding="utf-8"))

    runtime.start()
    # Allow the local Dapr sidecar to discover the workflow runtime.
    sleep(10)
    try:
        client = wf.DaprWorkflowClient()
        # schedule_new_workflow creates a fresh instance ID for each invocation.
        instance_id = client.schedule_new_workflow(
            workflow=vacuum_tube_bank_workflow,
            input=bank_input,
        )
        print(f"Workflow instance ID: {instance_id}", flush=True)

        state = client.wait_for_workflow_completion(instance_id, timeout_in_seconds=180)
        if state is None:
            raise TimeoutError("workflow did not complete within 180 seconds")

        status = getattr(state.runtime_status, "name", str(state.runtime_status))
        print(f"Workflow status: {status}", flush=True)
        if status != "COMPLETED":
            raise RuntimeError(f"workflow did not complete successfully: {status}")
        if not state.serialized_output:
            raise RuntimeError("workflow completed without a serialized output")

        output = json.loads(state.serialized_output)
        print("Workflow output: " + json.dumps(output, ensure_ascii=False), flush=True)

        if args.keep_alive:
            print("Keeping app available for dashboard inspection; press Ctrl+C to stop.", flush=True)
            try:
                Event().wait()
            except KeyboardInterrupt:
                pass
    finally:
        runtime.shutdown()

    return 0


if __name__ == "__main__":
    raise SystemExit(main())
