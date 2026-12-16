import io
import json
import unittest
from types import SimpleNamespace

from api import create_app


class FakeClient:
    def __init__(self):
        self.calls = []
        self.next_instance = "launch-123"
        self.state = SimpleNamespace(runtime_status="COMPLETED", serialized_output='{"status":"launched","stagesCompleted":4}')
        self.history = [
            SimpleNamespace(event_id=7, event_type=SimpleNamespace(name="CHILD_WORKFLOW_CREATED"), name="stage_child_workflow", is_rerunnable=True),
            SimpleNamespace(event_id=8, event_type=SimpleNamespace(name="EVENT_RAISED"), name="go-no-go", is_rerunnable=False),
        ]

    def schedule_new_workflow(self, **kwargs):
        self.calls.append(("schedule", kwargs))
        return self.next_instance

    def get_workflow_state(self, **kwargs):
        self.calls.append(("status", kwargs))
        return self.state

    def pause_workflow(self, **kwargs): self.calls.append(("pause", kwargs))
    def resume_workflow(self, **kwargs): self.calls.append(("resume", kwargs))
    def terminate_workflow(self, **kwargs): self.calls.append(("terminate", kwargs))
    def purge_workflow(self, **kwargs): self.calls.append(("purge", kwargs))
    def raise_workflow_event(self, **kwargs): self.calls.append(("event", kwargs))
    def get_workflow_history(self, instance_id):
        self.calls.append(("history", instance_id))
        return self.history
    def rerun_workflow_from_event(self, instance_id, event_id):
        self.calls.append(("rerun", instance_id, event_id))
        return "launch-456"


def request(app, method, path, body=None):
    raw = b"" if body is None else json.dumps(body).encode()
    environ = {
        "REQUEST_METHOD": method,
        "PATH_INFO": path,
        "CONTENT_LENGTH": str(len(raw)),
        "CONTENT_TYPE": "application/json",
        "SERVER_NAME": "127.0.0.1",
        "SERVER_PORT": "8000",
        "wsgi.url_scheme": "http",
        "wsgi.input": io.BytesIO(raw),
    }
    captured = {}
    def start_response(status, headers):
        captured["status"] = int(status.split()[0])
        captured["headers"] = dict(headers)
    result = b"".join(app(environ, start_response))
    return captured["status"], json.loads(result), captured["headers"]


class ApiTests(unittest.TestCase):
    def setUp(self):
        self.client = FakeClient()
        self.app = create_app(self.client)

    def test_start_returns_immediately_with_instance_id_and_status_url(self):
        status, body, headers = request(self.app, "POST", "/launches", {
            "missionId": "XMAS-26", "stages": ["fuel"], "holdSeconds": 30,
        })
        self.assertEqual(status, 202)
        self.assertEqual(body["instanceId"], "launch-123")
        self.assertEqual(body["statusUrl"], "http://127.0.0.1:8000/launches/launch-123")
        self.assertEqual(headers["Location"], body["statusUrl"])
        self.assertEqual(self.client.calls[0][0], "schedule")
        self.assertFalse(any(call[0] == "wait" for call in self.client.calls))

    def test_invalid_start_is_rejected(self):
        status, body, _ = request(self.app, "POST", "/launches", {"missionId": "x"})
        self.assertEqual(status, 400)
        self.assertIn("stages", body["error"])
        self.assertEqual(self.client.calls, [])

    def test_status_includes_workflow_output(self):
        status, body, _ = request(self.app, "GET", "/launches/launch-123")
        self.assertEqual(status, 200)
        self.assertEqual(body["status"], "COMPLETED")
        self.assertEqual(body["output"]["stagesCompleted"], 4)

    def test_management_routes_delegate_to_sdk_client(self):
        for action, expected in (("pause", "pause"), ("resume", "resume"),
                                 ("terminate", "terminate"), ("purge", "purge")):
            status, body, _ = request(self.app, "POST", f"/launches/launch-123/{action}")
            self.assertEqual(status, 200)
            self.assertEqual(body["operation"], action)
            self.assertIn((expected, {"instance_id": "launch-123"}), self.client.calls)
        status, body, _ = request(self.app, "POST", "/launches/launch-123/events/go-no-go", {"decision": "go"})
        self.assertEqual(status, 202)
        self.assertEqual(body["decision"], "go")
        self.assertIn(("event", {"instance_id": "launch-123", "event_name": "go-no-go", "data": {"decision": "go"}}), self.client.calls)

    def test_rerun_requires_terminal_instance_and_rerunnable_event(self):
        self.client.state.runtime_status = "RUNNING"
        status, body, _ = request(self.app, "POST", "/launches/launch-123/rerun", {"eventId": 7})
        self.assertEqual(status, 409)
        self.client.state.runtime_status = "COMPLETED"
        status, body, _ = request(self.app, "POST", "/launches/launch-123/rerun", {"eventId": 8})
        self.assertEqual(status, 404)
        status, body, _ = request(self.app, "POST", "/launches/launch-123/rerun", {"eventId": 7})
        self.assertEqual(status, 202)
        self.assertEqual(body["sourceInstanceId"], "launch-123")
        self.assertEqual(body["instanceId"], "launch-456")
        self.assertIn(("rerun", "launch-123", 7), self.client.calls)

    def test_history_exposes_rerunnable_event_flags(self):
        status, body, _ = request(self.app, "GET", "/launches/launch-123/history")
        self.assertEqual(status, 200)
        self.assertEqual([event["rerunnable"] for event in body["events"]], [True, False])


if __name__ == "__main__":
    unittest.main()
