import unittest

from api import ApiError, dispatch


class FakeClient:
    def __init__(self):
        self.scheduled = []
        self.events = []

    def schedule_new_workflow(self, **kwargs):
        self.scheduled.append(kwargs)
        return kwargs["instance_id"]

    def raise_workflow_event(self, **kwargs):
        self.events.append(kwargs)

    def get_workflow_state(self, instance_id):
        return type("State", (), {"runtime_status": type("Status", (), {"name": "RUNNING"})(),
                                   "serialized_output": None})()

    def get_workflow_history(self, _instance_id):
        return []


class ApiTests(unittest.TestCase):
    def test_schedules_exact_v1_workflow_name(self):
        client = FakeClient()
        status, body, _ = dispatch(
            "POST", "/instances",
            {"version": "v1", "input": {"routeId": "R-9", "regions": ["north", "east"]}},
            client,
        )
        self.assertEqual(status, 202)
        self.assertEqual(client.scheduled[0]["workflow"], "route-planner-v1")
        self.assertEqual(client.scheduled[0]["input"], {"routeId": "R-9", "regions": ["north", "east"]})
        self.assertEqual(body["workflowName"], "route-planner-v1")
        self.assertTrue(client.scheduled[0]["instance_id"])

    def test_schedules_exact_v2_workflow_name(self):
        client = FakeClient()
        status, body, _ = dispatch(
            "POST", "/instances",
            {"version": "v2", "input": {"routeId": "R-9", "regions": ["north", "east"]}},
            client,
        )
        self.assertEqual(status, 202)
        self.assertEqual(client.scheduled[0]["workflow"], "route-planner-v2")
        self.assertEqual(body["version"], "v2")

    def test_dispatch_has_no_payload(self):
        client = FakeClient()
        status, body, _ = dispatch("POST", "/instances/run-1/events/dispatch", None, client)
        self.assertEqual(status, 202)
        self.assertEqual(body["event"], "dispatch")
        self.assertEqual(client.events, [{"instance_id": "run-1", "event_name": "dispatch"}])

    def test_rejects_payload_on_dispatch(self):
        with self.assertRaises(ApiError) as error:
            dispatch("POST", "/instances/run-1/events/dispatch", {"data": "not empty"}, FakeClient())
        self.assertEqual(error.exception.status, 400)

    def test_rejects_unknown_regions(self):
        with self.assertRaises(ApiError) as error:
            dispatch("POST", "/instances", {
                "version": "v1", "input": {"routeId": "R-9", "regions": ["moon"]}
            }, FakeClient())
        self.assertEqual(error.exception.status, 400)


if __name__ == "__main__":
    unittest.main()
