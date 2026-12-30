"""Find the most similar good run and where the two part ways, using DIFF TRAJECTORIES."""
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
    return {"good_run": good_id, "changes": rows}
