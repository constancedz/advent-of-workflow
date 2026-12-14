"""Challenge 07: sequential sleigh reservations with saga compensation.

Reservation activities are pure functions of the booking input. The Dapr
workflow runtime owns retries; this module owns the deterministic sequence and
reverse-order compensation.
"""

from datetime import timedelta


class PilotUnavailableError(RuntimeError):
    """Raised on every pilot assignment attempt when the input says unavailable."""


def _text(booking: dict, key: str) -> str:
    value = booking.get(key)
    if not isinstance(value, str) or not value.strip():
        raise ValueError(f"{key} must be a non-empty string")
    return value


def _quantity(booking: dict) -> int:
    quantity = booking.get("quantity")
    if isinstance(quantity, bool) or not isinstance(quantity, int) or quantity <= 0:
        raise ValueError("quantity must be a positive integer")
    return quantity


def _booking_id(booking: dict) -> str:
    return _text(booking, "bookingId")


def reserve_stock(_ctx, booking: dict) -> dict:
    """Reserve the requested quantity of the requested toy."""
    return {
        "bookingId": _booking_id(booking),
        "toy": _text(booking, "toy"),
        "quantity": _quantity(booking),
        "status": "reserved",
    }


def reserve_wrapping_line(_ctx, booking: dict) -> dict:
    """Reserve the named wrapping line."""
    return {
        "bookingId": _booking_id(booking),
        "wrappingLine": _text(booking, "wrappingLine"),
        "status": "reserved",
    }


def reserve_sleigh_bay(_ctx, booking: dict) -> dict:
    """Reserve the named sleigh bay."""
    return {
        "bookingId": _booking_id(booking),
        "sleighBay": _text(booking, "sleighBay"),
        "status": "reserved",
    }


def assign_pilot(_ctx, booking: dict) -> dict:
    """Assign the pilot, failing on each call if the supplied input says so."""
    pilot = _text(booking, "pilot")
    available = booking.get("pilotAvailable")
    if not isinstance(available, bool):
        raise ValueError("pilotAvailable must be a boolean")
    if not available:
        raise PilotUnavailableError(f"pilot {pilot} is unavailable")
    return {"bookingId": _booking_id(booking), "pilot": pilot, "status": "assigned"}


def release_stock(_ctx, booking: dict) -> dict:
    """Release the previously reserved toy stock."""
    return {
        "bookingId": _booking_id(booking),
        "toy": _text(booking, "toy"),
        "quantity": _quantity(booking),
        "status": "released",
    }


def release_wrapping_line(_ctx, booking: dict) -> dict:
    """Release the previously reserved wrapping line."""
    return {
        "bookingId": _booking_id(booking),
        "wrappingLine": _text(booking, "wrappingLine"),
        "status": "released",
    }


def release_sleigh_bay(_ctx, booking: dict) -> dict:
    """Release the previously reserved sleigh bay."""
    return {
        "bookingId": _booking_id(booking),
        "sleighBay": _text(booking, "sleighBay"),
        "status": "released",
    }


def sleigh_bay_rollback_workflow(ctx, booking: dict, workflow_api):
    """Run four reservations in order, then compensate completed work on failure."""
    if not isinstance(booking, dict):
        raise ValueError("booking input must be an object")

    # Declared in the workflow and attached to every reservation scheduling call.
    retry_policy = workflow_api.RetryPolicy(
        max_number_of_attempts=3,
        first_retry_interval=timedelta(seconds=1),
        backoff_coefficient=2.0,
        max_retry_interval=timedelta(seconds=4),
    )

    reservations = [
        ("reserve-stock", reserve_stock, "release-stock", release_stock),
        ("reserve-wrapping-line", reserve_wrapping_line, "release-wrapping-line", release_wrapping_line),
        ("reserve-sleigh-bay", reserve_sleigh_bay, "release-sleigh-bay", release_sleigh_bay),
        ("assign-pilot", assign_pilot, None, None),
    ]
    completed = []
    compensations = []
    failed_step = None

    for step_name, activity, release_name, release_activity in reservations:
        try:
            yield ctx.call_activity(activity, input=booking, retry_policy=retry_policy)
            completed.append((step_name, release_name, release_activity))
        except Exception:
            # The SDK raises here only once that activity's retry policy is spent.
            failed_step = step_name
            break

    if failed_step is not None:
        for _step_name, release_name, release_activity in reversed(completed):
            # Only successfully completed reservations have release activities.
            yield ctx.call_activity(release_activity, input=booking)
            compensations.append(release_name)
        return {
            "bookingId": _booking_id(booking),
            "status": "compensated",
            "failedStep": failed_step,
            "completedSteps": [step for step, _release, _activity in completed],
            "compensations": compensations,
            "compensationsRun": len(compensations),
        }

    return {
        "bookingId": _booking_id(booking),
        "status": "booked",
        "completedSteps": [step for step, _release, _activity in completed],
        "compensations": [],
        "compensationsRun": 0,
    }
