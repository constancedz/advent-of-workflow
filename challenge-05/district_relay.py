"""District child workflows and station parent workflow for Challenge 05."""


def load_roster(_ctx, request: dict) -> dict:
    """Return the district's household count from the supplied input."""
    district = request.get("district")
    households = request.get("households")
    if not isinstance(district, str) or not district.strip():
        raise ValueError("district must be a non-empty string")
    if isinstance(households, bool) or not isinstance(households, int) or households < 0:
        raise ValueError("households must be a non-negative integer")
    return {"households": households}


def allocate_capacity(_ctx, request: dict) -> dict:
    """Allocate one sleigh load per 50 households, rounding up."""
    households = request.get("households")
    if isinstance(households, bool) or not isinstance(households, int) or households < 0:
        raise ValueError("households must be a non-negative integer")
    return {"sleighLoads": (households + 49) // 50}


def seal_manifest(_ctx, request: dict) -> dict:
    """Return the deterministic manifest ID for a district."""
    district = request.get("district")
    if not isinstance(district, str) or not district.strip():
        raise ValueError("district must be a non-empty string")
    return {"manifestId": f"MAN-{district}"}


def district_plan_workflow(ctx, district_input: dict):
    """Run the three required activities within one child workflow."""
    district = district_input["district"]
    roster = yield ctx.call_activity(
        load_roster,
        input={"district": district, "households": district_input["households"]},
    )
    capacity = yield ctx.call_activity(
        allocate_capacity,
        input={"households": roster["households"]},
    )
    manifest = yield ctx.call_activity(
        seal_manifest,
        input={"district": district},
    )
    return {
        "district": district,
        "households": roster["households"],
        "sleighLoads": capacity["sleighLoads"],
        "manifestId": manifest["manifestId"],
    }


def station_plan_workflow(ctx, plan_input: dict):
    """Start one child per district and total only the children's results."""
    district_plans = []
    for district_input in plan_input["districts"]:
        child_result = yield ctx.call_child_workflow(
            district_plan_workflow,
            input=district_input,
        )
        district_plans.append(child_result)

    return {
        "planId": plan_input["planId"],
        "districts": district_plans,
        "totalHouseholds": sum(plan["households"] for plan in district_plans),
        "totalSleighLoads": sum(plan["sleighLoads"] for plan in district_plans),
    }
