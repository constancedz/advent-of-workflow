"""Exercise app registration with a tiny SDK stub when Dapr isn't installed."""

import importlib
import sys
import types
import unittest
from unittest.mock import patch


class RegistrationStub:
    def __init__(self):
        self.activities = {}
        self.workflows = {}

    def activity(self, *, name):
        return lambda function: self._register(self.activities, name, function)

    def workflow(self, *, name):
        return lambda function: self._register(self.workflows, name, function)

    @staticmethod
    def _register(registry, name, function):
        registry[name] = function
        return function


class DaprRegistrationTests(unittest.TestCase):
    def test_app_registers_three_separate_activities_and_one_workflow(self):
        runtime = RegistrationStub()
        dapr = types.ModuleType("dapr")
        dapr.__path__ = []
        ext = types.ModuleType("dapr.ext")
        ext.__path__ = []
        workflow_sdk = types.ModuleType("dapr.ext.workflow")
        workflow_sdk.WorkflowRuntime = lambda: runtime
        modules = {
            "dapr": dapr,
            "dapr.ext": ext,
            "dapr.ext.workflow": workflow_sdk,
        }
        with patch.dict(sys.modules, modules):
            sys.modules.pop("workflow_app", None)
            try:
                importlib.import_module("workflow_app")
            finally:
                sys.modules.pop("workflow_app", None)

        self.assertEqual(
            set(runtime.activities),
            {"extract_wishes", "check_nice_list", "assign_gift"},
        )
        self.assertEqual(set(runtime.workflows), {"pneumatic_letter_workflow"})
        for name, function in {**runtime.activities, **runtime.workflows}.items():
            self.assertEqual(name, function.__name__, "Scheduled callable names must match registered names")
        self.assertIsNot(runtime.activities["extract_wishes"], runtime.activities["check_nice_list"])
        self.assertIsNot(runtime.activities["check_nice_list"], runtime.activities["assign_gift"])


if __name__ == "__main__":
    unittest.main()
