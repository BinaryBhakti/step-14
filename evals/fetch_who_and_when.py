"""Download the Who&When runs (real failures, human-marked steps) and split off the labels.

Source: github.com/mingyin1/Agents_Failure_Attribution (MIT), ICML 2025.
The correct answers in the dataset are dropped: Step 14 must not see them.
"""
import io
import json
import random
import tarfile
import urllib.request
from pathlib import Path

URL = "https://codeload.github.com/mingyin1/Agents_Failure_Attribution/tar.gz/HEAD"
OUT = Path("data/who_and_when")


def main():
    raw = urllib.request.urlopen(URL, timeout=120).read()
    rows = []
    with tarfile.open(fileobj=io.BytesIO(raw)) as tar:
        for member in tar:
            if "/Who&When/" in member.name and member.name.endswith(".json"):
                kind = "hand" if "Hand-Crafted" in member.name else "auto"
                rows.append((f"{kind}-{Path(member.name).stem}", json.load(tar.extractfile(member))))
    rows.sort(key=lambda row: row[0])
    random.Random(14).shuffle(rows)
    half = len(rows) // 2
    for split, part in (("practice", rows[:half]), ("locked", rows[half:])):
        folder = OUT / split
        folder.mkdir(parents=True, exist_ok=True)
        runs, labels = [], {}
        for run_id, row in part:
            steps = [{"step": i, "kind": "message", "agent": m.get("name") or m.get("role"), "text": m["content"]}
                     for i, m in enumerate(row["history"])]
            runs.append({"id": run_id, "goal": row["question"], "steps": steps})
            step = int(row["mistake_step"])
            labels[run_id] = {"failed": True, "step": step, "accept": [step], "cause": row["mistake_reason"], "agent": row["mistake_agent"]}
        (folder / "runs.json").write_text(json.dumps({"runs": runs}, ensure_ascii=False))
        (OUT / f"{split}_labels.json").write_text(json.dumps(labels, indent=1, ensure_ascii=False))
        print(split, len(runs), "real failed runs")


if __name__ == "__main__":
    main()
