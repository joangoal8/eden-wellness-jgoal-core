"""Weekly review (as @eden/domain review.ts)."""
import copy

MAX_LEARNING_MINUTES = 120
LEARNING_STEP = 5


def adapt_profile_after_review(profile: dict, direction: str) -> dict:
    """
    Adapts next week to how this one felt. Training keeps its length either way: simplifying trims
    complements and optional practices, growing adds a little learning time.
    """
    adapted = copy.deepcopy(profile)
    routines = adapted["routines"]
    if direction == "simplify":
        adapted["complementScale"] = 0.5
        routines["sauna"]["enabled"] = False
        routines["cold"]["enabled"] = False
    elif direction == "grow":
        adapted["complementScale"] = 1
        routines["learning"]["minutes"] = min(MAX_LEARNING_MINUTES, routines["learning"]["minutes"] + LEARNING_STEP)
    return adapted
