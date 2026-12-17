"""Run Challenge 09 in two phases across a real v1-to-v2 app restart."""

import argparse
import json
import sys
import time
from datetime import datetime
from pathlib import Path
from urllib.error import HTTPError, URLError
from urllib.request import Request, urlopen

ROOT = Path(__file__).resolve().parent
API = "http://127.0.0.1:8000"
RECORD = ROOT / "run-record.json"
TERMINAL = {"COMPLETED", "FAILED", "TERMINATED"}


def now():
    return datetime.now().astimezone().isoformat(timespec="seconds")


def request(method, path, payload=None):
    body = None if payload is None else json.dumps(payload).encode("utf-8")
    headers = {"Content-Type": "application/json"} if body is not None else {}
    req = Request(API + path, data=body, headers=headers, method=method)
    try:
        with urlopen(req, timeout=15) as response:
            raw = response.read()
    except HTTPError as exc:
        detail = exc.read().decode("utf-8", errors="replace")
        raise RuntimeError(f"HTTP {exc.code} for {path}: {detail}") from exc
    except URLError as exc:
        raise RuntimeError(f"Could not reach {API}: {exc.reason}") from exc
    return json.loads(raw) if raw else None


def save(record):
    RECORD.write_text(json.dumps(record, indent=2, ensure_ascii=False) + "\n", encoding="utf-8")


def load_record():
    if not RECORD.exists():
        raise RuntimeError("No run record. Complete the start-v1 phase first.")
    return json.loads(RECORD.read_text(encoding="utf-8"))


def wait_for_running(instance_id, timeout=30):
    deadline = time.monotonic() + timeout
    while time.monotonic() < deadline:
        state = request("GET", f"/instances/{instance_id}")
        if state["status"] == "RUNNING":
            return state
        if state["status"] in TERMINAL:
            raise RuntimeError(f"v1 finished unexpectedly before dispatch: {state['status']}")
        time.sleep(0.5)
    raise TimeoutError(f"workflow {instance_id} did not reach RUNNING")


def wait_for_completion(instance_id, timeout=90):
    deadline = time.monotonic() + timeout
    while time.monotonic() < deadline:
        state = request("GET", f"/instances/{instance_id}")
        if state["status"] in TERMINAL:
            return state
        time.sleep(0.5)
    raise TimeoutError(f"workflow {instance_id} did not finish within {timeout}s")


def start_v1():
    if RECORD.exists():
        raise RuntimeError(f"{RECORD.name} already exists; keep it, or move it before a fresh run")
    source_input = json.loads((ROOT / "input.json").read_text(encoding="utf-8"))
    created = request("POST", "/instances", {"version": "v1", "input": source_input})
    running = wait_for_running(created["instanceId"])
    record = {
        "challenge": "09",
        "input": source_input,
        "v1": {
            "instanceId": created["instanceId"],
            "workflowName": created["workflowName"],
            "startedAt": now(),
            "statusBeforeRestart": running["status"],
        },
        "note": "v1 started and left waiting for dispatch; restart not yet recorded.",
    }
    save(record)
    print(json.dumps({"phase": "v1 waiting", **created, "record": RECORD.name}, indent=2))
    print("Leave this instance untouched while the app is stopped and restarted with v1 and v2 registered.")


def finish_after_restart():
    record = load_record()
    if not record.get("v1", {}).get("instanceId"):
        raise RuntimeError("The run record has no v1 instance ID")

    # This checks that the old instance survived the app restart and is still in flight.
    v1_id = record["v1"]["instanceId"]
    v1_state = request("GET", f"/instances/{v1_id}")
    if v1_state["status"] != "RUNNING":
        raise RuntimeError(f"Expected the pre-restart v1 instance to be RUNNING, got {v1_state['status']}")

    input_data = record["input"]
    v2 = request("POST", "/instances", {"version": "v2", "input": input_data})
    record["v2"] = {
        "instanceId": v2["instanceId"],
        "workflowName": v2["workflowName"],
        "startedAt": now(),
    }
    dispatch_at = now()
    record["dispatchAt"] = dispatch_at

    for instance_id in (v1_id, v2["instanceId"]):
        request("POST", f"/instances/{instance_id}/events/dispatch")

    v1_done = wait_for_completion(v1_id)
    v2_done = wait_for_completion(v2["instanceId"])
    expected_legs = sum({"north": 4, "east": 3, "south": 5, "west": 2}[r]
                        for r in input_data["regions"])
    for label, state, version in (("v1", v1_done, "v1"), ("v2", v2_done, "v2")):
        output = state.get("output")
        if state["status"] != "COMPLETED" or not isinstance(output, dict):
            raise RuntimeError(f"{label} did not complete successfully: {state}")
        if output.get("version") != version or output.get("totalLegs") != expected_legs:
            raise RuntimeError(f"{label} output did not match the challenge rules: {output}")

    record["v1"]["output"] = v1_done["output"]
    record["v1"]["status"] = v1_done["status"]
    record["v1"]["history"] = request("GET", f"/instances/{v1_id}/history")["events"]
    record["v2"]["output"] = v2_done["output"]
    record["v2"]["status"] = v2_done["status"]
    record["v2"]["history"] = request("GET", f"/instances/{v2['instanceId']}/history")["events"]
    record["note"] = (
        f"v1 instance {v1_id} was started at {record['v1']['startedAt']} and left waiting for dispatch. "
        f"After the app restart with v1 and v2 registered, dispatch was sent to both instances at {dispatch_at}."
    )
    save(record)

    print("Verified outputs:")
    print(json.dumps({"v1": record["v1"]["output"], "v2": record["v2"]["output"]}, indent=2))
    print(f"Run record saved as {RECORD.name}. Keep both instances for dashboard screenshots.")
    print("Capture each instance's Event History in the Dapr Dev Dashboard before any purge.")


def main():
    parser = argparse.ArgumentParser(description="Challenge 09 two-phase evidence helper")
    parser.add_argument("phase", choices=("start-v1", "finish"))
    parser.add_argument(
        "--after-restart", action="store_true",
        help="confirm the app was restarted with both versions registered before finish",
    )
    args = parser.parse_args()
    try:
        if args.phase == "start-v1":
            start_v1()
        else:
            if not args.after_restart:
                raise RuntimeError("Finish only after restarting the worker with --versions v1 v2; then pass --after-restart")
            finish_after_restart()
    except (RuntimeError, TimeoutError, OSError, json.JSONDecodeError) as exc:
        print(f"ERROR: {exc}", file=sys.stderr)
        return 1
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
