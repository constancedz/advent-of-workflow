"""Activity logic and fan-out/fan-in orchestration for Challenge 02."""

TOY_CATALOGUE = {
    "TRAIN": {"weightGrams": 1200, "defective": False},
    "DOLL": {"weightGrams": 450, "defective": False},
    "KITE": {"weightGrams": 300, "defective": False},
    "ROBOT": {"weightGrams": 2100, "defective": False},
    "DRUM": {"weightGrams": 950, "defective": False},
    "BLOCKS": {"weightGrams": 600, "defective": False},
    "PUZZLE": {"weightGrams": 350, "defective": False},
    "YOYO": {"weightGrams": 80, "defective": True},
}


def manufacture(_ctx, toy_code: str) -> dict:
    """Activity: manufacture one catalogue toy and report its result."""
    # Unknown or malformed codes are represented as defective, not exceptions.
    # Their weight is unknown, so zero is a conservative placeholder.
    item = TOY_CATALOGUE.get(toy_code) if isinstance(toy_code, str) else None
    if item is None:
        return {"toy": toy_code, "weightGrams": 0, "defective": True}
    return {"toy": toy_code, **item}


def build_manifest(crate_id: str, results: list[dict]) -> dict:
    """Build a crate manifest using only completed manufacture activity results."""
    if not isinstance(crate_id, str) or not crate_id:
        raise ValueError("crateId must be a non-empty string")
    if not isinstance(results, list):
        raise ValueError("activity results must be a list")
    if any(not isinstance(result, dict) or not {"toy", "weightGrams", "defective"} <= result.keys() for result in results):
        raise ValueError("each activity result must contain toy, weightGrams, and defective")

    defective = [result["toy"] for result in results if result["defective"]]
    built = [result["toy"] for result in results if not result["defective"]]
    total_weight = sum(result["weightGrams"] for result in results if not result["defective"])
    return {
        "crateId": crate_id,
        "totalToys": len(results),
        "builtCount": len(built),
        "builtToys": built,
        "defectiveToys": defective,
        "totalWeightGrams": total_weight,
    }


def assembly_bay_workflow(ctx, crate: dict) -> dict:
    """Schedule one activity per toy, then wait for all results as one barrier."""
    if not isinstance(crate, dict) or not isinstance(crate.get("toys"), list):
        raise ValueError("crate must contain a toys list")
    crate_id = crate.get("crateId")
    toys = crate["toys"]

    # Keep this as two distinct steps: create every activity task before the
    # single when_all yield. Waiting inside this loop would serialize the bay.
    manufacture_tasks = [
        ctx.call_activity(manufacture, input=toy_code) for toy_code in toys
    ]
    # Dapr Python SDK exposes when_all as a module-level workflow helper.
    from dapr.ext.workflow import when_all

    results = yield when_all(manufacture_tasks)
    return build_manifest(crate_id, results)
