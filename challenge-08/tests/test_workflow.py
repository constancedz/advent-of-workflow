import unittest
from datetime import timedelta

from launch_workflow import launch_workflow, stage_child_workflow, validate_launch_input


class Operation:
    def __init__(self, kind, **values):
        self.kind = kind
        self.__dict__.update(values)


class FakeContext:
    def call_child_workflow(self, workflow, input=None):
        return Operation("child", workflow=workflow, input=input)

    def create_timer(self, delay):
        return Operation("timer", delay=delay)

    def wait_for_external_event(self, name):
        return Operation("event", name=name)


SAMPLE = {
    "missionId": "XMAS-26",
    "stages": ["fuel", "align-gyros", "warm-engines"],
    "holdSeconds": 30,
}


class LaunchWorkflowTests(unittest.TestCase):
    def test_launch_runs_three_stage_children_two_durable_timers_and_ignite(self):
        context = FakeContext()
        workflow = launch_workflow(context, SAMPLE)
        child1 = next(workflow)
        self.assertEqual(child1.kind, "child")
        self.assertIs(child1.workflow, stage_child_workflow)
        self.assertEqual(child1.input, {"stage": "fuel"})

        timer1 = workflow.send({"stage": "fuel", "status": "complete"})
        self.assertEqual(timer1.kind, "timer")
        self.assertEqual(timer1.delay, timedelta(seconds=30))
        child2 = workflow.send(None)
        self.assertEqual(child2.input, {"stage": "align-gyros"})

        timer2 = workflow.send({"stage": "align-gyros", "status": "complete"})
        self.assertEqual(timer2.kind, "timer")
        self.assertEqual(timer2.delay, timedelta(seconds=30))
        child3 = workflow.send(None)
        self.assertEqual(child3.input, {"stage": "warm-engines"})

        event_wait = workflow.send({"stage": "warm-engines", "status": "complete"})
        self.assertEqual(event_wait.kind, "event")
        self.assertEqual(event_wait.name, "go-no-go")
        ignition = workflow.send({"decision": "go"})
        self.assertEqual(ignition.kind, "child")
        self.assertEqual(ignition.input, {"stage": "ignite"})
        with self.assertRaises(StopIteration) as completed:
            workflow.send({"stage": "ignite", "status": "complete"})
        output = completed.exception.value
        self.assertEqual(output["status"], "launched")
        self.assertEqual(output["stagesCompleted"], 4)
        self.assertEqual([row["stage"] for row in output["stageResults"]],
                         ["fuel", "align-gyros", "warm-engines", "ignite"])

    def test_no_go_scrubs_without_ignition(self):
        workflow = launch_workflow(FakeContext(), SAMPLE)
        step = next(workflow)
        for stage in SAMPLE["stages"]:
            if step.kind == "child":
                step = workflow.send({"stage": stage, "status": "complete"})
            if step.kind == "timer":
                step = workflow.send(None)
        self.assertEqual(step.kind, "event")
        with self.assertRaises(StopIteration) as stopped:
            workflow.send({"decision": "no-go"})
        self.assertEqual(stopped.exception.value["status"], "scrubbed")
        self.assertEqual(stopped.exception.value["stagesCompleted"], 3)

    def test_child_returns_stage_completion(self):
        self.assertEqual(stage_child_workflow(None, {"stage": "fuel"}),
                         {"stage": "fuel", "status": "complete"})

    def test_input_validation_rejects_invalid_values(self):
        for invalid in (None, {}, {**SAMPLE, "stages": []},
                        {**SAMPLE, "holdSeconds": True},
                        {**SAMPLE, "stages": ["fuel", ""]}):
            with self.subTest(invalid=invalid), self.assertRaises(ValueError):
                validate_launch_input(invalid)
        self.assertEqual(validate_launch_input(SAMPLE), SAMPLE)


if __name__ == "__main__":
    unittest.main()
