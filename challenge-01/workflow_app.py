"""Dapr Workflow host for the Pneumatic Letter Tube challenge."""

import argparse
import json
import time
from pathlib import Path

import dapr.ext.workflow as wf

from pipeline import (
    assign_gift,
    check_nice_list,
    extract_wishes,
    pneumatic_letter_workflow,
)

runtime = wf.WorkflowRuntime()

# These registrations make each step a separately scheduled Dapr activity.
runtime.activity(name="extract_wishes")(extract_wishes)
runtime.activity(name="check_nice_list")(check_nice_list)
runtime.activity(name="assign_gift")(assign_gift)
runtime.workflow(name="pneumatic_letter_workflow")(pneumatic_letter_workflow)


def main() -> int:
    parser = argparse.ArgumentParser(description="Run one Challenge 01 letter workflow")
    parser.add_argument(
        "--input",
        default=str(Path(__file__).with_name("input.json")),
        help="JSON input file (defaults to the included challenge input)",
    )
    parser.add_argument(
        "--startup-wait",
        type=float,
        default=10,
        help="Seconds to let the Dapr workflow runtime register before scheduling",
    )
    parser.add_argument("--keep-alive", action="store_true", help="Keep the app and Dapr sidecar available for dashboard inspection")
    args = parser.parse_args()
    letter = json.loads(Path(args.input).read_text(encoding="utf-8"))

    runtime.start()
    try:
        time.sleep(args.startup_wait)
        client = wf.DaprWorkflowClient()
        instance_id = client.schedule_new_workflow(
            workflow=pneumatic_letter_workflow,
            input=letter,
        )
        print(f"Workflow instance ID: {instance_id}", flush=True)
        state = client.wait_for_workflow_completion(
            instance_id,
            timeout_in_seconds=120,
        )
        if state is None:
            raise TimeoutError("workflow did not reach a terminal state before the timeout")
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
                while True:
                    time.sleep(60)
            except KeyboardInterrupt:
                pass
    finally:
        runtime.shutdown()
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
