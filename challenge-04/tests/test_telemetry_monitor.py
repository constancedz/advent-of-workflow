"""Offline tests for one-cycle monitor orchestration and its activity."""

import importlib
import sys
import types
import unittest
from datetime import timedelta
from unittest.mock import patch

from telemetry_monitor import (
    COMET_TELEMETRY,
    WAIT_INTERVAL,
    monitor_workflow,
    read_telemetry,
)


class FakeTask:
    def __init__(self, name):
        self.name = name


class FakeContext:
    def __init__(self):
        self.activity_task = FakeTask("activity")
        self.timer_task = FakeTask("timer")
        self.activity_call = None
        self.timer_duration = None
        self.continued_input = None

    def call_activity(self, name, *, input):
        self.activity_call = (name, input)
        return self.activity_task

    def create_timer(self, duration):
        self.timer_duration = duration
        return self.timer_task

    def continue_as_new(self, input):
        self.continued_input = input


class TelemetryMonitorTests(unittest.TestCase):
    def setUp(self):
        self.input = {
            "reindeer": "Comet",
            "cycle": 1,
            "cycleBudget": 6,
            "alerts": [],
        }

    def run_generation(self, monitor_input, reading):
        context = FakeContext()
        workflow = monitor_workflow(context, monitor_input)
        self.assertIs(next(workflow), context.activity_task)
        self.assertEqual(
            context.activity_call,
            (read_telemetry, {"reindeer": monitor_input["reindeer"], "cycle": monitor_input["cycle"]}),
        )
        return context, workflow, reading

    def test_activity_returns_comet_telemetry_for_each_table_row(self):
        for cycle, expected in COMET_TELEMETRY.items():
            with self.subTest(cycle=cycle):
                self.assertEqual(
                    read_telemetry(None, {"reindeer": "Comet", "cycle": cycle}),
                    {"reindeer": "Comet", "cycle": cycle, **expected},
                )

    def test_activity_rejects_unknown_reindeer_and_cycles(self):
        with self.assertRaises(ValueError):
            read_telemetry(None, {"reindeer": "Dasher", "cycle": 1})
        with self.assertRaises(ValueError):
            read_telemetry(None, {"reindeer": "Comet", "cycle": 5})
        with self.assertRaises(ValueError):
            read_telemetry(None, {"reindeer": "Comet", "cycle": True})

    def test_first_generation_uses_durable_timer_and_continues_with_next_state(self):
        context, workflow, reading = self.run_generation(
            self.input,
            read_telemetry(None, {"reindeer": "Comet", "cycle": 1}),
        )
        self.assertIs(workflow.send(reading), context.timer_task)
        self.assertEqual(context.timer_duration, WAIT_INTERVAL)
        with self.assertRaises(StopIteration):
            workflow.send(None)

        self.assertEqual(
            context.continued_input,
            {
                "reindeer": "Comet",
                "cycle": 2,
                "cycleBudget": 6,
                "alerts": [],
            },
        )

    def test_heart_rate_alert_is_carried_forward(self):
        monitor_input = {**self.input, "cycle": 2}
        context, workflow, reading = self.run_generation(
            monitor_input,
            read_telemetry(None, {"reindeer": "Comet", "cycle": 2}),
        )
        self.assertIs(workflow.send(reading), context.timer_task)
        with self.assertRaises(StopIteration):
            workflow.send(None)

        self.assertEqual(
            context.continued_input["alerts"],
            [{"cycle": 2, "metric": "heartRate", "value": 91}],
        )
        self.assertEqual(context.continued_input["cycle"], 3)

    def test_harness_alert_is_added_to_prior_alerts(self):
        prior = [{"cycle": 2, "metric": "heartRate", "value": 91}]
        monitor_input = {**self.input, "cycle": 3, "alerts": prior}
        context, workflow, reading = self.run_generation(
            monitor_input,
            read_telemetry(None, {"reindeer": "Comet", "cycle": 3}),
        )
        self.assertIs(workflow.send(reading), context.timer_task)
        with self.assertRaises(StopIteration):
            workflow.send(None)

        self.assertEqual(
            context.continued_input["alerts"],
            prior + [{"cycle": 3, "metric": "harnessTension", "value": 455}],
        )

    def test_flight_ready_stops_with_full_cumulative_output(self):
        alerts = [
            {"cycle": 2, "metric": "heartRate", "value": 91},
            {"cycle": 3, "metric": "harnessTension", "value": 455},
        ]
        monitor_input = {**self.input, "cycle": 4, "alerts": alerts}
        context, workflow, reading = self.run_generation(
            monitor_input,
            read_telemetry(None, {"reindeer": "Comet", "cycle": 4}),
        )
        with self.assertRaises(StopIteration) as completed:
            workflow.send(reading)

        self.assertIsNone(context.timer_duration)
        self.assertIsNone(context.continued_input)
        self.assertEqual(
            completed.exception.value,
            {
                "reindeer": "Comet",
                "cyclesRun": 4,
                "alerts": alerts,
                "alertCount": 2,
                "status": "flight-ready",
            },
        )

    def test_cycle_budget_stops_when_flight_is_not_ready(self):
        context, workflow, reading = self.run_generation(
            {**self.input, "cycleBudget": 1},
            read_telemetry(None, {"reindeer": "Comet", "cycle": 1}),
        )
        with self.assertRaises(StopIteration) as completed:
            workflow.send(reading)

        self.assertEqual(completed.exception.value["status"], "budget-exhausted")
        self.assertIsNone(context.timer_duration)
        self.assertIsNone(context.continued_input)

    def test_thresholds_are_strictly_above_the_limits(self):
        context, workflow, reading = self.run_generation(
            {**self.input, "cycleBudget": 1},
            {
                "reindeer": "Comet",
                "cycle": 1,
                "heartRate": 85,
                "harnessTension": 400,
                "flightReady": False,
            },
        )
        with self.assertRaises(StopIteration) as completed:
            workflow.send(reading)

        self.assertEqual(completed.exception.value["alerts"], [])
        self.assertEqual(completed.exception.value["alertCount"], 0)

    def test_flight_ready_has_precedence_over_exhausted_budget(self):
        context, workflow, reading = self.run_generation(
            {**self.input, "cycle": 4, "cycleBudget": 4},
            read_telemetry(None, {"reindeer": "Comet", "cycle": 4}),
        )
        with self.assertRaises(StopIteration) as completed:
            workflow.send(reading)
        self.assertEqual(completed.exception.value["status"], "flight-ready")

    def test_official_input_completes_after_four_generations(self):
        state = dict(self.input)
        result = None

        for expected_cycle in range(1, 5):
            self.assertEqual(state["cycle"], expected_cycle)
            context = FakeContext()
            workflow = monitor_workflow(context, state)
            self.assertIs(next(workflow), context.activity_task)
            activity_input = context.activity_call[1]
            reading = read_telemetry(None, activity_input)

            if expected_cycle < 4:
                self.assertIs(workflow.send(reading), context.timer_task)
                self.assertEqual(context.timer_duration, timedelta(seconds=3))
                with self.assertRaises(StopIteration):
                    workflow.send(None)
                state = context.continued_input
                self.assertIsNotNone(state)
            else:
                with self.assertRaises(StopIteration) as completed:
                    workflow.send(reading)
                result = completed.exception.value
                self.assertIsNone(context.continued_input)

        self.assertEqual(
            result,
            {
                "reindeer": "Comet",
                "cyclesRun": 4,
                "alerts": [
                    {"cycle": 2, "metric": "heartRate", "value": 91},
                    {"cycle": 3, "metric": "harnessTension", "value": 455},
                ],
                "alertCount": 2,
                "status": "flight-ready",
            },
        )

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
                self.assertEqual(app.runtime.activities, [("read-telemetry", read_telemetry)])
                self.assertEqual(app.runtime.workflows, [("monitor_workflow", monitor_workflow)])
        finally:
            sys.modules.pop("workflow_app", None)


if __name__ == "__main__":
    unittest.main()
