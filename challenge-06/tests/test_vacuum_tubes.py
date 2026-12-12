"""Offline tests for Challenge 06 logic; these do not emulate a live Dapr run."""

import importlib
import json
import sys
import types
import unittest
from pathlib import Path
from types import SimpleNamespace
from unittest.mock import patch

from vacuum_tubes import (
    ReplacementOrderError,
    TubeFlakyError,
    order_replacement,
    test_tube,
    test_tube_with_state,
    vacuum_tube_bank_workflow,
)


class FakeTask:
    def __init__(self, kind, function=None, input=None, kwargs=None, tasks=None):
        self.kind = kind
        self.function = function
        self.input = input
        self.kwargs = kwargs or {}
        self.tasks = tasks or []


class FakeContext:
    def __init__(self, workflow_id="wf-test"):
        self.workflow_id = workflow_id
        self.activity_calls = []

    def call_activity(self, function, *, input, **kwargs):
        task = FakeTask("activity", function=function, input=input, kwargs=kwargs)
        self.activity_calls.append(task)
        return task


class FakeWorkflowApi:
    retry_policies = []

    class RetryPolicy:
        def __init__(self, **kwargs):
            self.options = kwargs
            FakeWorkflowApi.retry_policies.append(self)

    @staticmethod
    def when_all(tasks):
        return FakeTask("when_all", tasks=tasks)


class FakeStateClient:
    def __init__(self):
        self.values = {}
        self.get_keys = []
        self.saved = []

    def get_state(self, *, store_name, key):
        self.get_keys.append((store_name, key))
        return SimpleNamespace(data=self.values.get(key))

    def save_state(self, *, store_name, key, value):
        self.saved.append((store_name, key, value))
        self.values[key] = value.encode("utf-8")


