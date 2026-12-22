import json
import unittest
from pathlib import Path
from types import SimpleNamespace
from unittest.mock import patch

from station import workflow
from southern_workshop import activities
from station.run import register_station
from southern_workshop.run import register_workshop

HERE = Path(__file__).resolve().parents[1]


class FakeTask:
    def __init__(self, name, activity_input=None, result=None):
        self.name = name
        self.activity_input = activity_input
        self.result = result

    def get_result(self):
        return self.result


class RecordingContext:
    def __init__(self, instance_id="run-1", event_payload=None):
        self.instance_id = instance_id
        self.event = FakeTask("shipment-confirmed", result=event_payload or {"carrier": "polar-express"})
        self.timer = FakeTask("durable-timer")
        self.activity_calls = []

    def call_activity(self, activity_name, *, input, retry_policy=None, app_id=None):
        task = FakeTask(activity_name, activity_input=input)
        task.retry_policy = retry_policy
        task.app_id = app_id
        self.activity_calls.append(task)
        return task

    def wait_for_external_event(self, event_name):
        assert event_name == workflow.SHIPMENT_CONFIRMED_EVENT
        return self.event

    def create_timer(self, duration):
        assert duration.total_seconds() == workflow.TIMER_SECONDS
        return self.timer


class FakeStateResponse:
    def __init__(self, data):
        self.data = data


class FakeDaprClient:
    def __init__(self, state):
        self.state = state

    def __enter__(self):
        return self

    def __exit__(self, *args):
        return False

    def get_state(self, *, store_name, key):
        assert store_name == "statestore"
        return FakeStateResponse(self.state.get(key))

    def save_state(self, *, store_name, key, value):
        assert store_name == "statestore"
        self.state[key] = value


class FakeRuntime:
    def __init__(self):
        self.workflows = []
        self.activities = []

    def workflow(self, *, name):
        def register(fn):
            self.workflows.append((name, fn))
            return fn
        return register

    def activity(self, *, name):
        def register(fn):
            self.activities.append((name, fn))
            return fn
        return register


