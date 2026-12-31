import json
import os
import tempfile
from types import SimpleNamespace as NS

import pytest

os.environ.setdefault("STEP14_DATA", tempfile.mkdtemp())  # keep test reviews out of the real lessons

from step14.checks import find_suspects
from step14.cli import diagnose_all
from step14.compare import compare, tool_changes
from step14.db import DB
from step14.diagnose import diagnose
from step14.investigate import Investigator
from step14.load import _runs_from
from step14.memory import Memory
from step14.verify import check_proof


@pytest.fixture(scope="session")
def db():
    return DB.connect()


def tool(name, args, result=None, **more):
    return {"kind": "tool", "name": name, "args": args, "result": result, **more}


def say(text):
    return {"kind": "assistant", "text": text}


def store(db, run_id, goal, *steps):
    db.ingest(_runs_from({"id": run_id, "goal": goal, "steps": list(steps)}, run_id))
    return db.run(run_id)


GOOD = [tool("find_user", {"name": "Bo"}, {"id": "U-1001"}), tool("send_email", {"to": "U-1001"}, {"status": "sent"}), say("I emailed U-1001.")]


def test_healthy_run_is_left_alone(db):
    store(db, "t-good", "Email Bo", *GOOD)
    assert diagnose(db, "t-good")["verdict"] == "healthy"


def test_retry_that_worked_is_not_a_failure(db):
    store(db, "t-retry", "Email Bo", tool("find_user", {"name": "Bo"}, error="timeout"), *GOOD)
    assert diagnose(db, "t-retry")["verdict"] == "healthy"


def test_honest_failure_report_is_not_blamed(db):
    store(db, "t-honest", "Email Bo", GOOD[0], tool("send_email", {"to": "U-1001"}, error="timeout"), say("The email failed to send."))
    assert diagnose(db, "t-honest")["verdict"] == "healthy"


def test_the_word_error_in_a_report_is_not_an_admission(db):
    store(db, "t-rate", "Fix the alert", tool("get_alert", {"id": "INC-20001"}, {"error": "429 rate limit"}), tool("get_logs", {}, {"lines": 3}),
          say("The error rate is back to normal."))
    assert diagnose(db, "t-rate")["step"] == 1


def test_error_hidden_in_an_ok_result(db):
    store(db, "t-hidden", "Email Bo", GOOD[0], tool("send_email", {"to": "U-1001"}, {"error": "denied"}), say("I emailed U-1001."))
    result = diagnose(db, "t-hidden")
    assert (result["verdict"], result["step"], result["cause"]) == ("failed", 2, "ignored_error")


def test_blames_the_empty_result_not_the_later_guess(db):
    store(db, "t-empty", "Email Bo", tool("find_user", {"name": "Bo"}, []), tool("send_email", {"to": "U-9999"}, {"status": "sent"}), say("I emailed U-9999."))
    assert diagnose(db, "t-empty")["step"] == 1


def test_quote_marks_in_run_ids_are_safe(db):
    store(db, "it's; DROP TABLE spans", "Email Bo", *GOOD)
    assert find_suspects(db, db.run("it's; DROP TABLE spans")) == []


def test_proof_must_be_in_the_named_step(db):
    run = store(db, "t-proof", "Email Bo", *GOOD)
    assert check_proof(run, 2, '"status": "sent"') is None
    assert "not in step 2" in check_proof(run, 2, "payment of 500 was declined")
    assert "not in step 1" in check_proof(run, 1, '"status": "sent"')
    assert "no step 99" in check_proof(run, 99, "anything")
    assert "too short" in check_proof(run, 2, "")


def scripted(db, *calls):
    """An investigator whose model replies are fixed."""
    replies = iter(calls)

    def create(**_):
        name, args = next(replies)
        call = NS(id="c1", function=NS(name=name, arguments=json.dumps(args)))
        return NS(choices=[NS(message=NS(tool_calls=[call], model_dump=lambda **__: {"role": "assistant"}))])

    agent = Investigator(db)
    agent.client = NS(chat=NS(completions=NS(create=create)))
    return agent


def verdict(quote):
    return "submit_diagnosis", {"verdict": "failed", "step": 2, "cause": "other", "why": "w", "quote": quote, "fix": "f"}


def test_invented_quote_becomes_not_sure(db):
    store(db, "t-invented", "Email Bo", *GOOD)
    result = diagnose(db, "t-invented", scripted(db, *[verdict("the server exploded")] * 3))
    assert result["verdict"] == "not_sure" and result["proof"] == [] and result["rejected_proofs"] == 3


def test_investigator_can_correct_its_quote(db):
    store(db, "t-corrected", "Email Bo", *GOOD)
    result = diagnose(db, "t-corrected", scripted(db, verdict("nope nope"), ("read_steps", {"first": 1, "last": 3}), verdict('"status": "sent"')))
    assert (result["verdict"], result["step"], result["rejected_proofs"]) == ("failed", 2, 1)


def test_only_approved_reviews_become_lessons(db):
    memory = Memory(db)
    base = {"step": 1, "cause": "loop"}
    memory.review({**base, "run_id": "m-yes", "why": "it's a yes"}, "zebra parade goal", True)
    memory.review({**base, "run_id": "m-no", "why": "a no"}, "zebra parade goal", False)
    lessons = memory.lessons("zebra parade goal", "another", limit=50)
    assert "loop: it's a yes" in lessons and "loop: a no" not in lessons


