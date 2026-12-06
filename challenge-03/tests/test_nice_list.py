"""Offline tests for the conduct activity and workflow orchestration branches."""

import importlib
import sys
import types
import unittest
from datetime import timedelta
from unittest.mock import patch

from nice_list import TIMER_TIMEOUT, band_for_score, nice_list_workflow, score_conduct


class FakeTask:
    def __init__(self, name, tasks=None):
        self.name = name
        self.tasks = tasks or []


class FakeContext:
    def __init__(self):
        self.activity_task = FakeTask("activity")
        self.event_task = FakeTask("event")
        self.timer_task = FakeTask("timer")
        self.race_task = FakeTask("race")
        self.activity_call = None
        self.event_name = None
        self.timer_duration = None
        self.raced_tasks = None

    def call_activity(self, name, *, input):
        self.activity_call = (name, input)
        return self.activity_task

    def wait_for_external_event(self, name):
        self.event_name = name
        return self.event_task

    def create_timer(self, duration):
        self.timer_duration = duration
        return self.timer_task


def fake_dapr_modules(context):
    dapr_module = types.ModuleType("dapr")
    dapr_module.__path__ = []
    ext_module = types.ModuleType("dapr.ext")
    ext_module.__path__ = []
    workflow_module = types.ModuleType("dapr.ext.workflow")

    def when_any(tasks):
        context.raced_tasks = tasks
        return context.race_task

    workflow_module.when_any = when_any
    dapr_module.ext = ext_module
    ext_module.workflow = workflow_module
    return {
        "dapr": dapr_module,
        "dapr.ext": ext_module,
        "dapr.ext.workflow": workflow_module,
    }


class NiceListTests(unittest.TestCase):
    def setUp(self):
        self.input_record = {
            "childId": "C-104",
            "child": "Bo",
            "deeds": [
                {"deed": "shared sledge", "points": 20},
                {"deed": "fed reindeer", "points": 15},
                {"deed": "snowball at elf", "points": -10},
                {"deed": "tidied workshop", "points": 25},
            ],
        }

    def test_score_activity_sums_the_given_deeds(self):
        self.assertEqual(score_conduct(None, self.input_record), 50)

    def test_score_bands_include_grey_endpoints(self):
        self.assertEqual(band_for_score(39), "naughty")
        self.assertEqual(band_for_score(40), "grey")
        self.assertEqual(band_for_score(60), "grey")
        self.assertEqual(band_for_score(61), "nice")

    def test_score_activity_rejects_malformed_points(self):
        with self.assertRaises(ValueError):
            score_conduct(None, {"deeds": [{"points": True}]})

    def test_operator_event_path_uses_operator_verdict(self):
        context = FakeContext()
        workflow = nice_list_workflow(context, self.input_record)
        self.assertIs(next(workflow), context.activity_task)
        with patch.dict(sys.modules, fake_dapr_modules(context)):
            self.assertIs(workflow.send(50), context.race_task)
            self.assertEqual(context.event_name, "verdict")
            self.assertEqual(context.timer_duration, timedelta(seconds=30))
            self.assertEqual(context.raced_tasks, [context.event_task, context.timer_task])
            self.assertIs(workflow.send(context.event_task), context.event_task)
            with self.assertRaises(StopIteration) as completed:
                workflow.send({"verdict": "naughty"})

        self.assertEqual(
            completed.exception.value,
            {
                "score": 50,
                "band": "grey",
                "verdict": "naughty",
                "decider": "operator",
                "giftBudget": 0,
            },
        )

    def test_timeout_path_uses_default_nice_verdict(self):
        context = FakeContext()
        workflow = nice_list_workflow(context, self.input_record)
        next(workflow)
        with patch.dict(sys.modules, fake_dapr_modules(context)):
            workflow.send(50)
            with self.assertRaises(StopIteration) as completed:
                workflow.send(context.timer_task)

        self.assertEqual(
            completed.exception.value,
            {
                "score": 50,
                "band": "grey",
                "verdict": "nice",
                "decider": "timeout",
                "giftBudget": 100,
            },
        )

    def test_clear_cut_score_does_not_wait(self):
        context = FakeContext()
        workflow = nice_list_workflow(context, self.input_record)
        next(workflow)
        with self.assertRaises(StopIteration) as completed:
            workflow.send(61)

        self.assertIsNone(context.event_name)
        self.assertIsNone(context.timer_duration)
        self.assertEqual(completed.exception.value["band"], "nice")
        self.assertEqual(completed.exception.value["verdict"], "nice")
        self.assertEqual(completed.exception.value["decider"], "automatic")

    def test_operator_path_rejects_invalid_event_payload(self):
        context = FakeContext()
        workflow = nice_list_workflow(context, self.input_record)
        next(workflow)
        with patch.dict(sys.modules, fake_dapr_modules(context)):
            workflow.send(50)
            workflow.send(context.event_task)
            with self.assertRaises(ValueError):
                workflow.send({"verdict": "maybe"})

    def test_workflow_registration_names_match_source(self):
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
        modules = {
            "dapr": dapr_module,
            "dapr.ext": ext_module,
            "dapr.ext.workflow": workflow_module,
        }

        sys.modules.pop("workflow_app", None)
        try:
            with patch.dict(sys.modules, modules):
                app = importlib.import_module("workflow_app")
                self.assertEqual(app.runtime.activities[0][0], "score-conduct")
                self.assertEqual(app.runtime.workflows[0][0], "nice_list_workflow")
                self.assertEqual(app.runtime.activities[0][1], score_conduct)
                self.assertEqual(app.runtime.workflows[0][1], nice_list_workflow)
        finally:
            sys.modules.pop("workflow_app", None)


if __name__ == "__main__":
    unittest.main()
