"""Deterministic workflow definitions for Advent of Workflow Challenge 08."""

from datetime import timedelta

GO_NO_GO_EVENT = "go-no-go"


def validate_launch_input(payload):
    """Validate and copy the public challenge input before scheduling."""
    if not isinstance(payload, dict):
        raise ValueError("request body must be a JSON object")
    mission_id = payload.get("missionId")
    stages = payload.get("stages")
    hold_seconds = payload.get("holdSeconds")
    if not isinstance(mission_id, str) or not mission_id.strip():
        raise ValueError("missionId must be a non-empty string")
    if not isinstance(stages, list) or not stages:
        raise ValueError("stages must be a non-empty array")
    if any(not isinstance(stage, str) or not stage.strip() for stage in stages):
        raise ValueError("every stage must be a non-empty string")
    if isinstance(hold_seconds, bool) or not isinstance(hold_seconds, int) or hold_seconds < 0:
        raise ValueError("holdSeconds must be a non-negative integer")
    return {
        "missionId": mission_id.strip(),
        "stages": [stage.strip() for stage in stages],
        "holdSeconds": hold_seconds,
    }


def stage_child_workflow(ctx, stage_input):
    """A deliberately side-effect-free child workflow for one launch stage."""
    stage = stage_input.get("stage") if isinstance(stage_input, dict) else None
    if not isinstance(stage, str) or not stage:
        raise ValueError("child workflow requires a stage name")
    return {"stage": stage, "status": "complete"}


def launch_workflow(ctx, launch_input):
    """Run stages as child workflows, wait durably between them, then await go/no-go."""
    launch = validate_launch_input(launch_input)
    completed = []
    for index, stage in enumerate(launch["stages"]):
        result = yield ctx.call_child_workflow(
            stage_child_workflow,
            input={"stage": stage},
        )
        completed.append(result)
        if index < len(launch["stages"]) - 1:
            yield ctx.create_timer(timedelta(seconds=launch["holdSeconds"]))

    event = yield ctx.wait_for_external_event(GO_NO_GO_EVENT)
    if not isinstance(event, dict) or event.get("decision") not in ("go", "no-go"):
        raise ValueError("go-no-go event must contain decision 'go' or 'no-go'")

    if event["decision"] == "no-go":
        return {
            "missionId": launch["missionId"],
            "status": "scrubbed",
            "stagesCompleted": len(completed),
            "stageResults": completed,
        }

    ignition = yield ctx.call_child_workflow(
        stage_child_workflow,
        input={"stage": "ignite"},
    )
    completed.append(ignition)
    return {
        "missionId": launch["missionId"],
        "status": "launched",
        "stagesCompleted": len(completed),
        "stageResults": completed,
    }
