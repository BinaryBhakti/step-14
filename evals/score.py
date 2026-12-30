"""Score Step 14 against labelled runs.

  python evals/score.py planted practice            rules only
  python evals/score.py planted practice --model    with the AI investigator
"""
import argparse
import collections
import json
import os
import time
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path

from step14.checks import is_error
from step14.db import DB
from step14.diagnose import diagnose
from step14.load import load_runs


def baseline(run):
    """What a log search does: blame the first error, otherwise call it healthy."""
    step = next((s["step"] for s in run["steps"] if is_error(s)), None)
    return {"verdict": "failed" if step is not None else "healthy", "step": step}


def tally(results, labels):
    c = collections.Counter()
    for run_id, r in results.items():
        label = labels[run_id]
        c["failed" if label["failed"] else "healthy"] += 1
        if label["failed"]:
            c["found"] += r["verdict"] == "failed"
            c["exact"] += r["verdict"] == "failed" and r["step"] in label["accept"]
        else:
            c["false_alarms"] += r["verdict"] == "failed"
        c["not_sure"] += r["verdict"] == "not_sure"
    return {k: c[k] for k in ("failed", "found", "exact", "healthy", "false_alarms", "not_sure")}


def main():
    p = argparse.ArgumentParser()
    p.add_argument("dataset", choices=["planted", "who_and_when"])
    p.add_argument("split", choices=["practice", "locked"])
    p.add_argument("--model", action="store_true")
    p.add_argument("--claude-code", metavar="MODEL", help="development only: use your own Claude Code login, for example haiku")
    p.add_argument("--limit", type=int)
    p.add_argument("--only", default="", help="only runs whose ID starts with this")
    p.add_argument("--misses", action="store_true")
    a = p.parse_args()
    if a.claude_code:
        a.model = True
        os.environ["STEP14_MODEL"] = a.claude_code
    folder = Path("data") / a.dataset
    labels = json.loads((folder / f"{a.split}_labels.json").read_text())
    runs = [r for r in load_runs(folder / a.split) if r["run_id"].startswith(a.only)][:a.limit]
    db = DB.connect()
    db.ingest(runs)
    investigator = None
    if a.model:
        from step14.investigate import Investigator
        from step14.tracing import start_tracing
        start_tracing()
        investigator = Investigator(db)
        if a.claude_code:
            from claude_code import ClaudeCode
            investigator.client = ClaudeCode(a.claude_code)
    start, ours = time.time(), {}

    def one(run):
        return run, diagnose(db, run["run_id"], investigator, assume_failed=a.dataset == "who_and_when")

    pool = ThreadPoolExecutor(3 if a.claude_code else 1)
    for run, result in pool.map(one, runs):
        ours[run["run_id"]] = result
        if a.model:
            r = ours[run["run_id"]]
            print(f"{len(ours)}/{len(runs)} {run['run_id']} want {labels[run['run_id']]['step']} got {r['verdict']} {r['step']} "
                  f"({r['found_by']}, {time.time() - start:.0f}s)", flush=True)
    report = {"dataset": a.dataset, "split": a.split, "model": a.model, "seconds": round(time.time() - start, 1),
              "baseline": tally({r["run_id"]: baseline(r) for r in runs}, labels), "step14": tally(ours, labels)}
    if a.claude_code:
        report["model"] = f"Claude {a.claude_code}, through Claude Code"
        print(f"{investigator.client.calls} model calls, worth ${investigator.client.usd:.2f} at API prices")
    print(json.dumps(report, indent=1))
    by_cause = collections.defaultdict(lambda: [0, 0])
    for run_id, r in ours.items():
        cause = labels[run_id]["cause"] or "healthy"
        good = r["step"] in labels[run_id]["accept"] if labels[run_id]["failed"] else r["verdict"] != "failed"
        by_cause[cause][0] += good
        by_cause[cause][1] += 1
        if a.misses and not good:
            print(run_id, labels[run_id]["cause"], "want", labels[run_id]["accept"], "got", r["verdict"], r["step"], r["cause"], "|", r["why"][:150])
    if a.dataset == "planted":
        print({k: f"{v[0]}/{v[1]}" for k, v in sorted(by_cause.items())})
    Path("results").mkdir(exist_ok=True)
    Path(f"results/{a.dataset}-{a.split}-{'model' if a.model else 'rules'}.json").write_text(json.dumps({"report": report, "results": ours}, indent=1))


if __name__ == "__main__":
    main()
