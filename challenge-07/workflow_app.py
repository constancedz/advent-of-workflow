"""Dapr Workflow host for Challenge 07: Sleigh Bay Rollback."""

import argparse
import json
from pathlib import Path
from threading import Event
from time import sleep

import dapr.ext.workflow as wf

from sleigh_bay import (
    assign_pilot,
    release_sleigh_bay,
    release_stock,
    release_wrapping_line,
    reserve_sleigh_bay,
    reserve_stock,
    reserve_wrapping_line,
    sleigh_bay_rollback_workflow as build_workflow,
)

runtime = wf.WorkflowRuntime()
runtime.activity(name="reserve-stock")(reserve_stock)
runtime.activity(name="reserve-wrapping-line")(reserve_wrapping_line)
runtime.activity(name="reserve-sleigh-bay")(reserve_sleigh_bay)
runtime.activity(name="assign-pilot")(assign_pilot)
runtime.activity(name="release-stock")(release_stock)
runtime.activity(name="release-wrapping-line")(release_wrapping_line)
runtime.activity(name="release-sleigh-bay")(release_sleigh_bay)


def sleigh_bay_rollback_workflow(ctx, booking: dict):
    """Registered workflow entry point with SDK retry policy support."""
    return (yield from build_workflow(ctx, booking, wf))


runtime.workflow(name="sleigh_bay_rollback_workflow")(sleigh_bay_rollback_workflow)


def main() -> int:
    parser = argparse.ArgumentParser(description="Run Challenge 07 Sleigh Bay Rollback")
    parser.add_argument("--input", default=str(Path(__file__).with_name("input.json")))
    parser.add_argument(
        "--keep-alive",
        action="store_true",
        help="Keep the app available while inspecting the dashboard",
    )
    args = parser.parse_args()
    booking = json.loads(Path(args.input).read_text(encoding="utf-8"))

    runtime.start()
    # Give the local sidecar time to discover the workflow runtime.
    sleep(5)
    try:
        client = wf.DaprWorkflowClient()
        instance_id = client.schedule_new_workflow(
            workflow=sleigh_bay_rollback_workflow,
            input=booking,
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