class Challenge11Tests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.shipment = json.loads((HERE / "input.json").read_text(encoding="utf-8"))

    def test_expected_paint_attempt_total_is_four(self):
        expected = workflow.expected_shipment_output(self.shipment)
        self.assertEqual(expected["paintAttempts"], 4)
        self.assertEqual(
            [toy["attempts"] for toy in expected["paintedToys"]],
            [1, 1, 2],
        )

    def test_station_fans_out_cross_app_paints_then_checks_cross_app_quality(self):
        ctx = RecordingContext(instance_id="fresh-run-7")
        painted = [
            {"toy": toy, "colour": "red", "paintedBy": "southern-workshop", "attempts": attempts}
            for toy, attempts in (("TRAIN", 1), ("DOLL", 1), ("KITE", 2))
        ]
        with patch.object(workflow.wf, "when_all", return_value="paint-fan-in") as when_all, \
             patch.object(workflow.wf, "when_any", return_value="event-or-timer") as when_any:
            orchestrator = workflow.station_shipment_workflow(ctx, self.shipment)
            self.assertEqual(next(orchestrator), "paint-fan-in")
            when_all.assert_called_once()
            self.assertEqual(len(when_all.call_args.args[0]), 3)
            self.assertEqual(len(ctx.activity_calls), 3)
            for toy, task in zip(self.shipment["toys"], ctx.activity_calls):
                self.assertEqual(task.name, "paint")
                self.assertEqual(task.app_id, "southern-workshop")
                self.assertEqual(task.activity_input["toy"], toy)
                self.assertEqual(task.activity_input["workflowInstanceId"], "fresh-run-7")
                self.assertIs(task.retry_policy, workflow.PAINT_RETRY_POLICY)
            self.assertEqual(workflow.PAINT_RETRY_POLICY.max_number_of_attempts, 2)

            self.assertEqual(orchestrator.send(painted), "event-or-timer")
            when_any.assert_called_once_with([ctx.event, ctx.timer])
            quality_task = orchestrator.send(ctx.event)
            self.assertEqual(quality_task.name, "quality-check")
            self.assertEqual(quality_task.app_id, "southern-workshop")
            self.assertEqual(quality_task.activity_input["paintedToys"], painted)

            with self.assertRaises(StopIteration) as stopped:
                orchestrator.send({"passed": True, "checkedBy": "southern-workshop"})

        self.assertEqual(stopped.exception.value, workflow.expected_shipment_output(self.shipment))

    def test_timeout_winner_uses_unconfirmed_carrier(self):
        ctx = RecordingContext()
        painted = [
            {"toy": toy, "colour": "red", "paintedBy": "southern-workshop", "attempts": 1}
            for toy in self.shipment["toys"]
        ]
        with patch.object(workflow.wf, "when_all", return_value="fan-in"), \
             patch.object(workflow.wf, "when_any", return_value="race"):
            orchestrator = workflow.station_shipment_workflow(ctx, self.shipment)
            next(orchestrator)
            self.assertEqual(orchestrator.send(painted), "race")
            quality_task = orchestrator.send(ctx.timer)
            self.assertEqual(quality_task.name, "quality-check")
            with self.assertRaises(StopIteration) as stopped:
                orchestrator.send({"passed": True, "checkedBy": "southern-workshop"})
        result = stopped.exception.value
        self.assertEqual(result["carrier"], "unconfirmed")
        self.assertEqual(result["paintAttempts"], 3)

    def test_workflow_validates_required_input(self):
        with self.assertRaisesRegex(ValueError, "unique"):
            workflow.validate_shipment({"shipmentId": "X", "toys": ["KITE", "KITE"], "colour": "red"})

    def test_multi_app_run_file_uses_distinct_app_ids_and_sidecar_ports(self):
        config = (HERE / "dapr.yaml").read_text(encoding="utf-8")
        self.assertIn("appID: station", config)
        self.assertIn("appID: southern-workshop", config)
        self.assertIn("daprGRPCPort: 50001", config)
        self.assertIn("daprGRPCPort: 50002", config)

    def test_kite_attempt_is_persisted_before_first_failure(self):
        state = {}
        fake_client = FakeDaprClient(state)
        context = SimpleNamespace(workflow_id="activity-context-id")
        activity_input = {"toy": "KITE", "colour": "red", "workflowInstanceId": "run-7"}
        with patch.object(activities, "DaprClient", return_value=fake_client):
            with self.assertRaisesRegex(RuntimeError, "first attempt"):
                activities.paint_activity(context, activity_input)
            key, value = next(iter(state.items()))
            self.assertIn(":run-7:KITE", key)
            self.assertEqual(value, "1")
            result = activities.paint_activity(context, activity_input)
        self.assertEqual(result, {
            "toy": "KITE", "colour": "red", "paintedBy": "southern-workshop", "attempts": 2,
        })
        self.assertEqual(state[key], "2")

    def test_other_paint_calls_start_at_one_per_workflow_and_toy(self):
        state = {}
        fake_client = FakeDaprClient(state)
        with patch.object(activities, "DaprClient", return_value=fake_client):
            train = activities.paint_activity(
                SimpleNamespace(workflow_id="fallback-id"),
                {"toy": "TRAIN", "colour": "red", "workflowInstanceId": "run-a"},
            )
            doll = activities.paint_activity(
                SimpleNamespace(workflow_id="fallback-id"),
                {"toy": "DOLL", "colour": "red", "workflowInstanceId": "run-a"},
            )
            next_run = activities.paint_activity(
                SimpleNamespace(workflow_id="fallback-id"),
                {"toy": "TRAIN", "colour": "red", "workflowInstanceId": "run-b"},
            )
        self.assertEqual([train["attempts"], doll["attempts"], next_run["attempts"]], [1, 1, 1])
        self.assertEqual(len(state), 3)

    def test_quality_check_checks_every_requested_colour(self):
        result = activities.quality_check_activity(None, {
            "colour": "red",
            "paintedToys": [{"colour": "red"}, {"colour": "blue"}],
        })
        self.assertEqual(result, {"passed": False, "checkedBy": "southern-workshop"})

    def test_registration_is_split_between_the_two_apps(self):
        station_runtime = FakeRuntime()
        workshop_runtime = FakeRuntime()
        register_station(station_runtime)
        register_workshop(workshop_runtime)
        self.assertEqual([name for name, _ in station_runtime.workflows], ["station-shipment"])
        self.assertEqual(station_runtime.activities, [])
        self.assertEqual(workshop_runtime.workflows, [])
        self.assertEqual(
            [name for name, _ in workshop_runtime.activities],
            ["paint", "quality-check"],
        )


if __name__ == "__main__":
    unittest.main()
