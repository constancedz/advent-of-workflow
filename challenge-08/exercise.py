"""Drive the required HTTP API sequence and save truthful run notes/output.

This deliberately stops before purge so the operator can capture both dashboard
Event History screenshots first. Purge is a separate explicit invocation.
"""

import argparse
import json
import time
from pathlib import Path
from urllib.error import HTTPError, URLError
from urllib.request import Request, urlopen

HERE = Path(__file__).resolve().parent


class ExerciseError(RuntimeError):
    pass


def api_call(base_url, method, path, body=None, timeout=10):
    raw = None if body is None else json.dumps(body).encode("utf-8")
    headers = {} if raw is None else {"Content-Type": "application/json"}
    request = Request(base_url.rstrip("/") + path, data=raw, headers=headers, method=method)
    try:
        with urlopen(request, timeout=timeout) as response:
            content = response.read()
            status = response.status
    except HTTPError as exc:
        content = exc.read()
        try:
            detail = json.loads(content.decode("utf-8"))
        except Exception:
            detail = content.decode("utf-8", "replace")
        raise ExerciseError(f"{method} {path} returned HTTP {exc.code}: {detail}") from exc
    except URLError as exc:
        raise ExerciseError(f"Cannot reach the workflow API at {base_url}: {exc.reason}") from exc
    try:
        payload = json.loads(content.decode("utf-8")) if content else {}
    except (UnicodeDecodeError, json.JSONDecodeError) as exc:
        raise ExerciseError(f"{method} {path} returned invalid JSON") from exc
    return status, payload


def record_call(record, method, path, body, status, response):
    item = {"method": method, "path": path, "body": body, "httpStatus": status}
    if response:
        item["response"] = response
    record.setdefault("calls", []).append(item)


def write_record(path, record):
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(json.dumps(record, indent=2, ensure_ascii=False) + "\n", encoding="utf-8")


def call(record, base_url, method, path, body=None):
    status, response = api_call(base_url, method, path, body)
    record_call(record, method, path, body, status, response)
    return response


def poll_history(record, base_url, instance_id, predicate, timeout_seconds, interval):
    path = f"/launches/{instance_id}/history"
    end = time.monotonic() + timeout_seconds
    latest = {"events": []}
    while time.monotonic() < end:
        latest = call(record, base_url, "GET", path)
        if predicate(latest.get("events", [])):
            return latest
        time.sleep(interval)
    raise ExerciseError(f"Timed out waiting for workflow history at {path}")


def poll_completed(record, base_url, instance_id, timeout_seconds, interval):
    path = f"/launches/{instance_id}"
    end = time.monotonic() + timeout_seconds
    latest = {}
    while time.monotonic() < end:
        latest = call(record, base_url, "GET", path)
        status = str(latest.get("status", "")).upper()
        if status == "COMPLETED":
            return latest
        if status in {"FAILED", "TERMINATED", "STALLED"}:
            raise ExerciseError(f"Workflow {instance_id} ended with status {status}: {latest}")
        time.sleep(interval)
    raise ExerciseError(f"Timed out waiting for workflow {instance_id}; last status: {latest}")


