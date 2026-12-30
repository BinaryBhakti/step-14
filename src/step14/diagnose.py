"""Turn a recorded run into one verdict: failed, healthy or not_sure."""
from .checks import find_suspects

FIXES = {
    "ignored_error": "Stop or retry when this tool fails, and tell the user if it still fails.",
    "ignored_empty": "Treat an empty result as \"not found\", and ask or search again instead of filling the gap.",
    "invented_value": "Only pass on IDs and amounts that came from the goal or an earlier tool result.",
    "false_claim": "Build the final message from the actions that really succeeded.",
    "duplicate_action": "Add an idempotency key, or check whether the action was already done before repeating it.",
    "loop": "Stop after two identical calls with the same result, and change the approach.",
    "wrong_target": "Before acting, check that the chosen item is the one the goal asks for.",
    "over_limit": "Check the limit in code before the action, and ask a person when it is exceeded.",
    "misreported": "Copy values in the final message from the tool results.",
    "skipped_check": "Block the action in code until the required check has run.",
}


def diagnose(db, run_id, investigator=None, memory=None, good_ids=(), assume_failed=False):
    run = db.run(run_id)
    suspects = find_suspects(db, run)
    strong = [s for s in suspects if s["strong"]]
    result = {"run_id": run_id, "goal": run["goal"], "suspects": suspects, "rejected_proofs": 0}
    if strong:
        first = strong[0]
        return {**result, "verdict": "failed", **{k: first[k] for k in ("step", "cause", "why", "proof")},
                "fix": FIXES[first["cause"]], "found_by": "rules"}
    if investigator:
        from .compare import nearest_good_run
        lessons = memory.lessons(run["goal"], run_id) if memory else []
        good_id = nearest_good_run(db, run, good_ids) if good_ids else None
        return {**result, **investigator.run(run, suspects, lessons, good_id, assume_failed), "found_by": "investigator"}
    verdict = "not_sure" if suspects or assume_failed else "healthy"
    return {**result, "verdict": verdict, "step": None, "cause": None, "why": suspects[0]["why"] if suspects else "",
            "proof": [], "fix": "", "found_by": "rules"}
