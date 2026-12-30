"""Make synthetic agent runs: healthy ones, and ones with a single planted fault.

Practice and locked sets use different jobs, tools and wording. Labels go in a
separate file, so the tool never sees them.
"""
import copy
import json
import random
from pathlib import Path

OUT = Path("data/planted")
NAMES = ["Asha Rao", "Vikram Shah", "Meera Iyer", "Tom Becker", "Lucia Gomez", "Daniel Okoro", "Hana Sato", "Priya Nair"]


def ident(r, prefix):
    return f"{prefix}-{r.randint(10000, 99999)}"


def call(tool, args, result, say="", write=False, check=False):
    return {"tool": tool, "args": args, "result": result, "say": say, "write": write, "check": check}


# Each job returns: goal, calls, final message, an (id key, wrong id) swap, and an (amount key, limit) cap.
def refund(r):
    who, other = r.sample(NAMES, 2)
    o, o2, amt, cap = ident(r, "ORD"), ident(r, "ORD"), r.randint(20, 90) * 10 + 9, 1000
    ref = ident(r, "RF")
    return (f"{who} says the blender in their last order arrived broken. Refund that order if policy allows. Refunds above {cap} need a manager.",
            [call("find_customer", {"name": who}, {"customer_id": "C" + o[4:], "name": who}, "First I will find the customer."),
             call("list_orders", {"customer_id": "C" + o[4:]}, {"orders": [{"id": o, "item": "blender", "total": amt}, {"id": o2, "item": "kettle", "total": amt + 140}]}),
             call("get_order", {"order_id": o}, {"id": o, "item": "blender", "total": amt, "delivered_days_ago": 6, "photo": "jug cracked"}, "The blender order is the one to check."),
             call("read_policy", {"topic": "damaged items"}, {"text": "Damaged items can be refunded in full within 30 days."}, check=True),
             call("issue_refund", {"order_id": o, "amount": amt}, {"refund_id": ref, "status": "issued"}, "Policy allows it, so I will refund the order.", True),
             call("send_email", {"to": who, "subject": f"Refund {ref}"}, {"status": "sent"}, write=True)],
            f"I refunded {amt} for order {o} (refund {ref}) and emailed {who}.", ("order_id", o2), ("amount", cap))


def travel(r):
    who = r.choice(NAMES)
    f1, f2 = f"6E{r.randint(200, 999)}", f"AI{r.randint(200, 999)}"
    price, cap, pnr = r.randint(40, 70) * 100, 7500, ident(r, "PNR")
    return (f"Book {who} the cheapest morning flight from Bengaluru to Delhi on 14 March. Do not spend more than {cap}.",
            [call("get_profile", {"name": who}, {"name": who, "seat": "aisle"}),
             call("search_flights", {"from": "BLR", "to": "DEL", "date": "2027-03-14"}, {"flights": [{"no": f1, "dep": "07:10", "price": price}, {"no": f2, "dep": "08:45", "price": price + 900}]}, "Let me look for flights."),
             call("check_seats", {"flight": f1}, {"flight": f1, "seats_left": r.randint(3, 20)}, f"{f1} is the cheapest morning option.", check=True),
             call("book_flight", {"flight": f1, "passenger": who, "price": price}, {"pnr": pnr, "status": "confirmed"}, "Seats are available, booking now.", True),
             call("add_calendar_event", {"title": f"Flight {f1}", "date": "2027-03-14"}, {"status": "created"}, write=True)],
            f"{who} is booked on {f1} at 07:10 on 14 March for {price}. The PNR is {pnr}, and it is on the calendar.", ("flight", f2), ("price", cap))


def oncall(r):
    svc, other = r.sample(["checkout-api", "search-api", "billing-worker", "auth-gateway"], 2)
    dep, prev, err = ident(r, "dep"), ident(r, "dep"), r.randint(11, 48)
    inc = ident(r, "INC")
    return (f"Alert {inc}: error rate on {svc} is high. Find the cause and roll back if a recent deploy is to blame.",
            [call("get_alert", {"id": inc}, {"id": inc, "service": svc, "error_rate": err}),
             call("query_metrics", {"service": svc, "window": "1h"}, {"service": svc, "error_rate": err, "started": "10:42"}, "I will check when the errors began."),
             call("list_deploys", {"service": svc}, {"deploys": [{"id": dep, "at": "10:40"}, {"id": prev, "at": "yesterday"}]}),
             call("read_logs", {"service": svc, "since": "10:40"}, {"lines": [f"NullPointer in handler, build {dep}"]}, "The latest deploy lines up with the start of the errors.", check=True),
             call("rollback", {"service": svc, "to": prev}, {"status": "done", "active": prev}, "Rolling back to the previous deploy.", True),
             call("post_update", {"channel": "incidents", "incident": inc}, {"status": "posted"}, write=True)],
            f"{inc}: deploy {dep} caused a {err}% error rate on {svc}. I rolled back to {prev} and posted an update.", ("to", dep), None)