def run_terminate_smoke(record, base_url, timeout_seconds, interval):
    """Exercise terminate and purge on a separate disposable, running instance."""
    smoke_input = {
        "missionId": "XMAS-26-TERMINATE-CHECK",
        "stages": ["pre-terminate", "hold-open"],
        "holdSeconds": 120,
    }
    start = call(record, base_url, "POST", "/launches", smoke_input)
    instance_id = start["instanceId"]
    poll_history(
        record, base_url, instance_id,
        lambda events: any(e.get("eventType") == "TIMER_CREATED" for e in events),
        timeout_seconds, interval,
    )
    call(record, base_url, "POST", f"/launches/{instance_id}/terminate")
    end = time.monotonic() + timeout_seconds
    latest = {}
    while time.monotonic() < end:
        latest = call(record, base_url, "GET", f"/launches/{instance_id}")
        status = str(latest.get("status", "")).upper()
        if status == "TERMINATED":
            break
        if status in {"COMPLETED", "FAILED", "STALLED"}:
            raise ExerciseError(f"Terminate check instance {instance_id} ended unexpectedly as {status}: {latest}")
        time.sleep(interval)
    else:
        raise ExerciseError(f"Timed out waiting for terminate check {instance_id}: {latest}")
    call(record, base_url, "POST", f"/launches/{instance_id}/purge")
    record["instances"]["terminateSmoke"] = instance_id
    record["submissionNotes"].append(
        f"Separate disposable launch {instance_id}: waited for a durable timer, POST /launches/{instance_id}/terminate, polled GET until TERMINATED, then POST /launches/{instance_id}/purge."
    )


def run_sequence(base_url, input_path, record_path, timeout_seconds, interval):
    if record_path.exists():
        raise ExerciseError(f"Run record already exists: {record_path}. Choose a new --record path; existing evidence was not overwritten.")
    launch_input = json.loads(input_path.read_text(encoding="utf-8"))
    if not isinstance(launch_input, dict):
        raise ExerciseError("Input file must contain a JSON object")
    stages = launch_input.get("stages")
    holds = launch_input.get("holdSeconds")
    if not isinstance(stages, list) or not stages:
        raise ExerciseError("Input must contain a non-empty stages array")
    if isinstance(holds, bool) or not isinstance(holds, int) or holds < 5:
        raise ExerciseError("Set holdSeconds to at least 5 so pause/resume can be observed during a durable hold")

    record = {
        "input": launch_input,
        "apiBaseUrl": base_url.rstrip("/"),
        "calls": [],
        "instances": {},
        "submissionNotes": [],
        "purged": False,
    }
    write_record(record_path, record)
    try:
        start = call(record, base_url, "POST", "/launches", launch_input)
        instance_id = start["instanceId"]
        record["instances"]["original"] = instance_id
        record["submissionNotes"].append(f"POST /launches with input from {input_path.name}; received instance {instance_id} and status URL {start.get('statusUrl')}.")
        write_record(record_path, record)

        call(record, base_url, "GET", f"/launches/{instance_id}")
        first_timer = lambda events: any(e.get("eventType") == "TIMER_CREATED" for e in events)
        poll_history(record, base_url, instance_id, first_timer, timeout_seconds, interval)
        call(record, base_url, "POST", f"/launches/{instance_id}/pause")
        call(record, base_url, "POST", f"/launches/{instance_id}/resume")
        record["submissionNotes"].append(f"GET /launches/{instance_id} for status, then POST /pause and POST /resume while the first durable timer was pending.")

        stage_completions = lambda events: sum(e.get("eventType") == "CHILD_WORKFLOW_INSTANCE_COMPLETED" for e in events) >= len(stages)
        poll_history(record, base_url, instance_id, stage_completions, timeout_seconds, interval)
        call(record, base_url, "POST", f"/launches/{instance_id}/events/go-no-go", {"decision": "go"})
        original = poll_completed(record, base_url, instance_id, timeout_seconds, interval)
        record["instances"]["originalOutput"] = original.get("output")
        record["submissionNotes"].append(f"POST /launches/{instance_id}/events/go-no-go with decision go; polled GET /launches/{instance_id} until COMPLETED.")
        write_record(record_path, record)

        history = call(record, base_url, "GET", f"/launches/{instance_id}/history")
        timers = [e for e in history.get("events", []) if e.get("rerunnable") and e.get("eventType") == "TIMER_CREATED"]
        if not timers:
            raise ExerciseError("No rerunnable TIMER_CREATED event was returned; original run is preserved and not purged")
        rerun_event = timers[-1]
        rerun = call(record, base_url, "POST", f"/launches/{instance_id}/rerun", {"eventId": rerun_event["eventId"]})
        rerun_id = rerun["instanceId"]
        record["instances"]["rerun"] = rerun_id
        record["submissionNotes"].append(f"GET /launches/{instance_id}/history; POST /launches/{instance_id}/rerun with rerunnable timer eventId {rerun_event['eventId']}; new instance {rerun_id}.")
        write_record(record_path, record)

        # Dapr stores early external events and dispatches them when the workflow waits.
        call(record, base_url, "GET", f"/launches/{rerun_id}")
        call(record, base_url, "POST", f"/launches/{rerun_id}/events/go-no-go", {"decision": "go"})
        rerun_output = poll_completed(record, base_url, rerun_id, timeout_seconds, interval)
        record["instances"]["rerunOutput"] = rerun_output.get("output")
        record["submissionNotes"].append(f"POST /launches/{rerun_id}/events/go-no-go with decision go; polled GET /launches/{rerun_id} until COMPLETED.")
        call(record, base_url, "GET", f"/launches/{rerun_id}/history")
        record["submissionNotes"].append("Captured original and rerun history via GET endpoints; save both Dev Dashboard Event History screenshots before purging either instance.")
        write_record(record_path, record)

        # Terminating an evidence run would prevent its successful completion, so
        # prove this endpoint on a separate disposable instance instead.
        run_terminate_smoke(record, base_url, timeout_seconds, interval)
        write_record(record_path, record)

        print(json.dumps({
            "record": str(record_path),
            "originalInstanceId": instance_id,
            "originalOutput": original.get("output"),
            "rerunInstanceId": rerun_id,
            "rerunOutput": rerun_output.get("output"),
            "terminateSmokeInstanceId": record["instances"]["terminateSmoke"],
            "purged": False,
            "submissionNotes": record["submissionNotes"],
            "next": "Capture both Dev Dashboard Event History screenshots, then run this script with --purge --confirm-purge.",
        }, indent=2, ensure_ascii=False))
        return record
    except Exception as exc:
        record["error"] = str(exc)
        write_record(record_path, record)
        raise


