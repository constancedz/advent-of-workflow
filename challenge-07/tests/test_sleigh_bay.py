"""Offline tests for Challenge 07. These do not emulate a live Dapr run."""

import importlib
import json
import sys
import types
import unittest
from pathlib import Path
from types import SimpleNamespace
from unittest.mock import patch

from sleigh_bay import (
    PilotUnavailableError,
    assign_pilot,
    release_sleigh_bay,
    release_stock,
    release_wrapping_line,
    reserve_sleigh_bay,
    reserve_stock,
    reserve_wrapping_line,
    sleigh_bay_rollback_workflow,
)


class FakeTask:
    def __init__(self, function, input, kwargs):
        self.function = function
        self.input = input
        self.kwargs = kwargs


class FakeContext:
    def __init__(self):
        self.activity_calls = []

    def call_activity(self, function, *, input, **kwargs):
        task = FakeTask(function, input, kwargs)
        self.activity_calls.append(task)
        return task


class FakeWorkflowApi:
    class RetryPolicy:
        def __init__(self, **kwargs):
            self.options = kwargs


class SleighBayTests(unittest.TestCase):
    def setUp(self):
        self.booking = json.loads(
            Path(__file__).parents[1].joinpath("input.json").read_text(encoding="utf-8")
        )

    def test_pilot_fails_only_when_input_marks_unavailable(self):
        with self.assertRaisesRegex(PilotUnavailableError, "Rudolph is unavailable"):
            assign_pilot(None, self.booking)
        available = {**self.booking, "pilotAvailable": True}
        self.assertEqual(
            assign_pilot(None, available),
            {"bookingId": "BK-12", "pilot": "Rudolph", "status": "assigned"},
        )

    def test_reservation_and_release_activities_use_only_booking_input(self):
        self.assertEqual(reserve_stock(None, self.booking)["status"], "reserved")
        self.assertEqual(reserve_stock(None, self.booking)["quantity"], 40)
        self.assertEqual(reserve_wrapping_line(None, self.booking)["wrappingLine"], "WL-2")
        self.assertEqual(reserve_sleigh_bay(None, self.booking)["sleighBay"], "BAY-4")
        self.assertEqual(release_stock(None, self.booking)["status"], "released")
        self.assertEqual(release_wrapping_line(None, self.booking)["status"], "released")
        self.assertEqual(release_sleigh_bay(None, self.booking)["status"], "released")

    def test_workflow_chains_retries_and_compensates_only_successful_steps_in_reverse(self):
        context = FakeContext()
        workflow = sleigh_bay_rollback_workflow(context, self.booking, FakeWorkflowApi)

        first = next(workflow)
        self.assertIs(first.function, reserve_stock)
        self.assertIn("retry_policy", first.kwargs)
        retry = first.kwargs["retry_policy"].options
        self.assertEqual(retry["max_number_of_attempts"], 3)
        self.assertEqual(retry["first_retry_interval"].total_seconds(), 1)
        self.assertEqual(retry["backoff_coefficient"], 2.0)
        self.assertEqual(retry["max_retry_interval"].total_seconds(), 4)

        second = workflow.send({"status": "reserved"})
        self.assertIs(second.function, reserve_wrapping_line)
        self.assertIs(second.kwargs["retry_policy"], first.kwargs["retry_policy"])
        third = workflow.send({"status": "reserved"})
        self.assertIs(third.function, reserve_sleigh_bay)
        self.assertIs(third.kwargs["retry_policy"], first.kwargs["retry_policy"])
        fourth = workflow.send({"status": "reserved"})
        self.assertIs(fourth.function, assign_pilot)
        self.assertIs(fourth.kwargs["retry_policy"], first.kwargs["retry_policy"])

        # A throw represents the SDK returning the exhausted-retry failure to the workflow.
        release_bay = workflow.throw(PilotUnavailableError("pilot unavailable after retries"))
        self.assertIs(release_bay.function, release_sleigh_bay)
        self.assertEqual(release_bay.kwargs, {})
        release_line = workflow.send({"status": "released"})
        self.assertIs(release_line.function, release_wrapping_line)
        release_stock_task = workflow.send({"status": "released"})
        self.assertIs(release_stock_task.function, release_stock)
        with self.assertRaises(StopIteration) as completed:
            workflow.send({"status": "released"})

        self.assertEqual(
            completed.exception.value,
            {
                "bookingId": "BK-12",
                "status": "compensated",
                "failedStep": "assign-pilot",
                "completedSteps": ["reserve-stock", "reserve-wrapping-line", "reserve-sleigh-bay"],
                "compensations": ["release-sleigh-bay", "release-wrapping-line", "release-stock"],
                "compensationsRun": 3,
            },
        )
        self.assertEqual(len(context.activity_calls), 7)

    def test_successful_booking_does_not_compensate(self):
        context = FakeContext()
        workflow = sleigh_bay_rollback_workflow(context, {**self.booking, "pilotAvailable": True}, FakeWorkflowApi)
        result = None
        for activity in (reserve_stock, reserve_wrapping_line, reserve_sleigh_bay, assign_pilot):
            task = next(workflow) if result is None else workflow.send(result)
            self.assertIs(task.function, activity)
            result = {"status": "done"}
        with self.assertRaises(StopIteration) as completed:
            workflow.send(result)
        self.assertEqual(completed.exception.value["status"], "booked")
        self.assertEqual(completed.exception.value["compensationsRun"], 0)
        self.assertEqual(len(context.activity_calls), 4)

    def test_runtime_registration_names_match_challenge_activity_names(self):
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
                    [
                        ("reserve-stock", reserve_stock),
                        ("reserve-wrapping-line", reserve_wrapping_line),
                        ("reserve-sleigh-bay", reserve_sleigh_bay),
                        ("assign-pilot", assign_pilot),
                        ("release-stock", release_stock),
                        ("release-wrapping-line", release_wrapping_line),
                        ("release-sleigh-bay", release_sleigh_bay),
                    ],
                )
                self.assertEqual(
                    [name for name, _function in app.runtime.workflows],
                    ["sleigh_bay_rollback_workflow"],
                )
        finally:
            sys.modules.pop("workflow_app", None)


if __name__ == "__main__":
    unittest.main()