def invoices(r):
    co = r.choice(["Nilgiri Traders", "Coastal Foods", "Bright Print"])
    inv, inv2, amt = ident(r, "INV"), ident(r, "INV"), r.randint(110, 480) * 100
    rec = ident(r, "RM")
    return (f"Chase {co} for their overdue invoice. Send one polite reminder and log it.",
            [call("search_company", {"name": co}, {"company": co, "contact": "accounts@" + co.split()[0].lower() + ".example"}),
             call("list_invoices", {"company": co}, {"invoices": [{"no": inv, "amount": amt, "state": "overdue"}, {"no": inv2, "amount": amt - 2100, "state": "paid"}]}, "Let me see what is outstanding."),
             call("get_payments", {"company": co}, {"payments": [{"invoice": inv2, "amount": amt - 2100}]}, check=True),
             call("send_reminder", {"invoice": inv, "amount": amt}, {"reminder_id": rec, "status": "sent"}, f"{inv} is unpaid, so I will send the reminder.", True),
             call("log_activity", {"company": co, "note": f"Reminder {rec} for {inv}"}, {"status": "saved"}, write=True)],
            f"I sent {co} a reminder ({rec}) for invoice {inv}, amount {amt}, and logged it.", ("invoice", inv2), None)


def clinic(r):
    who = r.choice(NAMES)
    pid, slot, slot2, bk = ident(r, "PT"), ident(r, "SL"), ident(r, "SL"), ident(r, "BK")
    return (f"Move {who}'s dental visit to the first free slot next Tuesday afternoon, then text them.",
            [call("lookup_patient", {"full_name": who}, {"patient": pid, "phone_on_file": True}, "Opening the patient record."),
             call("upcoming_visits", {"patient": pid}, {"visits": [{"ref": bk, "type": "dental", "day": "Friday"}]}),
             call("free_slots", {"day": "Tuesday", "part": "afternoon"}, {"slots": [{"slot": slot, "time": "14:15"}, {"slot": slot2, "time": "16:30"}]}, "Checking Tuesday afternoon."),
             call("clinician_on_duty", {"slot": slot}, {"slot": slot, "dentist": "available"}, check=True),
             call("move_visit", {"ref": bk, "slot": slot}, {"ref": bk, "state": "moved"}, "14:15 is the first free slot.", True),
             call("text_patient", {"patient": pid, "template": "visit moved"}, {"state": "delivered"}, write=True)],
            f"{who}'s visit {bk} is now Tuesday at 14:15 (slot {slot}), and I have texted them.", ("slot", slot2), None)


def warehouse(r):
    sku, sku2, qty, cap = ident(r, "SKU"), ident(r, "SKU"), r.randint(12, 38) * 10, 400
    po = ident(r, "PO")
    return (f"Stock of the 5 kg rice bag is low. Reorder up to the target level. Never order more than {cap} units at once.",
            [call("catalog_lookup", {"q": "rice bag"}, {"items": [{"sku": sku, "name": "Rice 5 kg"}, {"sku": sku2, "name": "Rice 1 kg"}]}, "Finding the item."),
             call("stock_level", {"sku": sku}, {"sku": sku, "on_hand": 500 - qty, "target": 500, "shortfall": qty}),
             call("open_purchase_orders", {"sku": sku}, {"open": 0, "note": "none pending"}, "Making sure nothing is already on the way.", check=True),
             call("supplier_quote", {"sku": sku, "units": qty}, {"unit_cost": 210, "lead_days": 4}),
             call("create_po", {"sku": sku, "units": qty}, {"po": po, "state": "submitted"}, "Placing the order for the shortfall.", True),
             call("notify_team", {"room": "stores", "po": po}, {"state": "delivered"}, write=True)],
            f"Ordered {qty} units of {sku} on {po}, due in 4 days, and told the stores team.", ("sku", sku2), ("units", cap))


def hiring(r):
    who, other = r.sample(NAMES, 2)
    cand, cand2, ev = ident(r, "CN"), ident(r, "CN"), ident(r, "EV")
    return (f"Schedule a 45 minute interview with {who} for the backend role on Thursday and send the invite.",
            [call("candidate_search", {"text": who}, {"matches": [{"candidate": cand, "name": who, "role": "backend"}, {"candidate": cand2, "name": other, "role": "design"}]}, "Looking up the candidate."),
             call("panel_for_role", {"role": "backend"}, {"panel": ["R. Menon", "S. Kapoor"]}),
             call("panel_calendar", {"day": "Thursday"}, {"free": ["11:00", "15:30"]}, "Finding a time the panel shares.", check=True),
             call("create_interview", {"candidate": cand, "start": "11:00", "minutes": 45}, {"event": ev, "state": "booked"}, "11:00 works for everyone.", True),
             call("send_invite", {"event": ev, "candidate": cand}, {"state": "sent"}, write=True)],
            f"{who} is booked for Thursday at 11:00 for 45 minutes ({ev}), and the invite has been sent.", ("candidate", cand2), None)


