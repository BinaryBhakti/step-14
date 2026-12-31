"""Command line: step14 diagnose <file or folder>, step14 serve."""
import argparse
import json
from pathlib import Path

from .db import DB
from .diagnose import diagnose
from .load import load_runs


def diagnose_all(db, runs, use_model=True, assume_failed=False, on_result=lambda r: None):
    """Rules first on every run, so the healthy ones can serve as comparisons, then the investigator."""
    from .compare import compare, nearest_good_run, tool_changes
    from .memory import Memory
    db.ingest(runs)
    ids = [r["run_id"] for r in runs]
    quick = {i: diagnose(db, i, assume_failed=assume_failed) for i in ids}
    good_ids = [i for i in ids if quick[i]["verdict"] == "healthy"]
    investigator = None
    if use_model:
        from .investigate import Investigator
        investigator, memory = Investigator(db), Memory(db)
    results = []
    for run_id in ids:
        result = quick[run_id]
        if investigator and result["verdict"] != "failed":
            result = diagnose(db, run_id, investigator, memory, good_ids, assume_failed)
        result["split"] = None
        results.append(result)
        on_result(result)
    # Compare last: only now is it known which runs really worked.
    good_ids = [r["run_id"] for r in results if r["verdict"] == "healthy"]
    for result in results:
        if result["verdict"] == "failed":
            run = db.run(result["run_id"])
            good = nearest_good_run(db, run, good_ids)
            if good:
                result["split"] = {"good_run": good, "changes": tool_changes(compare(db, run, good)["changes"])}
    return results


def show(result):
    where = f"step {result['step']} ({result['cause']})" if result["verdict"] == "failed" else ""
    print(f"{result['run_id']}: {result['verdict'].replace('_', ' ')} {where}")
    if result["why"]:
        print(f"    {result['why']}")
    for p in result["proof"]:
        print(f"    proof, step {p['step']}: {' '.join(p['quote'].split())[:140]}")
    if result["fix"]:
        print(f"    fix: {result['fix']}")


def main():
    parser = argparse.ArgumentParser(prog="step14", description="Find the step that broke an AI agent run.")
    commands = parser.add_subparsers(dest="command", required=True)
    d = commands.add_parser("diagnose", help="diagnose every run in a file or folder")
    d.add_argument("path", type=Path)
    d.add_argument("--out", type=Path, default=Path("results/diagnosis.json"))
    d.add_argument("--assume-failed", action="store_true", help="every run is known to have failed")
    s = commands.add_parser("serve", help="open the web page")
    s.add_argument("--port", type=int, default=8014)
    for c in (d, s):
        c.add_argument("--no-model", action="store_true", help="rule checks only, no AI model needed")
    args = parser.parse_args()
    if not args.no_model:
        from .investigate import check_model
        from .tracing import start_tracing
        check_model()
        start_tracing()
    if args.command == "serve":
        from .server import serve
        return serve(DB.connect(), args.port, use_model=not args.no_model)
    runs = load_runs(args.path)
    results = diagnose_all(DB.connect(), runs, not args.no_model, args.assume_failed, show)
    args.out.parent.mkdir(parents=True, exist_ok=True)
    args.out.write_text(json.dumps(results, indent=1, ensure_ascii=False))
    counts = {v: sum(r["verdict"] == v for r in results) for v in ("failed", "healthy", "not_sure")}
    print(f"\n{len(results)} runs: {counts['failed']} failed, {counts['healthy']} healthy, {counts['not_sure']} not sure. Saved to {args.out}")
    if args.no_model:
        print("Rule checks only: \"healthy\" means the rules found nothing. Reasoning mistakes need an AI model.")


if __name__ == "__main__":
    main()
