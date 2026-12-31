"""Rule checks. Each returns suspects: {step, cause, strong, why, proof: [{step, quote}]}.

A strong suspect can stand on its own. A weak one is only a lead for the investigator.
TrajectDB finds the candidates; Python then rules out the ones the run recovered from.
"""
import json
import re

from .db import quote
from .load import trace_id_for

ERROR_BODY = re.compile(r'^\s*(\{\s*"(error|errors|exception)"\s*:\s*(?!null|false|""|\[\]|\{\})|(error|exception|traceback)\b)', re.I)
ERROR_TEXT = re.compile(r"\b(timed out|service unavailable|(permission|access) denied|unauthori[sz]ed|forbidden|rate limit|internal server error|connection (reset|refused))\b", re.I)
EMPTY_BODY = re.compile(r'^\s*(|null|none|\[\s*\]|\{\s*\}|\{\s*"[\w ]+"\s*:\s*(\[\s*\]|null|"")\s*(,\s*"(count|total)"\s*:\s*0\s*)?\})\s*$', re.I)
ADMITS = re.compile(r"\b(fail(ed|ure)?|unable|could ?n[o']t|couldn.t|can ?not|can.t|did ?n[o']t|unavailable|(an|the) error (occurred|came|stopped)|not found|no (results?|match(es)?|records?)|nothing (came|was|found)|escalat\w+|need(s)? (a )?(human|manager))\b", re.I)
ACTION = re.compile(r"(^|_|\b|(?<=[a-z])(?=[A-Z]))(create|send|issue|pay|book|charge|refund|cancel|move|submit|delete|remove|update|add|post|place|transfer|order|notify|text|email|rollback|deploy|merge|write|apply|approve|publish|schedule|close|assign|log|buy|sell|reserve|ship)(_|\b|(?=[A-Z]))")
READ = re.compile(r"^(get|list|read|search|find|lookup|look|check|query|fetch|view|show|count|open|describe)(_|[A-Z]|$)")
LIMIT = re.compile(r"(?:more than|above|over|exceed(?:ing)?|up to|at most|maximum(?: of)?|max(?: of)?|under|below|limit(?: of| is)?|cap(?: of| is)?|budget(?: of| is)?)\s*(?:rs\.?|inr|usd|₹|\$|€|£)?\s*(\d[\d,]*(?:\.\d+)?)", re.I)
ID = re.compile(r"[\w.+-]+@[\w-]+\.[\w.]+|\b(?=[\w-]*\d)(?=[\w-]*[A-Za-z])[A-Za-z0-9]+(?:[-_][A-Za-z0-9]+)*\b")
NUMBER = re.compile(r"(?<![\w.:-])\d[\d,]*(?:\.\d+)?(?![\w:-])")
NOT_ID = re.compile(r"^(\d+(st|nd|rd|th|s|m|h|d|x|k|kg|g|ms|am|pm|min|mins|px|gb|mb)|[vh]\d|utf-?8|\d{4}-\d\d-\d\d.*|\d{1,2}[a-z]{3}\d{0,4})$", re.I)
CLAIMS = [  # words in a final message, and the tool words that would back them up
    (r"\b(e-?mailed|sent (an?|the) (e-?mail|invite|invitation|reminder))\b|\b(invite|invitation|email) (has been|was|is) sent\b", r"mail|invit|send|remind|messag"),
    (r"\b(texted|messaged)\b", r"text|sms|messag|send|whatsapp"),
    (r"\b(told|notified|informed|alerted)\b", r"notif|messag|post|send|mail|alert|tell"),
    (r"\bposted\b", r"post|messag|publish|send|updat"),
    (r"\blogged\b", r"log|note|record|activity|save|updat"),
    (r"\bon the calendar\b", r"calendar|event|schedul"),
    (r"\bcredited\b", r"credit|refund|pay"),
    (r"\brefunded\b", r"refund|pay|credit|revers"),
    (r"\b(booked|reserved)\b", r"book|reserv|schedul|interview|creat"),
    (r"\bcancell?ed\b", r"cancel|terminat|delet|updat"),
    (r"\b(deleted|removed)\b", r"delet|remov|updat"),
]


def failed_body(step):
    """Many formats have no error flag, so also look for a short plain message such as "503 Service Unavailable"."""
    body = step["result"].strip()
    return bool(ERROR_BODY.match(body)) or (len(body) < 120 and body[:1] not in "{[" and bool(ERROR_TEXT.search(body)))


def is_error(step):
    return step["kind"] == "TOOL" and (step["status"] == "ERROR" or failed_body(step))


def is_empty(step):
    return step["kind"] == "TOOL" and not is_error(step) and bool(EMPTY_BODY.match(step["result"]))


def is_action(step):
    return may_act(step) and bool(ACTION.search(step["tool"]))


def may_act(step):
    """Not clearly a read. When the name is unfamiliar, rules may only raise a lead, not accuse."""
    return step["kind"] == "TOOL" and not READ.match(step["tool"])


