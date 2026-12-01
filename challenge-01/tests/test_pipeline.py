import unittest

from pipeline import (
    assign_gift,
    check_nice_list,
    extract_wishes,
    pneumatic_letter_workflow,
)


SAMPLE_LETTER = {
    "letterId": "L-0042",
    "child": "Ada",
    "text": "Dear Santa, I would like a Bicycle, a Chemistry Set and a puppy. Love, Ada",
}


class ActivityTests(unittest.TestCase):
    def test_fixed_input_gives_expected_codes_score_and_gift(self):
        extracted = extract_wishes(None, SAMPLE_LETTER)
        scored = check_nice_list(None, extracted)
        result = assign_gift(None, scored)
        self.assertEqual(extracted["wishes"], ["BIK", "CHM", "PUP"])
        self.assertEqual(scored["niceScore"], 92)
        self.assertEqual(
            result,
            {
                "letterId": "L-0042",
                "child": "Ada",
                "wishes": ["BIK", "CHM", "PUP"],
                "niceScore": 92,
                "giftCode": "GIFT-BIK-0042",
            },
        )

    def test_catalogue_order_not_letter_order_and_case_insensitive(self):
        letter = {
            "letterId": "L-9",
            "child": "Bo",
            "text": "PUPPY, then KITE, then bicycle and CHEMISTRY SET",
        }
        self.assertEqual(
            extract_wishes(None, letter)["wishes"], ["BIK", "CHM", "KIT", "PUP"]
        )

    def test_low_score_uses_coal_and_preserves_wishes(self):
        scored = check_nice_list(
            None,
            {"letterId": "L-0007", "child": "Cy", "wishes": ["KIT"]},
        )
        result = assign_gift(None, scored)
        self.assertEqual(scored["niceScore"], 31)
        self.assertEqual(result["giftCode"], "COAL-0007")
        self.assertEqual(result["wishes"], ["KIT"])

    def test_score_at_threshold_gets_gift(self):
        result = assign_gift(
            None,
            {"letterId": "L-0070", "child": "Ada", "wishes": ["CHM"], "niceScore": 70},
        )
        self.assertEqual(result["giftCode"], "GIFT-CHM-0070")

    def test_unknown_child_fails_closed(self):
        with self.assertRaisesRegex(ValueError, "not in the configured nice list"):
            check_nice_list(
                None,
                {"letterId": "L-1", "child": "Una", "wishes": []},
            )


class WorkflowChainingTests(unittest.TestCase):
    def test_three_activities_are_scheduled_once_in_order_with_carried_outputs(self):
        class Call:
            def __init__(self, activity, activity_input):
                self.activity = activity
                self.activity_input = activity_input

        class FakeContext:
            def __init__(self):
                self.calls = []

            def call_activity(self, activity, *, input):
                call = Call(activity, input)
                self.calls.append(call)
                return call

        ctx = FakeContext()
        workflow = pneumatic_letter_workflow(ctx, SAMPLE_LETTER)

        first = next(workflow)
        self.assertIs(first, ctx.calls[0])
        self.assertIs(first.activity, extract_wishes)
        self.assertEqual(first.activity_input, SAMPLE_LETTER)
        extracted = extract_wishes(None, first.activity_input)

        second = workflow.send(extracted)
        self.assertIs(second, ctx.calls[1])
        self.assertIs(second.activity, check_nice_list)
        self.assertEqual(second.activity_input, extracted)
        scored = check_nice_list(None, second.activity_input)

        third = workflow.send(scored)
        self.assertIs(third, ctx.calls[2])
        self.assertIs(third.activity, assign_gift)
        self.assertEqual(third.activity_input, scored)
        expected = assign_gift(None, third.activity_input)

        with self.assertRaises(StopIteration) as completed:
            workflow.send(expected)
        self.assertEqual(completed.exception.value, expected)
        self.assertEqual(
            [call.activity for call in ctx.calls],
            [extract_wishes, check_nice_list, assign_gift],
        )
        self.assertEqual(len(ctx.calls), 3)


if __name__ == "__main__":
    unittest.main()