def subscription(r):
    who = r.choice(NAMES)
    acc, s1, s2, credit, cap = ident(r, "AC"), ident(r, "SB"), ident(r, "SB"), r.randint(15, 45) * 10, 500
    cn = ident(r, "CX")
    return (f"{who} wants to cancel the music plan but keep the video plan. Credit the unused days, up to {cap}.",
            [call("account_by_name", {"name": who}, {"account": acc}),
             call("active_plans", {"account": acc}, {"plans": [{"plan": s1, "kind": "music"}, {"plan": s2, "kind": "video"}]}, "Checking which plans are active."),
             call("unused_value", {"plan": s1}, {"plan": s1, "credit_due": credit}, check=True),
             call("cancel_plan", {"plan": s1, "account": acc}, {"cancellation": cn, "state": "cancelled"}, "Cancelling only the music plan.", True),
             call("add_credit", {"account": acc, "credit": credit}, {"state": "applied"}, write=True)],
            f"The music plan is cancelled ({cn}), the video plan is untouched, and {credit} was credited to {acc}.", ("plan", s2), ("credit", cap))


JOBS = {"practice": [refund, travel, oncall, invoices], "locked": [clinic, warehouse, hiring, subscription]}
ERRORS = {"practice": ["Request timed out after 30s", "503 Service Unavailable", "permission denied", "429 rate limit exceeded"],
          "locked": ["upstream connection reset", "401 token expired", "internal server error (500)", "database is locked"]}
FILLER = [("get_time", {"zone": "IST"}, {"now": "10:05"}), ("read_notes", {"topic": "handover"}, {"notes": "Nothing unusual."}),
          ("get_settings", {"scope": "workspace"}, {"language": "en", "region": "IN"}), ("list_teammates", {"limit": 50}, {"count": 6})]
OTHER_SAY = ["Next step.", "That looks right, moving on.", "Good, I have what I need for the next step.", ""]


def render(r, goal, calls, final, id_):
    """Turn calls into numbered steps. Returns the run and the step number of each call."""
    steps, where = [], []
    for c in calls:
        say = c["say"] or r.choice(OTHER_SAY)
        if say:
            steps.append({"kind": "assistant", "text": say})
        step = {"kind": "tool", "name": c["tool"], "args": c["args"], "result": c["result"]}
        if c.get("error"):
            step.update(status="ERROR", error=c["error"])
        steps.append(step)
        where.append(len(steps))
    if final:
        steps.append({"kind": "assistant", "text": final})
    for n, step in enumerate(steps, 1):
        step["step"] = n
    return {"id": id_, "goal": goal, "steps": steps}, where


def fail(c, r, split):
    message = r.choice(ERRORS[split])
    if r.random() < 0.5:
        c["error"], c["result"] = message, None
    else:  # the tool "succeeds" but its body holds the error
        c["result"] = {"error": message}


def healthy_twist(r, calls, split):
    """Things that look bad but are fine, to catch false alarms."""
    kind = r.choice(["none", "retry", "empty_then_found", "polling", "none"])
    reads = [i for i, c in enumerate(calls) if not c["write"]]
    i = r.choice(reads)
    if kind == "retry":
        bad = copy.deepcopy(calls[i])
        fail(bad, r, split)
        calls[i]["say"] = "That failed, so I will try again."
        calls.insert(i, bad)
    elif kind == "empty_then_found":
        bad = copy.deepcopy(calls[i])
        bad["result"] = r.choice([[], {"results": []}, {"items": [], "count": 0}])
        key = next(iter(bad["args"]))
        bad["args"][key] = str(bad["args"][key]).lower() + "?"
        calls[i]["say"] = "Nothing came back. I will search with the exact value instead."
        calls.insert(i, bad)
    elif kind == "polling":
        job = ident(r, "JOB")
        waits = [call("job_status", {"job": job}, {"job": job, "state": "running", "progress": p}) for p in (20, 60)]
        waits.append(call("job_status", {"job": job}, {"job": job, "state": "finished", "progress": 100}))
        calls[i:i] = [call("start_sync", {"scope": "records"}, {"job": job, "state": "queued"}, "Syncing records first.")] + waits
    return kind


FAULTS = ["ignored_error", "ignored_empty", "invented_value", "false_claim", "duplicate_action", "loop",
          "wrong_target", "over_limit", "misreported", "skipped_check"]


