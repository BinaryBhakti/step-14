"""Lessons from diagnoses a person approved, kept in TrajectDB."""
import time

from .db import quote


class Memory:
    def __init__(self, db):
        self.db = db
        db.client.query("CREATE TABLE IF NOT EXISTS step14_reviews (run_id String, step Int64, cause String, why String, "
                        "goal String, approved Int64, at Int64) ENGINE = MergeTree() ORDER BY (run_id, at)")

    def review(self, result, goal, approved):
        values = [quote(result["run_id"]), str(int(result["step"] or 0)), quote(result["cause"] or ""), quote(result["why"]),
                  quote(goal[:300]), str(int(approved)), str(time.time_ns())]
        self.db.client.query(f"INSERT INTO step14_reviews VALUES ({', '.join(values)})")

    def reviews(self):
        """The latest decision for each run."""
        rows = self.db.query("SELECT run_id, step, cause, why, goal, approved, at FROM step14_reviews ORDER BY at LIMIT 10000")
        return {row["run_id"]: row for row in rows}

    def lessons(self, goal, skip_run, limit=3):
        """Approved diagnoses from the runs whose goals share the most words with this one."""
        words = set(goal.lower().split())
        approved = [r for r in self.reviews().values() if r["approved"] and r["run_id"] != skip_run]
        approved.sort(key=lambda r: -len(words & set(r["goal"].lower().split())))
        return [f"{r['cause']}: {r['why']}" for r in approved[:limit]]
