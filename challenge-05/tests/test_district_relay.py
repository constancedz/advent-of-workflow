"""Offline tests for Challenge 05 activities and workflow orchestration."""

import importlib
import sys
import types
import unittest
from unittest.mock import patch

from district_relay import (
    allocate_capacity,
    district_plan_workflow,
    load_roster,
    seal_manifest,
    station_plan_workflow,
)


class FakeTask:
    def __init__(self, kind, call):
        self.kind = kind
        self.call = call


class FakeContext:
    def __init__(self):
        self.activity_calls = []
        self.child_calls = []

    def call_activity(self, workflow_fn, *, input):
        task = FakeTask("activity", (workflow_fn, input))
        self.activity_calls.append(task)
        return task

    def call_child_workflow(self, workflow_fn, *, input):
        task = FakeTask("child", (workflow_fn, input))
        self.child_calls.append(task)
        return task


class DistrictRelayTests(unittest.TestCase):
    def setUp(self):
        self.plan_input = {
            "planId": "PLAN-24",
            "districts": [
                {"district": "north-ridge", "households": 120},
                {"district": "glacier-bay", "households": 75},
                {"district": "aurora-flats", "households": 210},
            ],
        }
        self.expected_output = {
            "planId": "PLAN-24",
            "districts": [
                {"district": "north-ridge", "households": 120, "sleighLoads": 3, "manifestId": "MAN-north-ridge"},
                {"district": "glacier-bay", "households": 75, "sleighLoads": 2, "manifestId": "MAN-glacier-bay"},
                {"district": "aurora-flats", "households": 210, "sleighLoads": 5, "manifestId": "MAN-aurora-flats"},
            ],
            "totalHouseholds": 405,
            "totalSleighLoads": 10,
        }

    def test_activities_return_the_challenge_values(self):
        self.assertEqual(load_roster(None, {"district": "north-ridge", "households": 120}), {"households": 120})
        self.assertEqual(allocate_capacity(None, {"households": 120}), {"sleighLoads": 3})
        self.assertEqual(allocate_capacity(None, {"households": 75}), {"sleighLoads": 2})
        self.assertEqual(allocate_capacity(None, {"households": 210}), {"sleighLoads": 5})
        self.assertEqual(seal_manifest(None, {"district": "north-ridge"}), {"manifestId": "MAN-north-ridge"})

    def test_activities_reject_invalid_values(self):
        invalid_households = [True, -1, 1.5, "120", None]
        for households in invalid_households:
            with self.subTest(households=households):
                with self.assertRaises(ValueError):
                    load_roster(None, {"district": "north-ridge", "households": households})
                with self.assertRaises(ValueError):
                    allocate_capacity(None, {"households": households})
        with self.assertRaises(ValueError):
            load_roster(None, {"district": "", "households": 1})
        with self.assertRaises(ValueError):
            seal_manifest(None, {"district": " "})

    def test_each_child_schedules_all_three_activities_in_order(self):
        context = FakeContext()
        child = district_plan_workflow(context, self.plan_input["districts"][0])

        load_task = next(child)
        self.assertIs(load_task, context.activity_calls[0])
        self.assertEqual(load_task.call, (load_roster, {"district": "north-ridge", "households": 120}))

        capacity_task = child.send({"households": 120})
        self.assertIs(capacity_task, context.activity_calls[1])
        self.assertEqual(capacity_task.call, (allocate_capacity, {"households": 120}))

        seal_task = child.send({"sleighLoads": 3})
        self.assertIs(seal_task, context.activity_calls[2])
        self.assertEqual(seal_task.call, (seal_manifest, {"district": "north-ridge"}))

        with self.assertRaises(StopIteration) as completed:
            child.send({"manifestId": "MAN-north-ridge"})
        self.assertEqual(
            completed.exception.value,
            {"district": "north-ridge", "households": 120, "sleighLoads": 3, "manifestId": "MAN-north-ridge"},
        )
        self.assertEqual(len(context.activity_calls), 3)
        self.assertEqual(context.child_calls, [])

    def test_parent_starts_one_child_per_district_and_returns_expected_plan(self):
        context = FakeContext()
        parent = station_plan_workflow(context, self.plan_input)
        child_outputs = self.expected_output["districts"]

        for index, district_input in enumerate(self.plan_input["districts"]):
            task = next(parent) if index == 0 else task
            self.assertIs(task, context.child_calls[index])
            self.assertEqual(task.call, (district_plan_workflow, district_input))
            if index < len(child_outputs) - 1:
                task = parent.send(child_outputs[index])

        with self.assertRaises(StopIteration) as completed:
            parent.send(child_outputs[-1])
        self.assertEqual(completed.exception.value, self.expected_output)
        self.assertEqual(len(context.child_calls), 3)
        self.assertEqual(context.activity_calls, [])

    def test_parent_aggregates_child_results_not_parent_input(self):
        context = FakeContext()
        parent = station_plan_workflow(context, self.plan_input)
        first_task = next(parent)
        self.assertEqual(first_task.call[1], self.plan_input["districts"][0])

        altered_results = [
            {"district": "north-ridge", "households": 10, "sleighLoads": 7, "manifestId": "MAN-north-ridge"},
            {"district": "glacier-bay", "households": 20, "sleighLoads": 8, "manifestId": "MAN-glacier-bay"},
            {"district": "aurora-flats", "households": 30, "sleighLoads": 9, "manifestId": "MAN-aurora-flats"},
        ]
        task = parent.send(altered_results[0])
        self.assertEqual(task.call[1], self.plan_input["districts"][1])
        task = parent.send(altered_results[1])
        self.assertEqual(task.call[1], self.plan_input["districts"][2])
        with self.assertRaises(StopIteration) as completed:
            parent.send(altered_results[2])

        result = completed.exception.value
        self.assertEqual(result["districts"], altered_results)
        self.assertEqual(result["totalHouseholds"], 60)
        self.assertEqual(result["totalSleighLoads"], 24)

    def test_workflow_registration_names_match_the_challenge_source(self):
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
                        ("load-roster", load_roster),
                        ("allocate-capacity", allocate_capacity),
                        ("seal-manifest", seal_manifest),
                    ],
                )
                self.assertEqual(
                    app.runtime.workflows,
                    [
                        ("district_plan_workflow", district_plan_workflow),
                        ("station_plan_workflow", station_plan_workflow),
                    ],
                )
        finally:
            sys.modules.pop("workflow_app", None)

    def test_official_input_calculates_to_the_expected_plan(self):
        parent_context = FakeContext()
        parent = station_plan_workflow(parent_context, self.plan_input)
        child_results = []
        task = next(parent)

        while True:
            child_fn, child_input = task.call
            self.assertIs(child_fn, district_plan_workflow)
            child_context = FakeContext()
            child = child_fn(child_context, child_input)

            activity_task = next(child)
            self.assertIs(activity_task.call[0], load_roster)
            roster = load_roster(None, activity_task.call[1])
            activity_task = child.send(roster)

            self.assertIs(activity_task.call[0], allocate_capacity)
            capacity = allocate_capacity(None, activity_task.call[1])
            activity_task = child.send(capacity)

            self.assertIs(activity_task.call[0], seal_manifest)
            manifest = seal_manifest(None, activity_task.call[1])
            with self.assertRaises(StopIteration) as child_completed:
                child.send(manifest)

            child_result = child_completed.exception.value
            child_results.append(child_result)
            self.assertEqual(len(child_context.activity_calls), 3)
            try:
                task = parent.send(child_result)
            except StopIteration as parent_completed:
                parent_result = parent_completed.value
                break

        self.assertEqual(child_results, self.expected_output["districts"])
        self.assertEqual(parent_result, self.expected_output)
        self.assertEqual(len(parent_context.child_calls), 3)


if __name__ == "__main__":
    unittest.main()
