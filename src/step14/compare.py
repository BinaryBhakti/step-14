"""Find the most similar good run and where the two part ways, using DIFF TRAJECTORIES."""
from collections import Counter
from difflib import SequenceMatcher

from .db import quote
from .load import trace_id_for


def nearest_good_run(db, run, good_ids):
    """The good run that shares the most tools with this one."""
    tools = {s["tool"] for s in run["steps"] if s["tool"]}
    best, best_score = None, 0.5  # below half the tools in common, a comparison says nothing
    for run_id in good_ids:
        if run_id == run["run_id"]:
            continue
        rows = db.query(f"SELECT DISTINCT tool_name FROM spans WHERE trace_id = {quote(trace_id_for(run_id))} AND kind = 'TOOL'")
        other = {r["tool_name"] for r in rows}
        score = len(tools & other) / max(len(tools | other), 1)
        if score > best_score:
            best, best_score = run_id, score
    return best


def compare(db, run, good_id):
    rows = db.query(f"DIFF TRAJECTORIES {quote(trace_id_for(good_id))} VS {quote(trace_id_for(run['run_id']))}")
    if rows and "op" not in rows[0]:  # TrajectDB before 1.13 only says whether two runs differ, not where
        rows = _align(db.run(good_id)["steps"], run["steps"])
    return {"good_run": good_id, "changes": rows}


def tool_changes(rows):
    """Only what a reader can act on: tools that ran in one run and not the other, or that failed in just one of them."""
    rows = [c for c in rows if "TOOL:" in c["label_a"] + c["label_b"]]
    name = {id(c): (c["label_a"] if c["op"] == "ONLY_A" else c["label_b"]).split("TOOL:")[-1] for c in rows}
    only_a, only_b = (Counter(name[id(c)] for c in rows if c["op"] == op) for op in ("ONLY_A", "ONLY_B"))
    moved = {"ONLY_A": only_a & only_b, "ONLY_B": only_a & only_b}  # ran in both, just at another point
    kept = []
    for c in rows:
        if c["op"] in moved:
            if moved[c["op"]][name[id(c)]]:
                moved[c["op"]][name[id(c)]] -= 1
            else:
                kept.append(c)
        elif c["op"] == "CHANGED" and ("OK -> ERROR" in c["detail"] or "ERROR -> OK" in c["detail"]):
            kept.append(c)
    return kept


def _align(good, bad):
    """The same rows newer versions of TrajectDB return, with step numbers counted from the run's first step."""
    a, b = ([f"{s['kind']}:{s['tool'] or 'llm'}" for s in steps] for steps in (good, bad))
    rows = []
    for tag, a1, a2, b1, b2 in SequenceMatcher(None, a, b, autojunk=False).get_opcodes():
        if tag == "equal":
            rows += [{"op": "SAME", "step_a": i + 1, "step_b": b1 + i - a1 + 1, "label_a": a[i], "label_b": a[i]} for i in range(a1, a2)]
        else:
            rows += [{"op": "ONLY_A", "step_a": i + 1, "step_b": None, "label_a": a[i], "label_b": "-"} for i in range(a1, a2)]
            rows += [{"op": "ONLY_B", "step_a": None, "step_b": i + 1, "label_a": "-", "label_b": b[i]} for i in range(b1, b2)]
    return rows
