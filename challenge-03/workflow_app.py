"""Dapr Workflow host for Challenge 03: The Nice List Terminal."""

import argparse
import json
from pathlib import Path
from threading import Event
from time import sleep

import dapr.ext.workflow as wf

from nice_list import nice_list_workflow, score_conduct

runtime = wf.WorkflowRuntime()
runtime.activity(name="score-conduct")(score_conduct)
runtime.workflow(name="nice_list_workflow")(nice_list_workflow)


def main() -> int:
    parser = argparse.ArgumentParser(description="Run Challenge 03 Nice List workflow")
    parser.add_argument("--mode", choices=("operator", "timeout"), required=True)
    parser.add_argument("--input", default=str(Path(__file__).with_name("input.json")))
    parser.add_argument(
        "--keep-alive",
        action="store_true",
        help="Keep the app available while inspecting the dashboard",
    )
    args = parser.parse_args()
    child_record = json.loads(Path(args.input).read_text(encoding="utf-8"))

    runtime.start()
    sleep(10)  # allow the workflow runtime to accept client requests
    try:
        client = wf.DaprWorkflowClient()
        instance_id = client.schedule_new_workflow(
            workflow=nice_list_workflow,
            input=child_record,
        )
        print(f"Workflow instance ID: {instance_id}", flush=True)

        if args.mode == "operator":
            # Give the workflow time to reach its durable event wait before signaling.
            sleep(2)
            # Dapr records a late event in the instance history and delivers it to the wait.
            client.raise_workflow_event(
                instance_id=instance_id,
                event_name="verdict",
                data={"verdict": "naughty"},
            )
            print('Raised verdict event: {"verdict": "naughty"}', flush=True)
        else:
            print("No verdict event sent; the durable timer will decide.", flush=True)

        state = client.wait_for_workflow_completion(instance_id, timeout_in_seconds=120)
        if state is None:
            raise TimeoutError("workflow did not reach a terminal state within 120 seconds")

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