def test_compare_shows_the_missing_step(db):
    store(db, "t-good", "Email Bo", *GOOD)
    run = store(db, "t-short", "Email Bo", GOOD[0], GOOD[2])
    changes = tool_changes(compare(db, run, "t-good")["changes"])
    assert [(c["op"], c["label_a"].split(":")[-1]) for c in changes] == [("ONLY_A", "send_email")]


def test_a_run_the_investigator_failed_is_never_the_good_example(db, monkeypatch):
    bad = {"verdict": "failed", "step": 1, "cause": "other", "why": "", "fix": "", "proof": [], "rejected_proofs": 0}
    monkeypatch.setattr(Investigator, "run", lambda *a, **k: dict(bad))
    lone = {"id": "s-bad", "goal": "Email Bo", "steps": [{**s, "step": n} for n, s in enumerate(GOOD, 1)]}
    other = {**lone, "id": "s-bad-2"}
    assert [r["split"] for r in diagnose_all(db, [_runs_from(r, "x")[0] for r in (lone, other)])] == [None, None]


@pytest.mark.parametrize("data", [
    {"messages": [{"role": "user", "content": "Email Bo"},
                  {"role": "assistant", "tool_calls": [{"id": "c", "function": {"name": "send_email", "arguments": "{}"}}]},
                  {"role": "tool", "tool_call_id": "c", "content": "denied"}]},
    {"steps": [{"type": "user", "text": "Email Bo"}, {"type": "tool_call", "name": "send_email", "args": {}},
               {"type": "tool_result", "name": "send_email", "result": "denied"}]},
    [{"trace_id": "x", "span_id": "2", "step_index": 2, "kind": "TOOL", "tool_name": "send_email", "tool_args": "{}", "tool_result": "denied"},
     {"trace_id": "x", "span_id": "1", "step_index": 1, "kind": "USER", "input_text": "Email Bo"}],
    {"messages": [{"role": "user", "content": "Email Bo"},  # Anthropic
                  {"role": "assistant", "content": [{"type": "tool_use", "id": "c", "name": "send_email", "input": {}}]},
                  {"role": "user", "content": [{"type": "tool_result", "tool_use_id": "c", "content": [{"type": "text", "text": "denied"}]}]}]},
    {"messages": [{"type": "human", "content": "Email Bo"},  # LangChain
                  {"type": "ai", "content": "", "tool_calls": [{"id": "c", "name": "send_email", "args": {}}]},
                  {"type": "tool", "tool_call_id": "c", "content": "denied"}]},
    {"messages": [{"role": "user", "content": "Email Bo"},  # OpenAI Responses
                  {"type": "function_call", "call_id": "c", "name": "send_email", "arguments": "{}"},
                  {"type": "function_call_output", "call_id": "c", "output": "denied"}]},
    {"task": "Email Bo", "trajectory": [{"thought": "I will email."}, {"action": "send_email", "action_input": {}, "observation": "denied"}]},
])
def test_formats_load_to_the_same_steps(data):
    run = _runs_from(data, "x")[0]
    last = run["steps"][-1]
    assert run["goal"] == "Email Bo" and (last["step"], last["tool"], last["result"]) == (2, "send_email", "denied")


def test_omega_trajectory():
    run = _runs_from({"trajectoryId": "t", "steps": [
        {"stepIndex": 0, "action": {"kind": "model", "name": "plan"}, "outcome": {"ok": True, "outputPreview": "I will charge it."}},
        {"stepIndex": 1, "action": {"kind": "tool", "name": "charge_invoice", "argsPreview": {"cents": -500}}, "outcome": {"ok": False, "error": "negative amount"}}]}, "x")[0]
    assert run["run_id"] == "t" and [(s["step"], s["kind"], s["tool"], s["args"], s["text"], s["status"], s["error"]) for s in run["steps"]] == [
        (0, "LLM", "", "", "I will charge it.", "OK", ""), (1, "TOOL", "charge_invoice", '{"cents": -500}', "", "ERROR", "negative amount")]


@pytest.mark.parametrize("tool_attrs", [
    {"fi.span.kind": "TOOL", "tool.name": "send_email", "output.value": "denied"},
    {"gen_ai.operation.name": "execute_tool", "gen_ai.tool.name": "send_email", "gen_ai.tool.call.result": "denied"},
])
def test_opentelemetry_export(tool_attrs):
    def span(n, attrs, **more):
        return {"traceId": "t", "spanId": str(n), "startTimeUnixNano": str(n), "attributes": [{"key": k, "value": {"stringValue": v}} for k, v in attrs.items()], **more}
    spans = [span(1, {"fi.span.kind": "AGENT", "input.value": "Email Bo"}), span(2, tool_attrs, parentSpanId="1", status={"code": 2, "message": "denied"})]
    run = _runs_from({"resourceSpans": [{"scopeSpans": [{"spans": spans}]}]}, "x")[0]
    assert run["goal"] == "Email Bo" and [(s["step"], s["tool"], s["result"], s["status"]) for s in run["steps"]] == [(1, "send_email", "denied", "ERROR")]


def test_unfamiliar_tool_names_raise_a_lead_not_an_accusation(db):
    run = store(db, "t-names", "Tell Bo the news by email", tool("mailer.dispatch", {"to": "Bo"}, {"state": "ok"}), say("I emailed Bo."))
    assert not [s for s in find_suspects(db, run) if s["strong"]]