def purge_record(base_url, record_path, confirmed):
    if not confirmed:
        raise ExerciseError("Purging removes history. After saving both screenshots, rerun with --purge --confirm-purge")
    record = json.loads(record_path.read_text(encoding="utf-8"))
    for label in ("original", "rerun"):
        instance_id = record.get("instances", {}).get(label)
        if not instance_id:
            raise ExerciseError(f"Run record has no {label} instance ID")
        response = call(record, base_url, "POST", f"/launches/{instance_id}/purge")
        record["submissionNotes"].append(f"POST /launches/{instance_id}/purge; response {response}.")
        write_record(record_path, record)
    record["purged"] = True
    write_record(record_path, record)
    print(f"Purged both recorded instances. Notes are in {record_path}.")
    return record


def main():
    parser = argparse.ArgumentParser(description="Exercise Mission Control through its HTTP API")
    parser.add_argument("--api", default="http://127.0.0.1:8000", help="API base URL")
    parser.add_argument("--input", type=Path, default=HERE / "input.json")
    parser.add_argument("--record", type=Path, default=HERE / "run-record.json")
    parser.add_argument("--timeout", type=int, default=300, help="seconds to wait for each workflow milestone")
    parser.add_argument("--interval", type=float, default=0.5, help="status/history polling interval")
    parser.add_argument("--purge", action="store_true", help="purge both recorded instances after screenshots are saved")
    parser.add_argument("--confirm-purge", action="store_true", help="explicitly confirm the screenshot-first purge")
    args = parser.parse_args()
    try:
        if args.purge:
            purge_record(args.api, args.record, args.confirm_purge)
        else:
            run_sequence(args.api, args.input, args.record, args.timeout, args.interval)
    except (ExerciseError, OSError, json.JSONDecodeError, KeyError) as exc:
        parser.exit(1, f"Error: {exc}\n")


if __name__ == "__main__":
    main()
