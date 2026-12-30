"""TrajectDB access. Every later stage reads runs from here, never from the files."""
import atexit
import os
import shutil
import subprocess
import time
from pathlib import Path

from trajectdb import TrajectClient

from .load import PROJECT, to_spans, trace_id_for

URL = os.environ.get("TRAJECTDB_URL", "http://127.0.0.1:14318")
DATA = Path(os.environ.get("STEP14_DATA", ".run/trajectdb"))


def quote(value):
    return "'" + str(value).replace("'", "''") + "'"


class DB:
    def __init__(self, url=URL):
        self.client = TrajectClient(url, api_key=os.environ.get("TRAJECTDB_API_KEY"))

    @classmethod
    def connect(cls):
        """Use the TrajectDB at TRAJECTDB_URL, or start a private local one."""
        db = cls()
        if db.alive():
            return db
        binary = shutil.which("trajectdb")
        if "TRAJECTDB_URL" in os.environ or not binary:
            raise SystemExit(f"No TrajectDB at {URL}. Install it: brew install future-agi/tap/trajectdb")
        DATA.mkdir(parents=True, exist_ok=True)
        with open(DATA.parent / "trajectdb.log", "w") as log:
            server = subprocess.Popen(
                [binary, "serve", "--data", str(DATA), "--bind", URL.removeprefix("http://"), "--grpc-bind", "127.0.0.1:14317",
                 "--pg-bind", "127.0.0.1:15432", "--clickhouse-tcp-port", "19000"], stdout=log, stderr=log)

        def stop():  # wait, or the next command finds the data folder still locked
            server.terminate()
            server.wait(timeout=15)
        atexit.register(stop)
        for _ in range(100):
            if db.alive():
                return db
            time.sleep(0.1)
        raise SystemExit(f"TrajectDB did not start. See {DATA.parent / 'trajectdb.log'}")

    def alive(self):
        import urllib.request
        try:
            urllib.request.urlopen(f"{self.client.base_url}/readyz", timeout=1)
            return True
        except OSError:
            return False

    def query(self, sql):
        return self.client.query(sql)["rows"]

    def ingest(self, runs, project=PROJECT):
        spans = [span for run in runs for span in to_spans(run, project)]
        for i in range(0, len(spans), 500):
            self.client.ingest_spans(spans[i:i + 500])

    def run(self, run_id):
        trace = quote(trace_id_for(run_id))
        rows = self.query("SELECT step_index, kind, agent_name, tool_name, status, tool_args, tool_result, output_text, "
                          f"attributes FROM spans WHERE trace_id = {trace} ORDER BY step_index LIMIT 5000")
        if not rows:
            raise KeyError(run_id)
        head = rows[0]["attributes"]
        steps = [{"step": r["step_index"], "kind": r["kind"], "agent": r["agent_name"], "tool": r["tool_name"],
                  "status": r["status"], "args": r["tool_args"], "result": r["tool_result"], "text": r["output_text"],
                  "error": r["attributes"].get("error", "")} for r in rows[1:]]
        return {"run_id": head["run_id"], "goal": head["goal"], "steps": steps}
