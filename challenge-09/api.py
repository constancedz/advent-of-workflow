"""Loopback-only HTTP API for exact-version workflow scheduling and events."""

import json
import logging
import uuid
from http import HTTPStatus
from urllib.parse import quote

from workflow import REGION_LEGS

LOG = logging.getLogger(__name__)
MAX_BODY_BYTES = 64 * 1024
WORKFLOW_NAMES = {"v1": "route-planner-v1", "v2": "route-planner-v2"}


class ApiError(Exception):
    def __init__(self, status, message):
        super().__init__(message)
        self.status = status
        self.message = message


def validate_route_input(payload):
    if not isinstance(payload, dict):
        raise ValueError("input must be a JSON object")
    route_id = payload.get("routeId")
    regions = payload.get("regions")
    if not isinstance(route_id, str) or not route_id.strip():
        raise ValueError("routeId must be a non-empty string")
    if not isinstance(regions, list) or not regions:
        raise ValueError("regions must be a non-empty list")
    if any(not isinstance(region, str) or region not in REGION_LEGS for region in regions):
        raise ValueError("regions may contain only north, east, south, and west")
    return {"routeId": route_id.strip(), "regions": list(regions)}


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


def _state_or_404(client, instance_id):
    state = client.get_workflow_state(instance_id=instance_id)
    if state is None:
        raise ApiError(404, "workflow instance not found")
    return state


def _event_summary(event):
    event_type = getattr(event, "event_type", None)
    return {
        "eventId": getattr(event, "event_id", None),
        "eventType": getattr(event_type, "name", str(event_type) if event_type is not None else None),
        "name": getattr(event, "name", None),
        "rerunnable": bool(getattr(event, "is_rerunnable", False)),
    }


def dispatch(method, path, payload, client, base_url="http://127.0.0.1:8000"):
    """Route a request and return (status, JSON body, extra headers)."""
    method = method.upper()
    parts = [part for part in path.strip("/").split("/") if part]

    if method == "GET" and parts == ["healthz"]:
        return 200, {"status": "ready"}, []

    if method == "POST" and parts == ["instances"]:
        if not isinstance(payload, dict) or payload.get("version") not in WORKFLOW_NAMES:
            raise ApiError(400, "version must be 'v1' or 'v2'")
        try:
            route_input = validate_route_input(payload.get("input"))
        except ValueError as exc:
            raise ApiError(400, str(exc)) from exc
        version = payload["version"]
        workflow_name = WORKFLOW_NAMES[version]
        instance_id = str(uuid.uuid4())
        scheduled_id = client.schedule_new_workflow(
            workflow=workflow_name,
            input=route_input,
            instance_id=instance_id,
        )
        status_url = f"{base_url.rstrip('/')}/instances/{quote(str(scheduled_id), safe='')}"
        return 202, {
            "instanceId": scheduled_id,
            "version": version,
            "workflowName": workflow_name,
            "statusUrl": status_url,
        }, [("Location", status_url)]

    if len(parts) == 2 and parts[0] == "instances":
        instance_id = parts[1]
        if method == "GET":
            state = _state_or_404(client, instance_id)
            return 200, _status_payload(state, instance_id), []

    if len(parts) == 3 and parts[0] == "instances":
        instance_id, action = parts[1], parts[2]
        if method == "GET" and action == "history":
            _state_or_404(client, instance_id)
            history = client.get_workflow_history(instance_id)
            return 200, {
                "instanceId": instance_id,
                "events": [_event_summary(item) for item in history],
            }, []

    if len(parts) == 4 and parts[0] == "instances" and parts[2] == "events":
        instance_id, event_name = parts[1], parts[3]
        if method == "POST" and event_name == "dispatch":
            _state_or_404(client, instance_id)
            if payload not in (None, {}):
                raise ApiError(400, "dispatch event must have an empty payload")
            client.raise_workflow_event(instance_id=instance_id, event_name="dispatch")
            return 202, {"instanceId": instance_id, "event": "dispatch"}, []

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
    """Build a WSGI app. run.py binds it to loopback only."""
    def application(environ, start_response):
        try:
            method = environ.get("REQUEST_METHOD", "GET")
            payload = _read_json(environ) if method.upper() in {"POST", "PUT", "PATCH"} else None
            scheme = environ.get("wsgi.url_scheme", "http")
            host = environ.get("SERVER_NAME", "127.0.0.1")
            port = environ.get("SERVER_PORT", "8000")
            status, body, extra_headers = dispatch(
                method, environ.get("PATH_INFO", "/"), payload, client,
                f"{scheme}://{host}:{port}",
            )
        except ApiError as exc:
            status, body, extra_headers = exc.status, {"error": exc.message}, []
        except Exception:
            LOG.exception("Dapr workflow API request failed")
            status, body, extra_headers = 500, {"error": "workflow operation failed"}, []

        encoded = json.dumps(body, ensure_ascii=False, separators=(",", ":")).encode("utf-8")
        headers = [("Content-Type", "application/json; charset=utf-8"),
                   ("Content-Length", str(len(encoded)))] + extra_headers
        start_response(f"{status} {HTTPStatus(status).phrase}", headers)
        return [encoded]

    return application