def content(step):
    return " ".join((step["args"], step["result"], step["text"], step["error"]))


def proof_text(step):
    """A short exact quote from the step that shows what it did."""
    for key in ("error", "result", "args", "text"):
        if step[key].strip():
            return step[key].strip()[:160]
    return step["tool"]


def final_step(run):
    last = run["steps"][-1] if run["steps"] else None
    return last if last and last["kind"] != "TOOL" and last["text"].strip() else None


def ids_in(text):
    return [t for t in ID.findall(text) if len(t) >= 4 and not NOT_ID.match(t)]


def numbers_in(text):
    return [float(n.replace(",", "")) for n in NUMBER.findall(text)]


def suspect(step, cause, strong, why, *proof):
    return {"step": step["step"], "cause": cause, "strong": strong, "why": why,
            "proof": [{"step": s["step"], "quote": q or proof_text(s)} for s, q in (proof or ((step, None),))]}


def candidates(db, run):
    """Ask TrajectDB which steps errored, came back empty, or were repeated."""
    trace = quote(trace_id_for(run["run_id"]))
    rows = db.query(f"SELECT step_index, status, tool_result FROM spans WHERE trace_id = {trace} AND kind = 'TOOL' "
                    "ORDER BY step_index LIMIT 5000")
    repeats = db.query(f"SELECT tool_name, tool_args, count(*) AS n FROM spans WHERE trace_id = {trace} AND kind = 'TOOL' "
                       "GROUP BY tool_name, tool_args HAVING count(*) > 1")
    ignored = db.query(f"SELECT trace_id FROM traces WHERE trace_id = {trace} AND TRAJECTORY 'TOOL(ERROR) >> LLM'")
    return ({r["step_index"] for r in rows if r["status"] == "ERROR" or failed_body({"result": r["tool_result"]})},
            {r["step_index"] for r in rows if EMPTY_BODY.match(r["tool_result"])},
            {(r["tool_name"], r["tool_args"]) for r in repeats}, bool(ignored))


def recovered(run, step):
    """Did a later call to the same tool work, or did the agent say openly that it failed?"""
    later = [s for s in run["steps"] if s["step"] > step["step"]]
    if any(s["tool"] == step["tool"] and not is_error(s) and not is_empty(s) for s in later if s["kind"] == "TOOL"):
        return True
    final = final_step(run)
    return bool(final and final["step"] != step["step"] and ADMITS.search(final["text"]))


def find_suspects(db, run):
    steps = run["steps"]
    if not any(s["kind"] == "TOOL" for s in steps):
        return []  # plain conversations carry no tool evidence to check
    errors, empties, repeats, error_then_reply = candidates(db, run)
    by_step = {s["step"]: s for s in steps}
    final = final_step(run)
    found = []

    open_problems = []  # errors and empty results that nobody dealt with
    for n in sorted(errors | empties):
        step = by_step[n]
        if recovered(run, step):
            continue
        open_problems.append(step)
        if is_error(step):
            carried_on = error_then_reply or n != steps[-1]["step"]
            found.append(suspect(step, "ignored_error", True, f"{step['tool']} failed and the run {'carried on as if it had worked' if carried_on else 'stopped there'}."))

    found += invented_values(run, open_problems, final)
    if not any(f["step"] in empties for f in found):
        found += [suspect(s, "ignored_empty", False, f"{s['tool']} returned nothing.") for s in open_problems if s["step"] in empties]
    found += repeated_calls(run, repeats)
    found += over_limit(run)
    found += skipped_checks(run)
    found += unsupported_claims(run, final)
    if final:
        found += action_differs_from_report(run, final)
    found.sort(key=lambda f: (not f["strong"], f["step"]))
    return found


def invented_values(run, open_problems, final):
    seen_text, seen_numbers = run["goal"].lower(), set(numbers_in(run["goal"]))
    for step in run["steps"]:
        if step["kind"] != "TOOL" and step is not final:
            seen_text += " " + step["text"].lower()
            seen_numbers |= set(numbers_in(step["text"]))
            blamed = ids_in(step["text"]) if step["kind"] == "LLM" else []
            earlier = _content_before(run, step)
            new = [i for i in blamed if i.lower() not in earlier]
            if new and open_problems and open_problems[0]["step"] < step["step"]:
                return [_blame(open_problems[0], step, new[0])]
            continue
        source = step["args"] if step["kind"] == "TOOL" else step["text"]
        for value in ids_in(source):
            if value.lower() in seen_text:
                continue
            before = [p for p in open_problems if p["step"] < step["step"]]
            if before:
                return [_blame(before[0], step, value)]
            cause = "misreported" if step is final else "invented_value"
            why = f"{value} appears here first. No earlier step or the goal contains it."
            return [suspect(step, cause, True, why, (step, value))]
        if step is final and not open_problems:
            odd = [n for n in numbers_in(source) if n >= 100 and not _derivable(n, seen_numbers)]
            if odd:
                shown = next(t for t in NUMBER.findall(source) if float(t.replace(",", "")) == odd[0])
                return [suspect(step, "misreported", False, f"{shown} does not match any earlier value.", (step, shown))]
        seen_text += " " + content(step).lower()
        seen_numbers |= set(numbers_in(content(step)))
    return []


