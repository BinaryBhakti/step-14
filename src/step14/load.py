"""Read recorded agent runs from JSON or JSONL files into TrajectDB spans.

Accepted shapes: TrajectDB spans, {"steps": [...]} lists, and chat histories
({"history"|"messages": [...]}). One file may hold one run or many.
"""
import hashlib
import json
from pathlib import Path

PROJECT = "step14"
KINDS = {"tool_call": "TOOL", "tool_result": "TOOL", "function": "TOOL", "assistant": "LLM", "message": "LLM",
         "claim": "LLM", "thought": "LLM", "final": "LLM", "user": "USER", "human": "USER"}


def _text(value):
    if value is None:
        return ""
    return value if isinstance(value, str) else json.dumps(value, ensure_ascii=False)


def _first(item, *keys):
    for key in keys:
        if item.get(key) not in (None, ""):
            return item[key]
    return None


def trace_id_for(run_id):
    run_id = str(run_id)
    is_hex = len(run_id) == 32 and all(c in "0123456789abcdef" for c in run_id)
    return run_id if is_hex else hashlib.md5(run_id.encode()).hexdigest()


def _step(item, position):
    """One recorded step, whatever its field names, as a flat dict."""
    attrs = item.get("attributes") or {}
    kind = str(_first(item, "kind", "type", "role") or "LLM").lower()
    tool = _first(item, "tool_name", "tool") or attrs.get("tool.name")
    kind = "TOOL" if tool or kind == "tool" else KINDS.get(kind, kind.upper())
    if kind == "TOOL":
        tool = tool or _first(item, "name") or "tool"
    error = _text(_first(item, "error", "error_message", "status_message") or attrs.get("error"))
    status = str(item.get("status") or ("ERROR" if error else "OK")).upper()
    index = _first(item, "step_index", "index", "step")
    return {
        "step": int(index) if index is not None else position,
        "kind": kind,
        "agent": _text(_first(item, "agent_name", "agent") or (item.get("name") if kind != "TOOL" else "") or item.get("role")),
        "tool": _text(tool),
        "status": "ERROR" if status in ("ERROR", "FAILED", "FAILURE", "STATUS_CODE_ERROR") else "OK",
        "args": _text(_first(item, "tool_args", "args", "arguments", "input") if kind == "TOOL" else ""),
        "result": _text(_first(item, "tool_result", "result", "output", "content") if kind == "TOOL" else ""),
        "text": _text(_first(item, "output_text", "text", "content", "output") if kind != "TOOL" else ""),
        "error": error,
        "span_id": _text(item.get("span_id")),
    }


def _merge_tool_pairs(items):
    """Join separate tool_call / tool_result records into one step."""
    merged, waiting = [], None
    for item in items:
        kind = str(item.get("kind") or item.get("type") or "").lower()
        if kind == "tool_result" and waiting is not None and item.get("name") in (None, waiting.get("name")):
            for key in ("result", "content", "output", "error", "status"):
                if key in item:
                    waiting[key] = item[key]
            waiting = None
            continue
        item = dict(item)
        waiting = item if kind == "tool_call" else None
        merged.append(item)
    return merged


def _chat_steps(messages):
    """Chat messages, with OpenAI-style tool calls joined to their results."""
    items, calls = [], {}
    for message in messages:
        if message.get("role") == "tool" and message.get("tool_call_id") in calls:
            calls[message["tool_call_id"]]["result"] = message.get("content")
            continue
        if message.get("content") or not message.get("tool_calls"):
            items.append(message)
        for call in message.get("tool_calls") or []:
            fn = call.get("function", call)
            item = {"kind": "tool", "name": fn.get("name"), "args": fn.get("arguments")}
            calls[call.get("id")] = item
            items.append(item)
    return items


def _run(run_id, goal, items):
    steps = [_step(item, n) for n, item in enumerate(items, 1)]
    numbers = [s["step"] for s in steps]
    if len(set(numbers)) != len(numbers):  # unusable numbering: fall back to order
        for n, step in enumerate(steps, 1):
            step["step"] = n
    steps.sort(key=lambda s: s["step"])
    if not goal:
        goal = next((s["text"] for s in steps if s["kind"] == "USER"), "")
    return {"run_id": str(run_id), "goal": _text(goal), "steps": steps}


def _runs_from(data, name):
    if isinstance(data, dict):
        for key in ("runs", "traces"):
            if isinstance(data.get(key), list):
                return [r for n, item in enumerate(data[key]) for r in _runs_from(item, f"{name}-{n + 1}")]
        for key in ("spans", "rows"):
            if isinstance(data.get(key), list):
                return _runs_from(data[key], name)
        goal = _first(data, "goal", "task", "question", "input")
        run_id = _first(data, "run_id", "id", "trace_id") or name
        if isinstance(data.get("steps"), list):
            return [_run(run_id, goal, _merge_tool_pairs(data["steps"]))]
        for key in ("history", "messages"):
            if isinstance(data.get(key), list):
                return [_run(run_id, goal, _chat_steps(data[key]))]
        raise ValueError(f"{name}: no runs found (expected spans, steps, history or messages)")
    if data and all(isinstance(x, dict) and x.get("trace_id") and x.get("span_id") for x in data):
        groups = {}
        for span in data:
            groups.setdefault(span["trace_id"], []).append(span)
        runs = []
        for trace_id, spans in groups.items():
            spans.sort(key=lambda s: (s.get("step_index") or 0, s.get("start_ns") or 0, str(s.get("start_time") or "")))
            goal = next((_first(s, "goal", "input_text") for s in spans if _first(s, "goal", "input_text")), "")
            runs.append(_run(trace_id, goal, spans))
        return runs
    return [r for n, item in enumerate(data) for r in _runs_from(item, f"{name}-{n + 1}")]


def load_runs(path):
    path = Path(path)
    files = sorted(p for p in path.rglob("*") if p.suffix in (".json", ".jsonl")) if path.is_dir() else [path]
    runs = []
    for file in files:
        raw = file.read_text(encoding="utf-8")
        data = [json.loads(line) for line in raw.splitlines() if line.strip()] if file.suffix == ".jsonl" else json.loads(raw)
        runs += _runs_from(data, file.stem)
    return runs


def to_spans(run, project=PROJECT):
    trace_id = trace_id_for(run["run_id"])
    base = {"trace_id": trace_id, "project_id": project}
    root = hashlib.md5(f"{trace_id}root".encode()).hexdigest()[:16]
    spans = [{**base, "span_id": root, "name": "run", "kind": "AGENT", "status": "OK", "step_index": -1,
              "input_text": run["goal"], "attributes": {"run_id": run["run_id"], "goal": run["goal"]}}]
    for s in run["steps"]:
        spans.append({
            **base, "span_id": hashlib.md5(f"{trace_id}{s['step']}".encode()).hexdigest()[:16], "parent_span_id": root,
            "name": s["tool"] or s["agent"] or s["kind"].lower(), "agent_name": s["agent"], "kind": s["kind"],
            "tool_name": s["tool"], "status": s["status"], "step_index": s["step"], "tool_args": s["args"],
            "tool_result": s["result"], "output_text": s["text"],
            "attributes": {"error": s["error"], "source_span_id": s["span_id"]},
        })
    return spans
