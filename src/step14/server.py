"""The local web page. Listens on this computer only."""
import json
import threading
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path

from .cli import diagnose_all
from .load import _runs_from, load_runs
from .memory import Memory

PAGE = Path(__file__).with_name("page.html")
SAMPLES = Path(__file__).parents[2] / "samples"
MAX_UPLOAD = 20_000_000


class App:
    def __init__(self, db, use_model):
        self.db, self.use_model = db, use_model
        self.results, self.pending, self.error = {}, [], ""
        self.lock = threading.Lock()

    def start(self, runs):
        with self.lock:
            if self.pending:
                raise ValueError("Still working on the last set of runs. Try again when it finishes.")
            self.results, self.error = {}, ""
            self.pending = [r["run_id"] for r in runs]
        threading.Thread(target=self._work, args=(runs,), daemon=True).start()

    def _work(self, runs):
        def done(result):
            self.results[result["run_id"]] = result
            self.pending = [i for i in self.pending if i != result["run_id"]]
        try:
            diagnose_all(self.db, runs, self.use_model, on_result=done)
        except Exception as error:  # shown on the page instead of leaving it waiting forever
            self.error = f"Stopped early: {error}"
        self.pending = []

    def state(self):
        reviews = Memory(self.db).reviews()
        rows = [{k: r[k] for k in ("run_id", "goal", "verdict", "step", "cause", "found_by")}
                | {"approved": reviews.get(r["run_id"], {}).get("approved")} for r in list(self.results.values())]
        return {"results": rows, "pending": len(self.pending), "error": self.error, "model": self.use_model}

    def detail(self, run_id):
        result = self.results[run_id]
        good = result["split"] and self.db.run(result["split"]["good_run"])
        return {"run": self.db.run(run_id), "result": result, "good": good, "model": self.use_model}


def serve(db, port, use_model):
    app = App(db, use_model)

    class Handler(BaseHTTPRequestHandler):
        def _send(self, body, kind="application/json", status=200):
            body = body if isinstance(body, bytes) else json.dumps(body, ensure_ascii=False).encode()
            self.send_response(status)
            self.send_header("Content-Type", f"{kind}; charset=utf-8")
            self.send_header("Content-Length", str(len(body)))
            self.send_header("Content-Security-Policy", "default-src 'self' 'unsafe-inline'")
            self.end_headers()
            self.wfile.write(body)

        def _local(self):
            """Refuse other websites that try to reach this page through the browser."""
            host = (self.headers.get("Host") or "").rsplit(":", 1)[0]
            origin = self.headers.get("Origin")
            return host in ("127.0.0.1", "localhost") and origin in (None, f"http://{self.headers.get('Host')}")

        def do_GET(self):
            if not self._local():
                return self._send({"error": "Not allowed"}, status=403)
            if self.path == "/favicon.ico":
                return self._send(b"", "image/x-icon", 204)
            if self.path == "/":
                return self._send(PAGE.read_bytes(), "text/html")
            if self.path == "/api/state":
                return self._send(app.state())
            if self.path.startswith("/api/run/"):
                from urllib.parse import unquote
                try:
                    return self._send(app.detail(unquote(self.path[len("/api/run/"):])))
                except KeyError:
                    pass
            self._send({"error": "Not found"}, status=404)

        def do_POST(self):
            if not self._local():
                return self._send({"error": "Not allowed"}, status=403)
            size = int(self.headers.get("Content-Length") or 0)
            if size > MAX_UPLOAD:
                return self._send({"error": "That file is over 20 MB. Use the step14 diagnose command instead."}, status=413)
            try:
                data = json.loads(self.rfile.read(size) or b"{}")
                if self.path == "/api/samples":
                    app.start(load_runs(SAMPLES))
                elif self.path == "/api/upload":
                    runs = _runs_from(data["data"], data["name"])
                    if not any(r["steps"] for r in runs):
                        raise ValueError("No steps found in that file.")
                    app.start(runs)
                elif self.path == "/api/review":
                    result = app.results[data["run_id"]]
                    Memory(db).review(result, result["goal"], bool(data["approved"]))
                else:
                    return self._send({"error": "Not found"}, status=404)
                self._send({"ok": True})
            except (KeyError, TypeError, ValueError, AttributeError) as error:
                self._send({"error": str(error) or "That file could not be read."}, status=400)

        def log_message(self, *_):
            pass

    server = ThreadingHTTPServer(("127.0.0.1", port), Handler)
    print(f"Step 14 is open at http://127.0.0.1:{port}  (Ctrl+C to stop)")
    try:
        server.serve_forever()
    except KeyboardInterrupt:
        pass