class VacuumTubesTests(unittest.TestCase):
    def setUp(self):
        FakeWorkflowApi.retry_policies = []
        self.bank_input = json.loads(
            Path(__file__).parents[1].joinpath("input.json").read_text(encoding="utf-8")
        )
        self.expected_tubes = [
            {"tubeId": "T1", "attempts": 3},
            {"tubeId": "T2", "attempts": 1},
            {"tubeId": "T3", "attempts": 2},
            {"tubeId": "T4", "attempts": 1},
            {"tubeId": "T5", "attempts": 3},
            {"tubeId": "T6", "attempts": 1},
        ]
        self.expected_output = {
            "bankId": "B-3",
            "tubes": self.expected_tubes,
            "totalAttempts": 11,
            "wornTubes": ["T1", "T3", "T5"],
            "wornCount": 3,
            "replacementOrder": {"status": "failed", "reason": "supplier closed"},
        }

    def test_test_tube_persists_each_attempt_and_fails_only_as_input_requires(self):
        ctx = SimpleNamespace(workflow_id="bank-run-1")
        client = FakeStateClient()
        request = {"tubeId": "T1", "failFirst": 2}

        for attempt in (1, 2):
            with self.subTest(attempt=attempt):
                with self.assertRaises(TubeFlakyError):
                    test_tube_with_state(ctx, request, client)
                self.assertEqual(client.saved[attempt - 1][2], str(attempt))

        self.assertEqual(test_tube_with_state(ctx, request, client), {"tubeId": "T1", "attempts": 3})
        self.assertEqual(len(client.saved), 3)
        self.assertEqual(
            client.get_keys,
            [("statestore", "advent-of-workflow:challenge-06:bank-run-1:T1")] * 3,
        )

    def test_attempt_state_is_scoped_to_workflow_instance(self):
        client = FakeStateClient()
        request = {"tubeId": "T3", "failFirst": 1}
        with self.assertRaises(TubeFlakyError):
            test_tube_with_state(SimpleNamespace(workflow_id="run-a"), request, client)
        with self.assertRaises(TubeFlakyError):
            test_tube_with_state(SimpleNamespace(workflow_id="run-b"), request, client)
        self.assertEqual(
            test_tube_with_state(SimpleNamespace(workflow_id="run-b"), request, client),
            {"tubeId": "T3", "attempts": 2},
        )
        self.assertIn("advent-of-workflow:challenge-06:run-a:T3", client.values)
        self.assertIn("advent-of-workflow:challenge-06:run-b:T3", client.values)

    def test_tube_activity_validates_input(self):
        for request in (
            {"tubeId": "", "failFirst": 0},
            {"tubeId": "T1", "failFirst": True},
            {"tubeId": "T1", "failFirst": -1},
        ):
            with self.subTest(request=request):
                with self.assertRaises(ValueError):
                    test_tube_with_state(SimpleNamespace(workflow_id="run"), request, FakeStateClient())

    def test_order_replacement_uses_input_and_raises_dedicated_closed_error(self):
        with self.assertRaisesRegex(ReplacementOrderError, "supplier closed"):
            order_replacement(None, {"wornTubes": ["T1", "T3", "T5"], "supplier": "closed"})
        self.assertEqual(
            order_replacement(None, {"wornTubes": ["T1"], "supplier": "open"}),
            {"status": "ordered", "wornTubes": ["T1"]},
        )

    def test_workflow_schedules_all_tubes_before_fan_in_and_catches_order_failure(self):
        context = FakeContext()
        workflow = vacuum_tube_bank_workflow(context, self.bank_input, FakeWorkflowApi)

        fan_in_task = next(workflow)
        self.assertEqual(fan_in_task.kind, "when_all")
        self.assertEqual(len(context.activity_calls), 6)
        self.assertEqual(fan_in_task.tasks, context.activity_calls)
        self.assertTrue(all(task.function.__name__ == "test_tube" for task in context.activity_calls))
        self.assertEqual([task.input["tubeId"] for task in context.activity_calls], ["T1", "T2", "T3", "T4", "T5", "T6"])

        retry_options = context.activity_calls[0].kwargs["retry_policy"].options
        self.assertEqual(retry_options["max_number_of_attempts"], 3)
        self.assertEqual(retry_options["first_retry_interval"].total_seconds(), 1)
        self.assertEqual(retry_options["backoff_coefficient"], 2.0)
        self.assertEqual(retry_options["max_retry_interval"].total_seconds(), 4)
        self.assertTrue(all(task.kwargs["retry_policy"] is context.activity_calls[0].kwargs["retry_policy"] for task in context.activity_calls))

        order_task = workflow.send(self.expected_tubes)
        self.assertEqual(order_task.function.__name__, "order_replacement")
        self.assertEqual(order_task.input, {"wornTubes": ["T1", "T3", "T5"], "supplier": "closed"})
        self.assertEqual(order_task.kwargs, {})
        self.assertEqual(len(context.activity_calls), 7)

        with self.assertRaises(StopIteration) as completed:
            workflow.throw(ReplacementOrderError("supplier closed"))
        self.assertEqual(completed.exception.value, self.expected_output)

    def test_official_input_attempts_and_expected_report(self):
        client = FakeStateClient()
        ctx = SimpleNamespace(workflow_id="official-run")
        tube_results = []
        for tube in self.bank_input["tubes"]:
            for _ in range(tube["failFirst"]):
                with self.assertRaises(TubeFlakyError):
                    test_tube_with_state(ctx, tube, client)
            tube_results.append(test_tube_with_state(ctx, tube, client))
        self.assertEqual(tube_results, self.expected_tubes)
        self.assertEqual(sum(result["attempts"] for result in tube_results), 11)
        self.assertEqual([result["tubeId"] for result in tube_results if result["attempts"] > 1], ["T1", "T3", "T5"])

    def test_runtime_registration_names_match_source(self):
        class RecordingRuntime:
            def __init__(self):
                self.activities = []
                self.workflows = []

            def activity(self, *, name):
                return lambda function: self.activities.append((name, function))

            def workflow(self, *, name):
                return lambda function: self.workflows.append((name, function))

        workflow_module = types.ModuleType("dapr.ext.workflow")
        workflow_module.WorkflowRuntime = RecordingRuntime
        dapr_module = types.ModuleType("dapr")
        dapr_module.__path__ = []
        ext_module = types.ModuleType("dapr.ext")
        ext_module.__path__ = []
        dapr_module.ext = ext_module
        ext_module.workflow = workflow_module
        modules = {"dapr": dapr_module, "dapr.ext": ext_module, "dapr.ext.workflow": workflow_module}

        sys.modules.pop("workflow_app", None)
        try:
            with patch.dict(sys.modules, modules):
                app = importlib.import_module("workflow_app")
                self.assertEqual(
                    app.runtime.activities,
                    [("test-tube", test_tube), ("order-replacement", order_replacement)],
                )
                self.assertEqual(app.runtime.workflows, [("vacuum_tube_bank_workflow", app.vacuum_tube_bank_workflow)])
        finally:
            sys.modules.pop("workflow_app", None)


if __name__ == "__main__":
    unittest.main()
