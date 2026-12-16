"""Small local HTTP API for starting and managing Dapr workflow instances."""

import json
import logging
from http import HTTPStatus
from urllib.parse import quote

from launch_workflow import GO_NO_GO_EVENT, launch_workflow, validate_launch_input

LOG = logging.getLogger(__name__)
MAX_BODY_BYTES = 64 * 1024
TERMINAL_STATUSES = {"COMPLETED", "FAILED", "TERMINATED"}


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
    if raw in (None, ""):
        return None
    try:
        return json.loads(raw)
    except (TypeError, json.JSONDecodeError):
        return raw.decode("utf-8") if isinstance(raw, bytes) else str(raw)


def _state_or_404(client, instance_id):
    state = client.get_workflow_state(instance_id=instance_id)
    if state is None:
        raise ApiError(404, "workflow instance not found")
    return state


def _status_payload(state, instance_id):
    result = {"instanceId": instance_id, "status": _status_name(state)}
    output = _serialized_output(state)
    if output is not None:
        result["output"] = output
    for attr, key in (("created_at", "createdAt"), ("last_updated_at", "lastUpdatedAt")):
        value = getattr(state, attr, None)
        if value is not None:
            result[key] = value.isoformat() if hasattr(value, "isoformat") else str(value)
    return result


def _event_summary(event):
    event_type = getattr(event, "event_type", None)
    return {
        "eventId": getattr(event, "event_id", None),
        "eventType": getattr(event_type, "name", str(event_type) if event_type is not None else None),
        "name": getattr(event, "name", None),
        "rerunnable": bool(getattr(event, "is_rerunnable", False)),
    }


def dispatch(method, path, payload, client, base_url="http://127.0.0.1:8000"):
    """Route one request. Returns (status_code, JSON body, extra headers)."""
    method = method.upper()
    parts = [part for part in path.strip("/").split("/") if part]

    if method == "GET" and parts == ["healthz"]:
        return 200, {"status": "ready"}, []

    if method == "POST" and parts == ["launches"]:
        try:
            launch_input = validate_launch_input(payload)
        except ValueError as exc:
            raise ApiError(400, str(exc)) from exc
        instance_id = client.schedule_new_workflow(
            workflow=launch_workflow,
            input=launch_input,
        )
        status_url = f"{base_url.rstrip('/')}/launches/{quote(str(instance_id), safe='')}"
        return 202, {"instanceId": instance_id, "statusUrl": status_url}, [("Location", status_url)]

    if len(parts) == 2 and parts[0] == "launches":
        instance_id = parts[1]
        if method == "GET":
            state = _state_or_404(client, instance_id)
            return 200, _status_payload(state, instance_id), []
        if method == "DELETE":
            _state_or_404(client, instance_id)
            client.purge_workflow(instance_id=instance_id)
            return 200, {"instanceId": instance_id, "purged": True}, []

    if len(parts) == 3 and parts[0] == "launches":
        instance_id, action = parts[1], parts[2]
        if method == "GET" and action == "history":
            _state_or_404(client, instance_id)
            history = client.get_workflow_history(instance_id)
            return 200, {"instanceId": instance_id, "events": [_event_summary(item) for item in history]}, []
        if method == "POST" and action in {"pause", "resume", "terminate", "purge"}:
            _state_or_404(client, instance_id)
            operations = {
                "pause": client.pause_workflow,
                "resume": client.resume_workflow,
                "terminate": client.terminate_workflow,
                "purge": client.purge_workflow,
            }
            operations[action](instance_id=instance_id)
            response = {"instanceId": instance_id, "operation": action}
            if action == "purge":
                response["purged"] = True
            return 200, response, []
        if method == "POST" and action == "rerun":
            state = _state_or_404(client, instance_id)
            if _status_name(state) not in TERMINAL_STATUSES:
                raise ApiError(409, "workflow must be finished before it can be rerun")
            if not isinstance(payload, dict):
                raise ApiError(400, "request body must include eventId")
            requested_id = payload.get("eventId")
            if isinstance(requested_id, bool) or not isinstance(requested_id, (int, str)) or str(requested_id).strip() == "":
                raise ApiError(400, "eventId must be an event ID from this instance's history")
            history = client.get_workflow_history(instance_id)
            selected = next(
                (event for event in history
                 if str(getattr(event, "event_id", "")) == str(requested_id)
                 and bool(getattr(event, "is_rerunnable", False))),
                None,
            )
            if selected is None:
                raise ApiError(404, "rerunnable event not found")
            new_instance_id = client.rerun_workflow_from_event(
                instance_id,
                selected.event_id,
            )
            status_url = f"{base_url.rstrip('/')}/launches/{quote(str(new_instance_id), safe='')}"
            return 202, {
                "sourceInstanceId": instance_id,
                "instanceId": new_instance_id,
                "statusUrl": status_url,
            }, [("Location", status_url)]

    if method == "POST" and len(parts) == 4 and parts[0] == "launches" and parts[2:] == ["events", GO_NO_GO_EVENT]:
        instance_id = parts[1]
        _state_or_404(client, instance_id)
        if not isinstance(payload, dict) or payload.get("decision") not in ("go", "no-go"):
            raise ApiError(400, "decision must be 'go' or 'no-go'")
        client.raise_workflow_event(
            instance_id=instance_id,
            event_name=GO_NO_GO_EVENT,
            data={"decision": payload["decision"]},
        )
        return 202, {"instanceId": instance_id, "event": GO_NO_GO_EVENT, "decision": payload["decision"]}, []

    raise ApiError(404, "endpoint not found")


def _read_json(environ):
    raw_length = environ.get("CONTENT_LENGTH", "0") or "0"
    try:
        length = int(raw_length)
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
    """Build a WSGI app around a DaprWorkflowClient (bound to loopback by run.py)."""
    def application(environ, start_response):
        try:
            method = environ.get("REQUEST_METHOD", "GET")
            payload = _read_json(environ) if method.upper() in {"POST", "PUT", "PATCH"} else None
            scheme = environ.get("wsgi.url_scheme", "http")
            host = environ.get("SERVER_NAME", "127.0.0.1")
            port = environ.get("SERVER_PORT", "8000")
            base_url = f"{scheme}://{host}:{port}"
            status_code, body, extra_headers = dispatch(
                method, environ.get("PATH_INFO", "/"), payload, client, base_url
            )
        except ApiError as exc:
            status_code, body, extra_headers = exc.status, {"error": exc.message}, []
        except Exception:
            LOG.exception("Dapr workflow API request failed")
            status_code, body, extra_headers = 500, {"error": "workflow operation failed"}, []

        encoded = json.dumps(body, ensure_ascii=False, separators=(",", ":")).encode("utf-8")
        headers = [("Content-Type", "application/json; charset=utf-8"), ("Content-Length", str(len(encoded)))] + extra_headers
        start_response(f"{status_code} {HTTPStatus(status_code).phrase}", headers)
        return [encoded]

    return application
