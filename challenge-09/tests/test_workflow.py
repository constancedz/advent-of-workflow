import unittest
from types import SimpleNamespace
from unittest.mock import patch

from workflow import (
    CHECK_AIRSPACE_RETRY_POLICY,
    check_airspace_activity,
    plan_region_activity,
    plan_region_child,
    route_planner_v1,
    route_planner_v2,
)
from run import register_workflows


INPUT = {"routeId": "R-9", "regions": ["north", "east"]}


class Action:
    def __init__(self, kind, name, function=None, input=None, retry_policy=None):
        self.kind = kind
        self.name = name
        self.function = function
        self.input = input
        self.retry_policy = retry_policy


class FakeContext:
    workflow_id = "test-workflow-id"

    def wait_for_external_event(self, name):
        return Action("event", name)

    def call_activity(self, function, *, input=None, retry_policy=None):
        return Action("activity", function.__name__, function, input, retry_policy)

    def call_child_workflow(self, function, *, input=None, retry_policy=None):
        return Action("child", function.__name__, function, input, retry_policy)


class WorkflowTests(unittest.TestCase):
    def test_plan_region_activity_uses_fixed_table(self):
        self.assertEqual(plan_region_activity(None, {"region": "north"}),
                         {"region": "north", "legs": 4})
        with self.assertRaisesRegex(ValueError, "unknown region"):
            plan_region_activity(None, {"region": "moon"})

    def test_v1_waits_then_plans_regions_in_order_as_activities(self):
        ctx = FakeContext()
        gen = route_planner_v1(ctx, INPUT)
        self.assertEqual(next(gen).name, "dispatch")
        first = gen.send(None)
        self.assertEqual((first.kind, first.function), ("activity", plan_region_activity))
        self.assertEqual(first.input["region"], "north")
        second = gen.send({"region": "north", "legs": 4})
        self.assertEqual((second.kind, second.function), ("activity", plan_region_activity))
        self.assertEqual(second.input["region"], "east")
        with self.assertRaises(StopIteration) as finished:
            gen.send({"region": "east", "legs": 3})
        self.assertEqual(finished.exception.value, {
            "routeId": "R-9", "version": "v1",
            "regions": [{"region": "north", "legs": 4}, {"region": "east", "legs": 3}],
            "totalLegs": 7,
        })

    def test_v2_uses_child_workflows_then_retryable_airspace_activity(self):
        ctx = FakeContext()
        gen = route_planner_v2(ctx, INPUT)
        self.assertEqual(next(gen).name, "dispatch")
        first = gen.send(None)
        self.assertEqual((first.kind, first.function), ("child", plan_region_child))
        self.assertEqual(first.input["region"], "north")
        second = gen.send({"region": "north", "legs": 4})
        self.assertEqual((second.kind, second.function), ("child", plan_region_child))
        self.assertEqual(second.input["region"], "east")
        airspace = gen.send({"region": "east", "legs": 3})
        self.assertEqual((airspace.kind, airspace.function), ("activity", check_airspace_activity))
        self.assertIs(airspace.retry_policy, CHECK_AIRSPACE_RETRY_POLICY)
        self.assertGreaterEqual(airspace.retry_policy.max_number_of_attempts, 2)
        with self.assertRaises(StopIteration) as finished:
            gen.send({"status": "clear", "attempts": 2})
        self.assertEqual(finished.exception.value["version"], "v2")
        self.assertEqual(finished.exception.value["totalLegs"], 7)
        self.assertEqual(finished.exception.value["airspace"], {"status": "clear", "attempts": 2})

    def test_airspace_attempts_persist_in_dapr_state_by_workflow_id(self):
        class FakeDaprClient:
            states = {}

            def __enter__(self):
                return self

            def __exit__(self, *_args):
                return False

            def get_state(self, store_name, key):
                self.last_key = key
                self.last_store = store_name
                return SimpleNamespace(data=self.states.get(key, b""))

            def save_state(self, store_name, key, value):
                self.last_key = key
                self.last_store = store_name
                self.states[key] = value.encode("utf-8") if isinstance(value, str) else value

        FakeDaprClient.states = {}
        with patch("workflow.DaprClient", FakeDaprClient):
            with self.assertRaisesRegex(RuntimeError, "first attempt"):
                check_airspace_activity(FakeContext(), {})
            result = check_airspace_activity(FakeContext(), {})
        self.assertEqual(result, {"status": "clear", "attempts": 2})
        self.assertEqual(FakeDaprClient.states["challenge-09:check-airspace:test-workflow-id"], b"2")

    def test_registration_keeps_v1_when_v2_is_added(self):
        class FakeRuntime:
            def __init__(self):
                self.workflows = {}
                self.activities = {}

            def workflow(self, name):
                return lambda fn: self.workflows.__setitem__(name, fn)

            def activity(self, name):
                return lambda fn: self.activities.__setitem__(name, fn)

        v1_runtime = FakeRuntime()
        register_workflows(v1_runtime, ["v1"])
        self.assertEqual(v1_runtime.workflows, {"route-planner-v1": route_planner_v1})
        self.assertEqual(v1_runtime.activities, {"plan-region": plan_region_activity})

        upgraded_runtime = FakeRuntime()
        register_workflows(upgraded_runtime, ["v1", "v2"])
        self.assertIs(upgraded_runtime.workflows["route-planner-v1"], route_planner_v1)
        self.assertIs(upgraded_runtime.workflows["route-planner-v2"], route_planner_v2)
        self.assertIs(upgraded_runtime.workflows["plan-region-child"], plan_region_child)
        self.assertIs(upgraded_runtime.activities["check-airspace"], check_airspace_activity)


if __name__ == "__main__":
    unittest.main()
