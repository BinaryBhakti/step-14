"""Read recorded agent runs from JSON or JSONL files into TrajectDB spans.

Accepted shapes: OpenTelemetry (OTLP) traces, TrajectDB spans, {"steps": [...]} lists, and chat histories in the
OpenAI, Anthropic and LangChain styles. One file may hold one run or many.
"""
import hashlib
import json
import sys
from pathlib import Path

PROJECT = "step14"
KINDS = {"tool_call": "TOOL", "tool_result": "TOOL", "function": "TOOL", "execute_tool": "TOOL", "assistant": "LLM", "message": "LLM",
         "ai": "LLM", "model": "LLM", "chat": "LLM", "text_completion": "LLM", "generate_content": "LLM", "invoke_agent": "AGENT", "create_agent": "AGENT",
         "claim": "LLM", "thought": "LLM", "final": "LLM", "user": "USER", "human": "USER"}


STEP_LISTS = ("steps", "trajectory", "actions", "events")
CHAT_LISTS = ("history", "messages", "conversation")


def _text(value):
    if value is None:
        return ""
    if isinstance(value, list) and value and all(isinstance(b, dict) and isinstance(b.get("text"), str) for b in value):
        return "\n".join(b["text"] for b in value)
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


SPAN_KIND = ("fi.span.kind", "gen_ai.span.kind", "openinference.span.kind", "gen_ai.operation.name")


def _said(messages):
    """The text in OpenTelemetry's gen_ai.output.messages, which arrives as JSON."""
    if isinstance(messages, str):
        try:
            messages = json.loads(messages)
        except ValueError:
            return messages
    return "\n".join(p["content"] for m in messages or [] for p in m.get("parts", []) if p.get("type") == "text")


def _otlp_spans(data):
    """OpenTelemetry's JSON export as flat spans."""
    def plain(value):
        if "arrayValue" in value:
            return [plain(v) for v in value["arrayValue"].get("values", [])]
        return next(iter(value.values()), None)

    spans = []
    for resource in data["resourceSpans"]:
        for scope in resource.get("scopeSpans", []):
            for s in scope.get("spans", []):
                status = s.get("status") or {}
                spans.append({"trace_id": s["traceId"], "span_id": s["spanId"], "parent_span_id": s.get("parentSpanId"), "name": s.get("name"),
                              "start_ns": int(s.get("startTimeUnixNano") or 0), "status_message": status.get("message"),
                              "status": "ERROR" if status.get("code") in (2, "STATUS_CODE_ERROR") else "OK",
                              "attributes": {a["key"]: plain(a.get("value") or {}) for a in s.get("attributes", [])}})
    return spans


def _is_wrapper(span, parents):
    """An agent or chain span that only groups the steps inside it."""
    kind = str(_first(span.get("attributes") or {}, *SPAN_KIND) or span.get("kind") or "").lower()
    return span["span_id"] in parents and kind in ("agent", "chain", "workflow", "invoke_agent", "create_agent", "invoke_workflow", "")


