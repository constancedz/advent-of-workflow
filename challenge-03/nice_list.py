"""Scoring and orchestration for Challenge 03: The Nice List Terminal."""

from datetime import timedelta
from math import isfinite

EVENT_NAME = "verdict"
TIMER_TIMEOUT = timedelta(seconds=30)
DEFAULT_VERDICT = "nice"
VALID_VERDICTS = frozenset({"nice", "naughty"})


def score_conduct(_activity_context, child_record):
    """Return the sum of the input deeds' points; this activity has no dependencies."""
    if not isinstance(child_record, dict):
        raise ValueError("workflow input must be a JSON object")

    deeds = child_record.get("deeds")
    if not isinstance(deeds, list):
        raise ValueError("workflow input must contain a deeds list")

    points = []
    for index, deed in enumerate(deeds):
        if not isinstance(deed, dict):
            raise ValueError(f"deed {index} must be a JSON object")
        value = deed.get("points")
        if isinstance(value, bool) or not isinstance(value, (int, float)):
            raise ValueError(f"deed {index} must have numeric points")
        if isinstance(value, float) and not isfinite(value):
            raise ValueError(f"deed {index} points must be finite")
        points.append(value)

    return sum(points)


def band_for_score(score):
    """Return the challenge's conduct band for a computed score."""
    if score < 40:
        return "naughty"
    if score <= 60:
        return "grey"
    return "nice"


def _verdict_from_event(payload):
    if not isinstance(payload, dict) or payload.get("verdict") not in VALID_VERDICTS:
        raise ValueError('verdict event must be {"verdict": "nice"} or {"verdict": "naughty"}')
    return payload["verdict"]


def nice_list_workflow(ctx, child_record):
    """Score a child and race a durable verdict event against a durable timer if grey."""
    score = yield ctx.call_activity("score-conduct", input=child_record)
    band = band_for_score(score)

    if band == "grey":
        # Import inside the workflow so the scoring activity and offline tests need no SDK.
        from dapr.ext.workflow import when_any

        verdict_task = ctx.wait_for_external_event(EVENT_NAME)
        timer_task = ctx.create_timer(TIMER_TIMEOUT)
        winner = yield when_any([verdict_task, timer_task])

        if winner == timer_task:
            verdict = DEFAULT_VERDICT
            decider = "timeout"
        else:
            payload = yield verdict_task
            verdict = _verdict_from_event(payload)
            decider = "operator"
    else:
        # Clear-cut scores are decided automatically and never wait for an event.
        verdict = band
        decider = "automatic"

    return {
        "score": score,
        "band": band,
        "verdict": verdict,
        "decider": decider,
        "giftBudget": 100 if verdict == "nice" else 0,
    }
