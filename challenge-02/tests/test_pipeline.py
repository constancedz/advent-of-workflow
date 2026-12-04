"""Offline tests for activity rules and fan-out/fan-in ordering."""

import sys
import types
import unittest
from pathlib import Path
from unittest.mock import patch

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
import pipeline  # noqa: E402


class ActivityTests(unittest.TestCase):
    def test_manufacture_catalogue_values(self):
        self.assertEqual(
            pipeline.manufacture(None, "YOYO"),
            {"toy": "YOYO", "weightGrams": 80, "defective": True},
        )
        self.assertEqual(
            pipeline.manufacture(None, "ROBOT"),
            {"toy": "ROBOT", "weightGrams": 2100, "defective": False},
        )

    def test_unknown_toy_is_a_defective_result(self):
        self.assertEqual(pipeline.manufacture(None, "SPACESHIP"),
                         {"toy": "SPACESHIP", "weightGrams": 0, "defective": True})
        self.assertTrue(pipeline.manufacture(None, ["invalid"])["defective"])

    def test_manifest_uses_activity_results(self):
        activity_results = [pipeline.manufacture(None, toy) for toy in
                            ["TRAIN", "DOLL", "KITE", "ROBOT", "YOYO", "DRUM"]]
        self.assertEqual(
            pipeline.build_manifest("CR-7", activity_results),
            {
                "crateId": "CR-7",
                "totalToys": 6,
                "builtCount": 5,
                "builtToys": ["TRAIN", "DOLL", "KITE", "ROBOT", "DRUM"],
                "defectiveToys": ["YOYO"],
                "totalWeightGrams": 5000,
            },
        )


class Task:
    def __init__(self, activity, input):
        self.activity = activity
        self.input = input


class FakeContext:
    def __init__(self):
        self.events = []

    def call_activity(self, activity, *, input):
        task = Task(activity, input)
        self.events.append(("schedule", task))
        return task

    def when_all(self, tasks):
        self.events.append(("when_all", list(tasks)))
        return ("all", list(tasks))


class WorkflowTests(unittest.TestCase):
    def test_schedules_all_before_one_join_and_builds_from_results(self):
        crate = {"crateId": "CR-7", "toys": ["TRAIN", "DOLL", "KITE", "ROBOT", "YOYO", "DRUM"]}
        ctx = FakeContext()
        fake_wf = types.SimpleNamespace(when_all=ctx.when_all)
        fake_dapr = types.ModuleType("dapr")
        fake_ext = types.ModuleType("dapr.ext")
        fake_dapr.ext = fake_ext
        fake_ext.workflow = fake_wf
        with patch.dict(sys.modules, {"dapr": fake_dapr, "dapr.ext": fake_ext, "dapr.ext.workflow": fake_wf}):
            workflow = pipeline.assembly_bay_workflow(ctx, crate)
            yielded = next(workflow)

        self.assertEqual(len(ctx.events), 7)
        self.assertEqual([event[0] for event in ctx.events], ["schedule"] * 6 + ["when_all"])
        tasks = [event[1] for event in ctx.events[:6]]
        self.assertTrue(all(task.activity is pipeline.manufacture for task in tasks))
        self.assertEqual([task.input for task in tasks], crate["toys"])
        self.assertEqual(yielded, ("all", tasks))

        # Feed the actual activity return values to the workflow's single join.
        activity_results = [task.activity(None, task.input) for task in tasks]
        with self.assertRaises(StopIteration) as finished:
            workflow.send(activity_results)
        self.assertEqual(finished.exception.value["builtCount"], 5)
        self.assertEqual(finished.exception.value["defectiveToys"], ["YOYO"])
        self.assertEqual(finished.exception.value["totalWeightGrams"], 5000)

    def test_app_registers_challenge_names(self):
        registrations = {"activity": [], "workflow": []}
        class Runtime:
            def activity(self, *, name):
                return lambda fn: registrations["activity"].append((name, fn)) or fn
            def workflow(self, *, name):
                return lambda fn: registrations["workflow"].append((name, fn)) or fn
        fake_wf = types.SimpleNamespace(WorkflowRuntime=Runtime)
        with patch.dict(sys.modules, {"dapr": types.ModuleType("dapr"), "dapr.ext": types.ModuleType("dapr.ext"), "dapr.ext.workflow": fake_wf}):
            sys.modules["dapr"].ext = sys.modules["dapr.ext"]
            sys.modules["dapr.ext"].workflow = fake_wf
            sys.modules.pop("workflow_app", None)
            import workflow_app
            self.assertEqual(registrations["activity"], [("manufacture", pipeline.manufacture)])
            self.assertEqual(registrations["workflow"], [("assembly_bay_workflow", pipeline.assembly_bay_workflow)])
            self.assertIs(workflow_app.runtime.__class__, Runtime)
            sys.modules.pop("workflow_app", None)


if __name__ == "__main__":
    unittest.main()