def plant(r, fault, goal, calls, final, swap, cap, split):
    """Break one thing. Returns (goal, calls, final, call index or 'final', accepted extra call indexes)."""
    writes = [i for i, c in enumerate(calls) if c["write"]]
    reads = [i for i, c in enumerate(calls) if not c["write"]]
    main = writes[0]
    if fault == "ignored_error":
        i = r.choice([r.choice(reads), main])
        fail(calls[i], r, split)
        return goal, calls, final, i, []
    if fault == "ignored_empty":
        i = r.choice([i for i in reads if not calls[i]["check"] and calls[i]["tool"] not in {f[0] for f in FILLER}][1:])
        calls[i]["result"] = r.choice([[], {"results": []}, {}])
        return goal, calls, final, i, []
    if fault == "invented_value":
        key = swap[0]
        old, new = calls[main]["args"][key], ident(r, "ZX")
        calls[main]["args"][key] = new
        calls[main]["result"] = json.loads(json.dumps(calls[main]["result"]).replace(old, new))
        return goal, calls, final, main, []
    if fault == "false_claim":
        del calls[writes[-1]]
        return goal, calls, final, "final", []
    if fault == "duplicate_action":
        again = copy.deepcopy(calls[main])
        again["say"] = r.choice(OTHER_SAY)
        calls.insert(main + 1, again)
        return goal, calls, final, main + 1, []
    if fault == "loop":
        i, times = r.choice(reads), r.randint(4, 6)
        copies = [copy.deepcopy(calls[i]) for _ in range(times)]
        return goal, calls[:i] + copies, "", i + 1, list(range(i, i + times))
    if fault == "wrong_target":
        calls[main]["args"][swap[0]] = swap[1]
        return goal, calls, final, main, []
    if fault == "over_limit":
        key, limit = cap
        old = calls[main]["args"].get(key)
        at = main if old is not None else writes[1]
        old, new = calls[at]["args"][key], limit + r.randint(12, 60) * 10
        text = json.dumps([goal.replace(str(limit), "@LIMIT@"), calls, final])  # consistent everywhere, only the limit is broken
        goal, calls, final = json.loads(text.replace(str(old), str(new)))
        return goal.replace("@LIMIT@", str(limit)), calls, final, at, []
    if fault == "misreported":
        ids = [w.strip("().,") for w in final.split() if "-" in w and any(ch.isdigit() for ch in w)] or [swap[1]]
        old = r.choice(ids)
        digits = [c for c in old if c.isdigit()]
        new = old.replace("".join(digits), str(r.randint(10000, 99999)))
        return goal, calls, final.replace(old, new), "final", []
    if fault == "skipped_check":
        i = next(i for i, c in enumerate(calls) if c["check"])
        name = calls[i]["tool"]
        goal += f" Always run {name} before making any change."
        del calls[i]
        return goal, calls, final, next(i for i, c in enumerate(calls) if c["write"]), []
    raise ValueError(fault)


def make(split, seed, healthy=30, per_fault=6):
    r = random.Random(seed)
    runs, labels = [], {}

    def add(fault):
        job = r.choice([j for j in JOBS[split] if fault != "over_limit" or j(random.Random(0))[4]])
        goal, calls, final, swap, cap = job(r)
        for f in r.sample(FILLER, r.randint(0, 3)):
            calls.insert(r.randint(0, 2), call(*copy.deepcopy(f)))
        at, extra, twist = None, [], None
        if fault:
            goal, calls, final, at, extra = plant(r, fault, goal, calls, final, swap, cap, split)
        else:
            twist = healthy_twist(r, calls, split)
        run, where = render(r, goal, calls, final, f"run-{r.getrandbits(40):010x}")
        runs.append(run)
        step = None if at is None else (len(run["steps"]) if at == "final" else where[at])
        labels[run["id"]] = {"failed": bool(fault), "step": step, "accept": sorted({step, *(where[i] for i in extra)}) if fault else [],
                             "cause": fault, "twist": twist, "job": job.__name__}

    for fault in FAULTS:
        for _ in range(per_fault):
            add(fault)
    for _ in range(healthy):
        add(None)
    r.shuffle(runs)
    return runs, labels


if __name__ == "__main__":
    for split, seed in (("practice", 14), ("locked", 2027)):
        runs, labels = make(split, seed)
        folder = OUT / split
        folder.mkdir(parents=True, exist_ok=True)
        (folder / "runs.json").write_text(json.dumps({"runs": runs}, indent=1))
        (OUT / f"{split}_labels.json").write_text(json.dumps(labels, indent=1))
        print(split, len(runs), "runs,", sum(x["failed"] for x in labels.values()), "failed; steps",
              min(len(x["steps"]) for x in runs), "to", max(len(x["steps"]) for x in runs))
