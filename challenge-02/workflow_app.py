"""Dapr Workflow host for Challenge 02: Assembly Bay Seven."""

import argparse
import json
import time
from pathlib import Path

import dapr.ext.workflow as wf

from pipeline import assembly_bay_workflow, manufacture

runtime = wf.WorkflowRuntime()
runtime.activity(name="manufacture")(manufacture)
runtime.workflow(name="assembly_bay_workflow")(assembly_bay_workflow)


def main() -> int:
    parser = argparse.ArgumentParser(description="Run Challenge 02 crate assembly workflow")
    parser.add_argument("--input", default=str(Path(__file__).with_name("input.json")))
    parser.add_argument("--startup-wait", type=float, default=10)
    parser.add_argument("--keep-alive", action="store_true", help="Keep app available while inspecting dashboard")
    args = parser.parse_args()
    crate = json.loads(Path(args.input).read_text(encoding="utf-8"))

    runtime.start()
    try:
        time.sleep(args.startup_wait)
        client = wf.DaprWorkflowClient()
        instance_id = client.schedule_new_workflow(
            workflow=assembly_bay_workflow,
            input=crate,
        )
        print(f"Workflow instance ID: {instance_id}", flush=True)
        state = client.wait_for_workflow_completion(instance_id, timeout_in_seconds=120)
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
