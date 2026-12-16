import json
import tempfile
import unittest
from pathlib import Path
from unittest.mock import patch

import exercise


class ExerciseHelperTests(unittest.TestCase):
    def test_helper_exercises_two_runs_and_disposable_terminate_smoke(self):
        history_original = [
            {"eventId": 11, "eventType": "TIMER_CREATED", "rerunnable": True},
            {"eventId": 22, "eventType": "TIMER_CREATED", "rerunnable": True},
            {"eventId": 23, "eventType": "CHILD_WORKFLOW_INSTANCE_COMPLETED", "rerunnable": False},
            {"eventId": 24, "eventType": "CHILD_WORKFLOW_INSTANCE_COMPLETED", "rerunnable": False},
            {"eventId": 25, "eventType": "CHILD_WORKFLOW_INSTANCE_COMPLETED", "rerunnable": False},
        ]
        calls = []
        complete = set()
        terminated = set()
        launch_count = 0

        def fake_api(base, method, path, body=None, timeout=10):
            nonlocal launch_count
            calls.append((method, path, body))
            if method == "POST" and path == "/launches":
                launch_count += 1
                instance_id = "terminate-check" if launch_count == 2 else "original"
                return 202, {"instanceId": instance_id, "statusUrl": base + "/launches/" + instance_id}
            if method == "GET" and path.endswith("/history"):
                if path.endswith("/original/history"):
                    return 200, {"events": history_original}
                if path.endswith("/terminate-check/history"):
                    return 200, {"events": [{"eventId": 3, "eventType": "TIMER_CREATED", "rerunnable": True}]}
                return 200, {"events": [{"eventId": 9, "eventType": "EVENT_RAISED", "rerunnable": False}]}
            if method == "POST" and path.endswith("/rerun"):
                self.assertEqual(body, {"eventId": 22})
                return 202, {"instanceId": "rerun", "statusUrl": base + "/launches/rerun"}
            if method == "POST" and path.endswith("/events/go-no-go"):
                complete.add(path.split("/")[2])
                return 202, {"decision": "go"}
            if method == "POST" and path.endswith("/terminate"):
                terminated.add(path.split("/")[2])
                return 200, {"operation": "terminate"}
            if method == "POST" and path.endswith("/purge"):
                return 200, {"operation": "purge", "purged": True}
            if method == "GET" and path.startswith("/launches/"):
                instance_id = path.split("/")[2]
                if instance_id in complete:
                    return 200, {"instanceId": instance_id, "status": "COMPLETED", "output": {"status": "launched", "stagesCompleted": 4}}
                if instance_id in terminated:
                    return 200, {"instanceId": instance_id, "status": "TERMINATED"}
                return 200, {"instanceId": instance_id, "status": "RUNNING"}
            return 200, {"operation": path.rsplit("/", 1)[-1]}

        with tempfile.TemporaryDirectory() as folder:
            folder = Path(folder)
            input_path = folder / "input.json"
            record_path = folder / "run-record.json"
            input_path.write_text(json.dumps({"missionId": "XMAS-26", "stages": ["fuel", "align", "warm"], "holdSeconds": 30}), encoding="utf-8")
            with patch.object(exercise, "api_call", side_effect=fake_api):
                record = exercise.run_sequence("http://127.0.0.1:8000", input_path, record_path, 10, 0)
            self.assertEqual(record["instances"]["original"], "original")
            self.assertEqual(record["instances"]["rerun"], "rerun")
            self.assertEqual(record["instances"]["originalOutput"]["stagesCompleted"], 4)
            self.assertEqual(record["instances"]["rerunOutput"]["stagesCompleted"], 4)
            self.assertFalse(record["purged"])
            self.assertEqual(record["instances"]["terminateSmoke"], "terminate-check")
            self.assertFalse(any(path in {"/launches/original/purge", "/launches/rerun/purge"} for _, path, _ in calls))
            self.assertIn(("POST", "/launches/terminate-check/terminate", None), calls)
            self.assertIn(("POST", "/launches/terminate-check/purge", None), calls)
            self.assertIn(("POST", "/launches/original/pause", None), calls)
            self.assertIn(("POST", "/launches/original/resume", None), calls)
            self.assertIn(("POST", "/launches/original/rerun", {"eventId": 22}), calls)
            saved = json.loads(record_path.read_text(encoding="utf-8"))
            self.assertIn("submissionNotes", saved)

    def test_purge_requires_explicit_confirmation(self):
        with tempfile.TemporaryDirectory() as folder:
            path = Path(folder) / "record.json"
            path.write_text(json.dumps({"instances": {"original": "a", "rerun": "b"}}), encoding="utf-8")
            with self.assertRaises(exercise.ExerciseError):
                exercise.purge_record("http://127.0.0.1:8000", path, False)


if __name__ == "__main__":
    unittest.main()