def _step(item, position):
    """One recorded step, whatever its field names, as a flat dict."""
    if isinstance(item.get("action"), dict):  # Omega: {"action": {...}, "outcome": {...}}
        action, outcome = item["action"], item.get("outcome") or {}
        item = {"index": item.get("stepIndex"), "kind": "model" if action.get("kind") == "model" else "tool", "name": action.get("name"), "error": outcome.get("error"),
                "args": _first(action, "args", "argsPreview"), "output": _first(outcome, "output", "outputPreview"),
                "status": "ERROR" if outcome.get("ok") is False else "OK"}
    attrs = item.get("attributes") or {}
    both = {**attrs, **{k: v for k, v in item.items() if v not in (None, "")}}
    kind = str(_first(attrs, *SPAN_KIND) or _first(item, "kind", "type", "role") or "").lower()
    tool = _first(item, "tool_name", "tool", "action") or _first(attrs, "tool.name", "gen_ai.tool.name")
    kind = "TOOL" if (tool and kind not in ("llm", "model")) or kind == "tool" else KINDS.get(kind, kind.upper() or "LLM")
    if kind == "TOOL":
        tool = tool or _first(item, "name") or "tool"
    error = _text(_first(item, "error", "error_message", "status_message") or _first(attrs, "error", "omega.error"))
    status = str(item.get("status") or ("ERROR" if error else "OK")).upper()
    index = _first(both, "step_index", "index", "step", "omega.step_index")
    return {
        "step": int(index) if index is not None else position,
        "kind": kind,
        "agent": _text(_first(item, "agent_name", "agent") or (item.get("name") if kind != "TOOL" else "") or item.get("role")),
        "tool": _text(tool),
        "status": "ERROR" if status in ("ERROR", "FAILED", "FAILURE", "STATUS_CODE_ERROR") else "OK",
        "args": _text(_first(both, "tool_args", "args", "arguments", "input", "action_input",
                             "gen_ai.tool.call.arguments", "input.value") if kind == "TOOL" else ""),
        "result": _text(_first(both, "tool_result", "result", "output", "content", "observation",
                               "gen_ai.tool.call.result", "output.value") if kind == "TOOL" else ""),
        "text": _text(_first(both, "output_text", "text", "content", "output", "thought", "output.value")
                      or _said(attrs.get("gen_ai.output.messages")) if kind != "TOOL" else ""),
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
    """Chat messages, with each tool call joined to its result."""
    items, calls = [], {}

    def add_call(call_id, name, args):
        calls[call_id] = {"kind": "tool", "name": name, "args": args}
        items.append(calls[call_id])

    def add_result(call_id, result, failed):
        calls[call_id].update({"error" if failed else "result": result})

    for message in messages:
        content = message.get("content")
        blocks = content if isinstance(content, list) and all(isinstance(b, dict) for b in content) else []
        call_id = message.get("tool_call_id") or message.get("call_id")
        if message.get("type") == "function_call":  # OpenAI Responses
            add_call(call_id, message.get("name"), message.get("arguments"))
        elif call_id in calls:  # OpenAI, LangChain
            add_result(call_id, _first(message, "content", "output"), message.get("status") == "error")
        elif any(b.get("type") in ("tool_use", "tool_result") for b in blocks):  # Anthropic
            for b in blocks:
                if b.get("type") == "tool_use":
                    add_call(b.get("id"), b.get("name"), b.get("input"))
                elif b.get("type") == "tool_result" and b.get("tool_use_id") in calls:
                    add_result(b["tool_use_id"], b.get("content"), b.get("is_error"))
                elif b.get("text"):
                    items.append({"role": message.get("role"), "content": b["text"]})
        else:
            if content or not message.get("tool_calls"):
                items.append({k: v for k, v in message.items() if k != "tool_calls"})
            for call in message.get("tool_calls") or []:
                fn = call.get("function", call)
                add_call(call.get("id"), fn.get("name"), _first(fn, "arguments", "args"))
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
        if isinstance(data.get("resourceSpans"), list):
            return _runs_from(_otlp_spans(data), name)
        for key in ("runs", "traces"):
            if isinstance(data.get(key), list):
                return [r for n, item in enumerate(data[key]) for r in _runs_from(item, f"{name}-{n + 1}")]
        for key in ("spans", "rows"):
            if isinstance(data.get(key), list):
                return _runs_from(data[key], name)
        goal = _first(data, "goal", "task", "question", "input")
        run_id = _first(data, "run_id", "id", "trace_id", "trajectoryId") or name
        for key in STEP_LISTS:
            if isinstance(data.get(key), list):
                return [_run(run_id, goal, _merge_tool_pairs(data[key]))]
        for key in CHAT_LISTS:
            if isinstance(data.get(key), list):
                return [_run(run_id, goal, _chat_steps(data[key]))]
        raise ValueError(f"{name}: no runs found (expected OTLP traces, spans, steps or messages)")
    if data and all(isinstance(x, dict) and x.get("trace_id") and x.get("span_id") for x in data):
        groups = {}
        for span in data:
            groups.setdefault(span["trace_id"], []).append(span)
        runs = []
        for trace_id, spans in groups.items():
            spans.sort(key=lambda s: (s.get("step_index") or 0, s.get("start_ns") or 0, str(s.get("start_time") or "")))
            goals = (_first(s, "goal", "input_text") or _first(s.get("attributes") or {}, "goal", "input.value") for s in spans)
            parents = {s.get("parent_span_id") for s in spans}
            steps = [s for s in spans if not _is_wrapper(s, parents)]
            runs.append(_run(trace_id, next(filter(None, goals), ""), steps))
        return runs
    return [r for n, item in enumerate(data) for r in _runs_from(item, f"{name}-{n + 1}")]


def load_runs(path):
    path = Path(path)
    files = sorted(p for p in path.rglob("*") if p.suffix in (".json", ".jsonl")) if path.is_dir() else [path]
    runs = []
    for file in files:
        raw = file.read_text(encoding="utf-8")
        try:
            data = [json.loads(line) for line in raw.splitlines() if line.strip()] if file.suffix == ".jsonl" else json.loads(raw)
            runs += _runs_from(data, file.stem)
        except (AttributeError, KeyError, TypeError, ValueError) as error:
            if not path.is_dir():
                raise ValueError(f"{file.name}: could not read this as agent runs ({error})") from error
            print(f"Skipped {file.name}: {error}", file=sys.stderr)  # an answers or notes file must not stop the rest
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
