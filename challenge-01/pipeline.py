"""Pure activity logic and deterministic workflow orchestration for Challenge 01."""

CATALOGUE = (
    ("bicycle", "BIK"),
    ("chemistry set", "CHM"),
    ("kite", "KIT"),
    ("puppy", "PUP"),
)
NICE_LIST = {"Ada": 92, "Bo": 50, "Cy": 31}
GIFT_SCORE_THRESHOLD = 70


def extract_wishes(_ctx, letter: dict) -> dict:
    """Activity: return matching wish codes in catalogue order."""
    required = ("letterId", "child", "text")
    if not isinstance(letter, dict) or any(not letter.get(key) for key in required):
        raise ValueError("letter must contain non-empty letterId, child, and text")

    text = letter["text"].casefold()
    wishes = [code for keyword, code in CATALOGUE if keyword in text]
    return {"letterId": letter["letterId"], "child": letter["child"], "wishes": wishes}


def check_nice_list(_ctx, extracted: dict) -> dict:
    """Activity: look up the child and carry the extracted wishes forward."""
    if not isinstance(extracted, dict) or not all(
        key in extracted for key in ("letterId", "child", "wishes")
    ):
        raise ValueError("input must contain letterId, child, and wishes")
    child = extracted["child"]
    if child not in NICE_LIST:
        raise ValueError(f"child {child!r} is not in the configured nice list")
    if not isinstance(extracted["wishes"], list):
        raise ValueError("wishes must be a list")
    return {
        "letterId": extracted["letterId"],
        "child": child,
        "wishes": list(extracted["wishes"]),
        "niceScore": NICE_LIST[child],
    }


def assign_gift(_ctx, scored: dict) -> dict:
    """Activity: assign the appropriate code using the score passed by step 2."""
    if not isinstance(scored, dict) or not all(
        key in scored for key in ("letterId", "child", "wishes", "niceScore")
    ):
        raise ValueError("input must contain letterId, child, wishes, and niceScore")
    letter_id = str(scored["letterId"])
    digits = "".join(character for character in letter_id if character.isdigit())
    if not digits:
        raise ValueError("letterId must contain at least one digit")

    wishes = list(scored["wishes"])
    score = scored["niceScore"]
    if not isinstance(score, (int, float)):
        raise ValueError("niceScore must be numeric")
    if score >= GIFT_SCORE_THRESHOLD:
        # The fixed challenge letter has BIK first in catalogue order.
        wish_code = wishes[0] if wishes else "NONE"
        gift_code = f"GIFT-{wish_code}-{digits}"
    else:
        gift_code = f"COAL-{digits}"
    return {
        "letterId": scored["letterId"],
        "child": scored["child"],
        "wishes": wishes,
        "niceScore": score,
        "giftCode": gift_code,
    }


def pneumatic_letter_workflow(ctx, letter: dict) -> dict:
    """Schedule three separate activities in strict, data-dependent sequence."""
    extracted = yield ctx.call_activity(extract_wishes, input=letter)
    scored = yield ctx.call_activity(check_nice_list, input=extracted)
    assignment = yield ctx.call_activity(assign_gift, input=scored)
    return assignment
