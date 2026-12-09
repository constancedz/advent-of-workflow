"""Dapr Workflow host for Challenge 05: The District Relay."""

import argparse
import json
from pathlib import Path
from threading import Event
from time import sleep

import dapr.ext.workflow as wf

from district_relay import (
    allocate_capacity,
    district_plan_workflow,
    load_roster,
    seal_manifest,
    station_plan_workflow,
)

runtime = wf.WorkflowRuntime()
runtime.activity(name="load-roster")(load_roster)
runtime.activity(name="allocate-capacity")(allocate_capacity)
runtime.activity(name="seal-manifest")(seal_manifest)
runtime.workflow(name="district_plan_workflow")(district_plan_workflow)
runtime.workflow(name="station_plan_workflow")(station_plan_workflow)


def main() -> int:
    parser = argparse.ArgumentParser(description="Run Challenge 05 District Relay")
    parser.add_argument("--input", default=str(Path(__file__).with_name("input.json")))
    parser.add_argument(
        "--keep-alive",
        action="store_true",
        help="Keep the app available while inspecting the dashboard",
    )
    args = parser.parse_args()
    plan_input = json.loads(Path(args.input).read_text(encoding="utf-8"))

    runtime.start()
    # Match the existing app's sidecar discovery pause before scheduling.
    sleep(10)
    try:
        client = wf.DaprWorkflowClient()
        instance_id = client.schedule_new_workflow(
            workflow=station_plan_workflow,
            input=plan_input,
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
