"""Check saved results with Future AGI's Agent Learning Kit. Runs on this computer, no key needed.

  python evals/future_agi.py planted practice rules

exact_step: the blamed step is one the label accepts.   proof_is_real: every quote is in the step it names.
"""
import json
import sys
from pathlib import Path

from fi.evals import evaluate

from step14.checks import content
from step14.load import load_runs
from step14.verify import squash


def main(dataset, split, mode):
    folder = Path("data") / dataset
    labels = json.loads((folder / f"{split}_labels.json").read_text())
    runs = {r["run_id"]: r for r in load_runs(folder / split)}
    results = json.loads(Path(f"results/{dataset}-{split}-{mode}.json").read_text())["results"]
    rows = []
    for run_id, r in results.items():
        accept = [str(s) for s in labels[run_id]["accept"]]
        said = str(r["step"]) if r["verdict"] == "failed" else r["verdict"]
        want = (said if said in accept else accept[0]) if accept else "healthy"
        rows.append(("exact_step", run_id, evaluate("exact_match", output=said, expected_output=want)))
        for p in r["proof"]:
            step = next(s for s in runs[run_id]["steps"] if s["step"] == p["step"])
            rows.append(("proof_is_real", run_id, evaluate("contains", output=squash(content(step)), config={"keyword": squash(p["quote"])})))
    for name in ("exact_step", "proof_is_real"):
        scores = [e.passed for n, _, e in rows if n == name]
        print(f"{name}: {sum(scores)}/{len(scores)} passed")
        for n, run_id, e in rows:
            if n == name and not e.passed:
                print("   ", run_id, e.reason)
    Path(f"results/future-agi-{dataset}-{split}-{mode}.json").write_text(
        json.dumps([{"eval": n, "run_id": i, "score": e.score, "passed": e.passed, "reason": e.reason} for n, i, e in rows], indent=1))


if __name__ == "__main__":
    main(*sys.argv[1:4])
