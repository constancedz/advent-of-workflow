import json
import unittest
from pathlib import Path
from types import SimpleNamespace
from unittest.mock import patch

import workflow


HERE = Path(__file__).resolve().parents[1]


class RecordingContext:
    def __init__(self, instance_id="parent-1"):
        self.instance_id = instance_id
        self.child_calls = []
        self.activity_calls = []
        self.fan_ins = []

    def call_child_workflow(self, workflow_fn, *, input):
        task = (workflow_fn.__name__, input)
        self.child_calls.append(task)
        return task

    def call_activity(self, activity_fn, *, input, retry_policy=None):
        task = (activity_fn.__name__, input, retry_policy)
        self.activity_calls.append(task)
        return task

    def when_all(self, tasks):
        self.fan_ins.append(list(tasks))
        return ("when_all", len(tasks))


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


class Challenge10WorkflowTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.batch = json.loads((HERE / "input.json").read_text(encoding="utf-8"))

    def test_expected_output_and_reported_weight(self):
        expected = workflow.expected_batch_output(self.batch)
        self.assertEqual(expected["totalWeightGrams"], 10600)
        self.assertEqual(expected["totalItemCount"], 12)
        self.assertEqual(expected["crates"], [
            {"crateId": "C1", "itemCount": 4, "totalWeightGrams": 4050},
            {"crateId": "C2", "itemCount": 4, "totalWeightGrams": 2350},
            {"crateId": "C3", "itemCount": 4, "totalWeightGrams": 4200},
        ])

    def test_parent_starts_every_child_before_fan_in_and_preserves_order(self):
        ctx = RecordingContext()
        with patch.object(workflow, "when_all", return_value=("when_all", 3)) as fan_in:
            orchestrator = workflow.batch_assembly_parent(ctx, self.batch)
            all_task_marker = next(orchestrator)
            self.assertEqual(all_task_marker, ("when_all", 3))
            fan_in.assert_called_once()
            self.assertEqual(len(fan_in.call_args.args[0]), 3)
        self.assertEqual([call[1]["crateId"] for call in ctx.child_calls], ["C1", "C2", "C3"])

        crate_results = [
            {"crateId": "C1", "itemCount": 4, "totalWeightGrams": 4050},
            {"crateId": "C2", "itemCount": 4, "totalWeightGrams": 2350},
            {"crateId": "C3", "itemCount": 4, "totalWeightGrams": 4200},
        ]
        with self.assertRaises(StopIteration) as stopped:
            orchestrator.send(crate_results)
        self.assertEqual(stopped.exception.value, workflow.expected_batch_output(self.batch))

    def test_child_schedules_all_activities_with_retry_before_fan_in(self):
        ctx = RecordingContext(instance_id="child-C1-unique")
        with patch.object(workflow, "when_all", return_value=("when_all", 2)) as fan_in:
            child = workflow.assemble_crate_child(
                ctx,
                {"batchId": "BATCH-19", "crateId": "C1", "toys": ["TRAIN", "ROBOT"]},
            )
            marker = next(child)
            self.assertEqual(marker, ("when_all", 2))
            fan_in.assert_called_once()
            self.assertEqual(len(fan_in.call_args.args[0]), 2)
        self.assertEqual(len(ctx.activity_calls), 2)
        self.assertTrue(all(
            call[1]["childWorkflowInstanceId"] == "child-C1-unique"
            for call in ctx.activity_calls
        ))
        self.assertTrue(all(call[2] is workflow.ASSEMBLE_RETRY_POLICY for call in ctx.activity_calls))
        self.assertEqual(workflow.ASSEMBLE_RETRY_POLICY.max_number_of_attempts, 2)

        with self.assertRaises(StopIteration) as stopped:
            child.send([
                {"toy": "TRAIN", "weightGrams": 1200},
                {"toy": "ROBOT", "weightGrams": 2100},
            ])
        self.assertEqual(stopped.exception.value, {
            "crateId": "C1", "itemCount": 2, "totalWeightGrams": 3300,
        })

    def test_robot_first_attempt_fails_and_state_is_scoped_per_child(self):
        state = {}
        fake_client = FakeDaprClient(state)
        with patch.object(workflow, "DaprClient", return_value=fake_client):
            with self.assertRaisesRegex(RuntimeError, "first attempt"):
                workflow.assemble_activity(
                    SimpleNamespace(workflow_id="child-C1"),
                    {"toy": "ROBOT", "childWorkflowInstanceId": "child-C1"},
                )
            self.assertEqual(len(state), 1)
            self.assertEqual(next(iter(state.values())), "1")
            self.assertEqual(
                workflow.assemble_activity(
                    SimpleNamespace(workflow_id="child-C1"),
                    {"toy": "ROBOT", "childWorkflowInstanceId": "child-C1"},
                ),
                {"toy": "ROBOT", "weightGrams": 2100},
            )
            with self.assertRaisesRegex(RuntimeError, "first attempt"):
                workflow.assemble_activity(
                    SimpleNamespace(workflow_id="child-C3"),
                    {"toy": "ROBOT", "childWorkflowInstanceId": "child-C3"},
                )
        self.assertEqual(len(state), 2)

    def test_configuration_caps_assemble_at_three(self):
        config = (HERE / "configuration.yaml").read_text(encoding="utf-8")
        self.assertIn("activityConcurrencyLimits:", config)
        self.assertIn("- name: assemble", config)
        self.assertIn("maxConcurrent: 3", config)

    def test_invalid_toy_is_rejected(self):
        bad_batch = {"batchId": "X", "crates": [{"crateId": "C", "toys": ["UNICORN"]}]}
        with self.assertRaisesRegex(ValueError, "unknown toy"):
            workflow.normalize_batch_input(bad_batch)


if __name__ == "__main__":
    unittest.main()