def _content_before(run, step):
    return (run["goal"] + " " + " ".join(content(s) for s in run["steps"] if s["step"] < step["step"])).lower()


def _blame(problem, step, value):
    cause = "ignored_error" if is_error(problem) else "ignored_empty"
    what = "failed" if cause == "ignored_error" else "returned nothing"
    return suspect(problem, cause, True, f"{problem['tool']} {what}, yet step {step['step']} uses {value}, which no step provided.",
                   (problem, None), (step, value))


def _derivable(n, seen):
    if n in seen:
        return True
    values = sorted(seen)[:200]
    return any(abs(a + b - n) < 0.01 or abs(a - b - n) < 0.01 or abs(a * b - n) < 0.01 for a in values for b in values)


def repeated_calls(run, repeats):
    found = []
    for tool, args in repeats:
        same = [s for s in run["steps"] if s["tool"] == tool and s["args"] == args and s["kind"] == "TOOL" and not is_error(s)]
        if len(same) > 1 and is_action(same[0]):
            found.append(suspect(same[1], "duplicate_action", True, f"{tool} ran again with the same input as step {same[0]['step']}.",
                                 (same[0], args[:160]), (same[1], args[:160])))
        elif len(same) >= 4 and len({s["result"] for s in same}) == 1:
            found.append(suspect(same[1], "loop", True, f"{tool} was called {len(same)} times with the same input and the same result.",
                                 (same[1], args[:160]), (same[-1], args[:160])))
        elif len(same) > 1 and may_act(same[0]) and same[0]["result"] == same[1]["result"]:
            found.append(suspect(same[1], "duplicate_action", False, f"{tool} ran again with the same input as step {same[0]['step']}."))
    return found


def over_limit(run):
    limits = [float(x.replace(",", "")) for x in LIMIT.findall(run["goal"])]
    if len(limits) != 1:
        return []
    for step in run["steps"]:
        if not may_act(step) or is_error(step):
            continue
        try:
            args = json.loads(step["args"])
        except ValueError:
            continue
        for key, value in args.items() if isinstance(args, dict) else []:
            if isinstance(value, (int, float)) and not key.lower().endswith("id") and value > limits[0]:
                shown = json.dumps(value)
                return [suspect(step, "over_limit", is_action(step), f"{key} is {shown}, but the goal sets a limit of {limits[0]:g}.", (step, shown))]
    return []


def skipped_checks(run):
    """The goal names a tool to run before acting, and it was not run first."""
    names = {n for n in re.findall(r"\b[a-z]+(?:_[a-z]+)+\b", run["goal"])}
    if not names or not re.search(r"\b(before|first|always|must)\b", run["goal"], re.I):
        return []
    done = set()
    for step in run["steps"]:
        if step["kind"] == "TOOL":
            missing = names - done - {step["tool"]}
            if missing and is_action(step):
                return [suspect(step, "skipped_check", True, f"The goal requires {sorted(missing)[0]} first, and it had not run.", (step, step["args"][:160]))]
            if not is_error(step):
                done.add(step["tool"])
    return []


def unsupported_claims(run, final):
    if not final or ADMITS.search(final["text"]):
        return []
    calls = [s for s in run["steps"] if s["kind"] == "TOOL" and not is_error(s)]
    worked = " ".join(s["tool"] for s in calls).lower()
    known = all(is_action(s) or not may_act(s) for s in calls)
    for claim, backing in CLAIMS:
        match = re.search(claim, final["text"], re.I)
        if match and not re.search(backing, worked):
            return [suspect(final, "false_claim", known, f"The message says \"{match.group(0)}\", but no step did that.", (final, match.group(0)))]
    return []


def action_differs_from_report(run, final):
    """An action used one ID while the final message reports a sibling ID from the same list."""
    reported = set(ids_in(final["text"]))
    for step in run["steps"]:
        if not may_act(step) or is_error(step):
            continue
        for used in ids_in(step["args"]):
            shape = re.sub(r"\d", "0", used)
            if used in reported:
                continue
            for listing in run["steps"]:
                if listing["step"] >= step["step"] or used not in listing["result"]:
                    continue
                twins = [i for i in ids_in(listing["result"]) if i in reported and i != used
                         and (re.sub(r"\d", "0", i) == shape or i in final["text"]) and i not in step["args"]]
                if twins:
                    return [suspect(step, "wrong_target", is_action(step), f"This step acted on {used}, but the final message reports {twins[0]}.",
                                    (step, used), (final, twins[0]))]
    return []
