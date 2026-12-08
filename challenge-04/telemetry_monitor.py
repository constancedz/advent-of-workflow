"""One-cycle-per-generation Comet telemetry monitor for Challenge 04."""

from datetime import timedelta

# A short, configurable demo interval. This is a durable Dapr timer in the
# workflow, not a Python sleep.
WAIT_INTERVAL = timedelta(seconds=3)

# The challenge's fixed telemetry table. This activity is deliberately local
# and deterministic: it does not call an external service.
COMET_TELEMETRY = {
    1: {"heartRate": 62, "harnessTension": 310, "flightReady": False},
    2: {"heartRate": 91, "harnessTension": 320, "flightReady": False},
    3: {"heartRate": 70, "harnessTension": 455, "flightReady": False},
    4: {"heartRate": 66, "harnessTension": 300, "flightReady": True},
}


def read_telemetry(_ctx, request: dict) -> dict:
    """Return the challenge table row for the requested reindeer and cycle."""
    reindeer = request.get("reindeer")
    cycle = request.get("cycle")

    if reindeer != "Comet":
        raise ValueError(f"No challenge telemetry is defined for {reindeer!r}")
    if isinstance(cycle, bool) or not isinstance(cycle, int):
        raise ValueError("cycle must be an integer")
    if cycle not in COMET_TELEMETRY:
        raise ValueError(f"No Comet telemetry is defined for cycle {cycle}")

    return {"reindeer": reindeer, "cycle": cycle, **COMET_TELEMETRY[cycle]}


def monitor_workflow(ctx, monitor_input: dict):
    """Read and evaluate exactly one cycle, then stop or continue as new."""
    reindeer = monitor_input["reindeer"]
    cycle = monitor_input["cycle"]
    cycle_budget = monitor_input["cycleBudget"]
    alerts = list(monitor_input.get("alerts", []))

    reading = yield ctx.call_activity(
        read_telemetry,
        input={"reindeer": reindeer, "cycle": cycle},
    )

    if reading["heartRate"] > 85:
        alerts.append(
            {"cycle": cycle, "metric": "heartRate", "value": reading["heartRate"]}
        )
    if reading["harnessTension"] > 400:
        alerts.append(
            {
                "cycle": cycle,
                "metric": "harnessTension",
                "value": reading["harnessTension"],
            }
        )

    # The challenge specifies this order: flight-ready takes precedence over
    # the cycle budget when both conditions are true.
    if reading["flightReady"]:
        status = "flight-ready"
    elif cycle == cycle_budget:
        status = "budget-exhausted"
    else:
        yield ctx.create_timer(WAIT_INTERVAL)
        ctx.continue_as_new(
            {
                "reindeer": reindeer,
                "cycle": cycle + 1,
                "cycleBudget": cycle_budget,
                "alerts": alerts,
            }
        )
        return

    return {
        "reindeer": reindeer,
        "cyclesRun": cycle,
        "alerts": alerts,
        "alertCount": len(alerts),
        "status": status,
    }
