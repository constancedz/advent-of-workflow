import json
import unittest
from types import SimpleNamespace
from unittest.mock import patch

import api
import workflow


class FakeClient:
    def __init__(self, output):
        self.output = output
        self.scheduled = []

    def schedule_new_workflow(self, *, workflow, input, instance_id):
        self.scheduled.append((workflow, input, instance_id))
        return instance_id

    def wait_for_workflow_completion(self, instance_id, *, timeout_in_seconds):
        self.timeout = timeout_in_seconds
        return SimpleNamespace(runtime_status=SimpleNamespace(name="COMPLETED"),
                               serialized_output=json.dumps(self.output))


class Challenge10ApiTests(unittest.TestCase):
    def test_run_schedules_fresh_parent_and_returns_verified_output(self):
        batch = {"batchId": "BATCH-19", "crates": [{"crateId": "C1", "toys": ["ROBOT"]}]}
        output = workflow.expected_batch_output(batch)
        client = FakeClient(output)
        with patch.object(api.uuid, "uuid4", return_value="unique-run-id"):
            status, body = api.dispatch("POST", "/run", batch, client)
        self.assertEqual(status, 200)
        self.assertEqual(body["instanceId"], "unique-run-id")
        self.assertEqual(body["output"], output)
        self.assertEqual(client.scheduled[0][0], workflow.PARENT_WORKFLOW_NAME)
        self.assertEqual(client.timeout, 120)

    def test_wrong_output_is_not_reported_as_success(self):
        batch = {"batchId": "BATCH-19", "crates": [{"crateId": "C1", "toys": ["ROBOT"]}]}
        client = FakeClient({"totalWeightGrams": 0})
        with self.assertRaisesRegex(api.ApiError, "did not match"):
            api.dispatch("POST", "/run", batch, client)

    def test_bad_input_is_rejected_before_scheduling(self):
        client = FakeClient({})
        with self.assertRaises(api.ApiError) as caught:
            api.dispatch("POST", "/run", {"batchId": "X", "crates": []}, client)
        self.assertEqual(caught.exception.status, 400)
        self.assertEqual(client.scheduled, [])


if __name__ == "__main__":
    unittest.main()
