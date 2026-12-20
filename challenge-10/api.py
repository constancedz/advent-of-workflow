"""Loopback-only endpoint that runs and verifies the Challenge 10 batch."""

import json
import uuid
from http import HTTPStatus

from workflow import (
    PARENT_WORKFLOW_NAME,
    expected_batch_output,
    normalize_batch_input,
)

MAX_BODY_BYTES = 64 * 1024


class ApiError(Exception):
    def __init__(self, status, message):
        super().__init__(message)
        self.status = status
        self.message = message


def _status_name(state):
    value = getattr(state, "runtime_status", "UNKNOWN")
    return str(getattr(value, "name", value)).rsplit(".", 1)[-1].upper()


def _serialized_output(state):
    raw = getattr(state, "serialized_output", None)
    if raw in (None, "", b""):
        return None
    try:
        return json.loads(raw)
    except (TypeError, json.JSONDecodeError):
        return raw.decode("utf-8") if isinstance(raw, bytes) else str(raw)


def dispatch(method, path, payload, client):
    """Dispatch a local request and return (status, JSON body)."""
    method = method.upper()
    path = path.rstrip("/") or "/"
    if method == "GET" and path == "/healthz":
        return 200, {"status": "ready"}
    if method != "POST" or path != "/run":
        raise ApiError(404, "endpoint not found")

    try:
        batch = normalize_batch_input(payload)
    except ValueError as exc:
        raise ApiError(400, str(exc)) from exc

    instance_id = str(uuid.uuid4())
    scheduled_id = client.schedule_new_workflow(
        workflow=PARENT_WORKFLOW_NAME,
        input=batch,
        instance_id=instance_id,
    )
    try:
        state = client.wait_for_workflow_completion(
            scheduled_id,
            timeout_in_seconds=120,
        )
    except TimeoutError as exc:
        raise ApiError(504, "workflow did not finish within 120 seconds") from exc

    status = _status_name(state)
    output = _serialized_output(state)
    if status != "COMPLETED":
        raise ApiError(500, f"workflow finished with status {status}")
    expected = expected_batch_output(batch)
    if output != expected:
        raise ApiError(500, "completed workflow output did not match the expected batch totals")
    return 200, {"instanceId": scheduled_id, "status": status, "output": output}


def _read_json(environ):
    try:
        length = int(environ.get("CONTENT_LENGTH", "0") or "0")
    except (TypeError, ValueError) as exc:
        raise ApiError(400, "invalid Content-Length") from exc
    if length < 0:
        raise ApiError(400, "invalid Content-Length")
    if length > MAX_BODY_BYTES:
        raise ApiError(413, "request body is too large")
    raw = environ["wsgi.input"].read(length) if length else b""
    if not raw:
        return None
    try:
        return json.loads(raw.decode("utf-8"))
    except (UnicodeDecodeError, json.JSONDecodeError) as exc:
        raise ApiError(400, "request body must be valid JSON") from exc


def create_app(client):
    """Build a WSGI app; run.py binds it to loopback only."""
    def application(environ, start_response):
        try:
            method = environ.get("REQUEST_METHOD", "GET")
            payload = _read_json(environ) if method.upper() in {"POST", "PUT", "PATCH"} else None
            status, body = dispatch(method, environ.get("PATH_INFO", "/"), payload, client)
        except ApiError as exc:
            status, body = exc.status, {"error": exc.message}
        except Exception:
            status, body = 500, {"error": "workflow operation failed; inspect the worker log"}

        encoded = json.dumps(body, ensure_ascii=False, separators=(",", ":")).encode("utf-8")
        headers = [
            ("Content-Type", "application/json; charset=utf-8"),
            ("Content-Length", str(len(encoded))),
        ]
        start_response(f"{status} {HTTPStatus(status).phrase}", headers)
        return [encoded]

    return application
