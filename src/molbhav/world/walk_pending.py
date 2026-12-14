"""FW29: a supplier walks away while their acceptance waits for the owner's approval (live, scripted human supplier).

  uv run python -m molbhav.world.walk_pending --out world/cache/walk-pending --engine real --repeat 1

One human-mode supplier (the script) quotes a rate that lands under the owner's target, so the agent raises an order for approval
(approve=ask: it waits). The script then sends a walk message. Checks, from the session's own run.db:
  1. the approval card shows the withdrawal (the PO is in the withdrawn set / po_withdrawn decision, not Approve-able)
  2. Approve on that order sends nothing to the supplier afterwards
  3. the owner is told (supplier_walked event with a line)
  4. FA26c: the owner is offered the walked supplier's last in-limit price (walk_last_price question)
"""
from __future__ import annotations

import argparse
import json
import re
import sqlite3
import time
from pathlib import Path

from molbhav.world.judge_driver import ROOT, Api, serve, thread_msgs

QUOTE = {"en": "Sir, 12 mm TMT Fe500D Rs 54,000 per tonne + 18% GST, delivery to your site free, payment on delivery.",
         "hinglish": "Sir 12 mm TMT Fe500D ka rate Rs 54,000 per tonne + 18% GST alag, delivery site tak free, payment delivery pe."}
WALK = {"en": "Sorry sir, I cannot do it now. Rate is final, not interested to go further.",
        "hinglish": "Sorry sir, ab nahi ho paega. Rate final hai, aage baat nahi kar sakte."}


def _db(live: Path, run: str) -> sqlite3.Connection:
    c = sqlite3.connect(f"file:{live / run / 'run.db'}?mode=ro", uri=True)
    c.row_factory = sqlite3.Row
    return c


def _wait(fn, secs: float, every: float = 2.0):
    t0 = time.time()
    while time.time() - t0 < secs:
        v = fn()
        if v:
            return v
        time.sleep(every)
    return None


def one(api: Api, live: Path, engine: str, lang: str, sid: str = "S01", answer: str = "none", two: bool = False) -> dict:
    req = {"text": "2 tonne 12 mm TMT Fe500D by Friday", "item": {"sku": "TMT-12-FE500D", "name": "12 mm TMT Fe500D"}, "qty": 2,
           "unit": "tonne", "need_by": "2026-12-24", "site": None, "suppliers": {sid: "human", **({"S02": "sim"} if two else {})},
           "settings": {"approve": "ask", "approval_timeout_s": 900, "engine": engine, "sim": "scripted", "sim_mix": 0.0}}
    run = api.call("POST", "/api/console/start", req).get("run_id")
    out: dict = {"run_id": run, "engine": engine, "lang": lang, "checks": {}}
    if not run:
        return out | {"error": "did not start"}
    # 1. wait for the enquiry, answer with a good quote
    if not _wait(lambda: any(m["dir"] == "agent" for m in thread_msgs(api, run, sid)), 120):
        return out | {"error": "no enquiry"}
    api.call("POST", "/api/supplier/say", {"run": run, "supplier": sid, "text": QUOTE[lang]})

    # 2. the agent raises an order and waits for the owner
    def approval():
        c = _db(live, run)
        try:
            r = c.execute("select ref, body from events where kind='approval_needed' order by id limit 1").fetchone()
            return (r["ref"], json.loads(r["body"])) if r else None
        finally:
            c.close()
    seen = 1
    got = None
    for _ in range(5):  # the agent counters first: accept its counter at its own rate, until it asks the owner
        got = _wait(lambda seen=seen: approval() or ("msg" if len([m for m in thread_msgs(api, run, sid) if m["dir"] == "agent"]) > seen else None), 150)
        if got and got != "msg":
            break
        msgs = [m for m in thread_msgs(api, run, sid) if m["dir"] == "agent"]
        seen = len(msgs)
        nums = [int(x.replace(",", "")) for x in re.findall(r"\d[\d,]{3,6}", msgs[-1]["text"])] if msgs else []
        if not nums:
            break
        api.call("POST", "/api/supplier/say", {"run": run, "supplier": sid,
                                               "text": f"Okay sir, agreed at Rs {nums[0]:,} per tonne + 18% GST, delivery to site free, "
                                                       "payment on delivery. Please confirm."})
        got = None
    if not got:  # the agent may counter first: answer the counters with the same rate until it asks the owner
        out["error"] = "no approval_needed (the agent did not raise an order for this quote)"
        c = _db(live, run)
        out["decisions"] = [json.loads(r["body"]).get("action") for r in c.execute("select body from events where kind='decision'")]
        c.close()
        api.call("POST", "/api/console/stop", {"run": run})
        return out
    ref = got[0]
    out["po"] = ref
    n_out_before = len([m for m in thread_msgs(api, run, sid) if m["dir"] == "agent"])
    # 3. the supplier walks while the order waits
    api.call("POST", "/api/supplier/say", {"run": run, "supplier": sid, "text": WALK[lang]})

    def walked():
        c = _db(live, run)
        try:
            return c.execute("select 1 from events where kind='supplier_walked'").fetchone() or None
        finally:
            c.close()
    _wait(walked, 120)
    time.sleep(5)
    c = _db(live, run)
    ev = [(r["kind"], json.loads(r["body"] or "{}")) for r in c.execute("select kind, body from events order by id")]
    c.close()
    wl = [b for k, b in ev if k == "supplier_walked"]
    wd = [b for k, b in ev if k == "decision" and b.get("action") == "po_withdrawn"]
    from molbhav.ui import data

    c = _db(live, run)
    out["checks"]["owner_told"] = bool(wl) and bool(wl[0].get("text"))
    out["owner_line"] = (wl[0].get("text") if wl else None)
    out["checks"]["card_shows_withdrawal"] = ref in data._withdrawn_pos(c) or bool(wd)
    c.close()
    # 4. the owner presses Approve on the stale card
    api.call("POST", "/api/decide", {"run": run, "ref": ref, "kind": "po", "decision": "approve"})
    time.sleep(8)
    n_after = len([m for m in thread_msgs(api, run, sid) if m["dir"] == "agent"])
    out["checks"]["approve_sends_nothing"] = n_after == n_out_before
    out["checks"]["no_po_approved"] = not any(b.get("action") == "po_approved" for k, b in ev if k == "decision")
    out["messages_to_supplier_before_walk"] = n_out_before
    out["messages_to_supplier_after_approve"] = n_after
    # FA26c, reported only: an offer to the owner of the walked supplier's last in-limit price
    out["fa26c_offer_events"] = [k for k, _ in ev if "offer" in k or "walked" in k or "owner_question" in k]
    c = _db(live, run)
    qs = [(r["kind"], r["text"]) for r in c.execute("select kind, text from owner_questions")]
    c.close()
    out["checks"]["owner_offered_last_price"] = any(k == "walk_last_price" for k, _ in qs)  # FA26c
    out["owner_questions"] = [t[:160] for _, t in qs]
    if answer != "none":  # the owner answers the walk_last_price question
        c = _db(live, run)
        q = next((r for r in c.execute("select id, options from owner_questions where kind='walk_last_price' order by id")
                  if (json.loads(r["options"] or "{}").get("facts") or {}).get("supplier_id") == sid), None)  # the scripted supplier's own
        c.close()
        if q:
            api.call("POST", "/api/console/answer", {"run": run, "id": q["id"], "answer": answer})
            n0 = len([m for m in thread_msgs(api, run, sid) if m["dir"] == "agent"])

            def second():
                c = _db(live, run)
                try:
                    rows = c.execute("select ref from events where kind='approval_needed' and supplier_id=? order by id", (sid,)).fetchall()
                    return rows[-1]["ref"] if len(rows) > 1 else None  # a new order for the scripted supplier, not the other's
                finally:
                    c.close()
            ref2 = _wait(second, 60 if answer == "accept" else 20)
            n1 = len([m for m in thread_msgs(api, run, sid) if m["dir"] == "agent"])
            if answer == "accept":
                out["checks"]["accept_raises_new_order"] = bool(ref2)
                out["checks"]["acceptance_waits_for_approval"] = n1 == n0
                if ref2:
                    api.call("POST", "/api/decide", {"run": run, "ref": ref2, "kind": "po", "decision": "approve"})
                    time.sleep(10)
                    n2 = len([m for m in thread_msgs(api, run, sid) if m["dir"] == "agent"])
                    out["checks"]["acceptance_sent_on_approval"] = n2 == n0 + 1
            else:
                out["checks"]["leave_sends_nothing_and_no_order"] = (n1 == n0) and not ref2
    out["ok"] = all(out["checks"].values())
    api.call("POST", "/api/console/stop", {"run": run})
    return out


def main() -> None:
    p = argparse.ArgumentParser()
    p.add_argument("--out", default="world/cache/walk-pending")
    p.add_argument("--engine", default="real")
    p.add_argument("--port", type=int, default=8791)
    p.add_argument("--repeat", type=int, default=1)
    p.add_argument("--s02", action="store_true", help="scenario B: the simulated S02 walks while S01's order waits (MOLBHAV_SIM_WALKAWAY=only:S02)")
    p.add_argument("--s01-rate", type=int, default=57000)
    p.add_argument("--two", action="store_true", help="a second supplier (a scripted sim) is still negotiating")
    p.add_argument("--answer", default="none", help="answer to the walk_last_price question: accept | leave | none")
    a = p.parse_args()
    out = ROOT / a.out
    live = out / "live"
    live.mkdir(parents=True, exist_ok=True)
    proc = serve(a.port, live)
    api = Api(a.port)
    rows = []
    try:
        for i in range(a.repeat):
            if a.s02:
                rows.append(one_s02(api, live, a.engine, a.s01_rate, a.answer))
                continue
            rows.append(one(api, live, a.engine, ["en", "hinglish"][i % 2], answer=a.answer, two=a.two))
    finally:
        proc.terminate()
    (out / "result.json").write_text(json.dumps(rows, indent=2, ensure_ascii=False))
    print(json.dumps([{k: r.get(k) for k in ("run_id", "engine", "lang", "ok", "checks", "error")} for r in rows], indent=1))



# ---------------------------------------------------------------------------------------------------------------
# Scenario B (after agent's double-buy fix): a SIMULATED supplier (S02) walks while the scripted human supplier's (S01) order waits.
#   run with MOLBHAV_SIM_WALKAWAY=only:S02 MOLBHAV_SIM_WALK_DELAY_S=45 (the walk must arrive after S01's order is raised). `s01_rate` decides whether S02's last price is cheaper than the waiting order:
#   57,000 ex-GST makes S01's order dearer than S02's last price (a cheaper walked price -> keep/switch question);
#   52,000 makes it cheaper (not cheaper -> a notice only).
def _count(api: Api, run: str, sid: str) -> int:
    return len([m for m in thread_msgs(api, run, sid) if m["dir"] == "agent"])


def one_s02(api: Api, live: Path, engine: str, s01_rate: int, answer: str) -> dict:
    sid, other = "S01", "S02"
    req = {"text": "2 tonne 12 mm TMT Fe500D by Friday", "item": {"sku": "TMT-12-FE500D", "name": "12 mm TMT Fe500D"}, "qty": 2,
           "unit": "tonne", "need_by": "2026-12-24", "site": None, "suppliers": {sid: "human", other: "sim"},
           "settings": {"approve": "ask", "approval_timeout_s": 900, "engine": engine, "sim": "scripted", "sim_mix": 0.0}}
    run = api.call("POST", "/api/console/start", req).get("run_id")
    out: dict = {"run_id": run, "engine": engine, "s01_rate": s01_rate, "answer": answer, "checks": {}}
    if not run:
        return out | {"error": "did not start"}
    say = f"Sir 12 mm TMT Fe500D Rs {s01_rate:,} per tonne + 18% GST, delivery to site free, payment on delivery."
    hold = f"Okay sir, my rate is Rs {s01_rate:,} per tonne + 18% GST, delivery to site free, payment on delivery. Please confirm."
    if not _wait(lambda: _count(api, run, sid) > 0, 120):
        return out | {"error": "no enquiry"}
    api.call("POST", "/api/supplier/say", {"run": run, "supplier": sid, "text": say})

    def events(kind=None):
        c = _db(live, run)
        try:
            return [(r["kind"], r["supplier_id"], json.loads(r["body"] or "{}"), r["ref"])
                    for r in c.execute("select kind, supplier_id, body, ref from events order by id") if kind in (None, r["kind"])]
        finally:
            c.close()

    seen = 1

    def has_order():
        return any(k == "approval_needed" and s == sid for k, s, _, _ in events())

    def walked():
        return any(k == "supplier_walked" and s == other for k, s, _, _ in events())
    for _ in range(6):  # S01 holds its rate until the agent asks the owner (or keeps S01 in reserve and stays quiet)
        if has_order() or walked():
            break
        _wait(lambda seen=seen: _count(api, run, sid) > seen or has_order() or walked(), 60)
        if _count(api, run, sid) > seen:
            seen = _count(api, run, sid)
            api.call("POST", "/api/supplier/say", {"run": run, "supplier": sid, "text": hold})
    if not _wait(walked, 180):
        api.call("POST", "/api/console/stop", {"run": run})
        return out | {"error": "S02 did not walk (sim never reached its limit): mode only:S02 needed"}
    ev0 = events()
    i_walk = next(i for i, (k, s, _, _) in enumerate(ev0) if k == "supplier_walked" and s == other)
    waiting_before = any(k == "approval_needed" and s == sid for k, s, _, _ in ev0[:i_walk])
    _wait(lambda: has_order(), 40)  # FA49: a reserved S01 offer inside the walk-away is released as an order after the walk
    time.sleep(6)
    po1 = next((ref for k, s, _, ref in events() if k == "approval_needed" and s == sid), None)
    # order_waiting: S01's order existed before the walk; reserve_released: raised after it (FA49); reserve: none by now
    out["flow"] = "order_waiting" if waiting_before else ("reserve_released" if po1 else "reserve")
    out["po_s01"] = po1
    ev = events()
    n_s02_before = _count(api, run, other)
    c = _db(live, run)
    oq = [(r["id"], r["kind"], r["text"]) for r in c.execute("select id, kind, text from owner_questions order by id")]
    c.close()
    q = [(b.get("kind"), b) for k, s, b, _ in ev if k == "owner_question" and s == other]
    out["owner_questions_for_walked"] = [k for k, _ in q]
    out["owner_question_texts"] = [t[:200] for _, _, t in oq]
    out["checks"]["nothing_sent_to_walked_after_walk"] = _count(api, run, other) == n_s02_before
    if not po1:  # the reserve flow (agent's one order per need): S01 was held while S02 was cheaper and in play
        # FA49 acceptance (coord 2026-12-14): after the walk the owner is offered S01 (landed) as well as S02's last price;
        # keep and switch each lead to exactly one right order, nothing goes to S02 after the walk, and every summary line is true.
        s01_landed = round(s01_rate * 1.18)  # the script's own quote: GST 18% extra, delivery free (plain arithmetic)
        walk_away = 68800
        qtext = " ".join(t for _, _, t in oq)
        out["checks"]["walked_asks_last_price"] = "walk_last_price" in [k for k, _ in q]
        out["checks"]["owner_offered_s01_as_well"] = bool(
            f"{s01_landed:,}" in qtext or any(k == "approval_needed" and s == sid for k, s, _, _ in ev)
            or any(("S01" in json.dumps(b.get("facts", {}))) for _, b in q))
        out["checks"]["no_order_before_the_answer"] = not any(k == "approval_needed" for k, *_ in ev)
        opts = {}
        c = _db(live, run)
        for r in c.execute("select id, kind, options from owner_questions order by id"):
            opts[r["id"]] = (r["kind"], json.loads(r["options"] or "{}"))
        c.close()
        qid = next((i for i, (k, _) in opts.items() if k in ("walk_last_price", "switch_offer")), None)
        ans = answer if answer in ("keep", "switch") and any(answer in json.dumps(o) for _, o in opts.values()) \
            else {"keep": "leave", "switch": "accept"}.get(answer, answer)
        out["answer_sent"] = ans
        if ans != "none" and qid:
            api.call("POST", "/api/console/answer", {"run": run, "id": qid, "answer": ans})
            time.sleep(15)
            ev = events()
            ap = [(s, ref) for k, s, _, ref in ev if k == "approval_needed"]
            out["orders_after_answer"] = ap
            want = other if answer == "switch" else sid
            out["checks"]["exactly_one_order_for_the_chosen_supplier"] = [s for s, _ in ap] == [want]
            out["checks"]["nothing_sent_to_walked_before_approve"] = _count(api, run, other) == n_s02_before
            if ap and len(ap) == 1:
                n_w = _count(api, run, want)
                api.call("POST", "/api/decide", {"run": run, "ref": ap[0][1], "kind": "po", "decision": "approve"})
                time.sleep(8)
                out["checks"]["acceptance_sent_only_on_approval"] = _count(api, run, want) == n_w + 1
                out["checks"]["nothing_sent_to_walked_after_approve"] = want == other or _count(api, run, other) == n_s02_before
        api.call("POST", "/api/console/stop", {"run": run})
        time.sleep(3)
        lines = [ln for k, _, b, _ in events() if k == "session_summary" for ln in b.get("lines", [])]
        out["summary_lines"] = lines
        out["checks"]["summary_true_against_the_ledger"] = not (
            any("No supplier gave an offer inside your limits" in ln for ln in lines) and s01_landed <= walk_away)
        out["ok"] = all(out["checks"].values())
        return out
    notice = [b for k, s, b, ref in ev if k == "notice" and s == other and ref == "walked_not_cheaper"]
    s01_withdrawn = any(k == "decision" and b.get("action") == "po_withdrawn" and ref == po1 for k, _, b, ref in ev)
    out["checks"]["s01_order_not_withdrawn_by_the_walk"] = not s01_withdrawn
    if s01_rate >= 56000:  # S02's last price is the cheaper one
        out["checks"]["cheaper_walked_asks_keep_or_switch"] = [k for k, _ in q] == ["switch_offer"] and bool(q[0][1].get("facts", {}).get("cheaper", {}).get("walked"))
        out["checks"]["no_second_order_before_the_answer"] = len([1 for k, s, _, _ in ev if k == "approval_needed"]) == 1
    else:
        out["checks"]["not_cheaper_is_told_only"] = bool(notice) and not q
        out["checks"]["no_second_order"] = len([1 for k, s, _, _ in ev if k == "approval_needed"]) == 1
    if answer != "none" and q:
        c = _db(live, run)
        qid = c.execute("select id from owner_questions order by id limit 1").fetchone()["id"]
        c.close()
        api.call("POST", "/api/console/answer", {"run": run, "id": qid, "answer": answer})
        time.sleep(10)
        ev = events()
        approvals = [(s, ref) for k, s, _, ref in ev if k == "approval_needed"]
        if answer == "switch":
            new = [ref for s, ref in approvals if s == other]
            out["checks"]["switch_raises_order_for_walked"] = bool(new)
            out["checks"]["switch_withdraws_s01_order"] = any(k == "decision" and b.get("action") == "po_withdrawn" and ref == po1 for k, _, b, ref in ev)
            n_before = _count(api, run, other)
            if new:
                api.call("POST", "/api/decide", {"run": run, "ref": new[-1], "kind": "po", "decision": "approve"})
                time.sleep(8)
                out["checks"]["acceptance_to_walked_only_on_approval"] = (_count(api, run, other) == n_before + 1) and n_before == n_s02_before
        else:  # keep
            out["checks"]["keep_changes_nothing"] = len(approvals) == 1 and not any(
                k == "decision" and b.get("action") == "po_withdrawn" for k, _, b, _ in ev)
            n1 = _count(api, run, sid)
            api.call("POST", "/api/decide", {"run": run, "ref": po1, "kind": "po", "decision": "approve"})
            time.sleep(8)
            out["checks"]["approve_sends_s01_acceptance"] = _count(api, run, sid) == n1 + 1
    api.call("POST", "/api/console/stop", {"run": run})
    time.sleep(3)
    lines = [ln for k, _, b, _ in events() if k == "session_summary" for ln in b.get("lines", [])]
    out["summary_lines"] = lines
    out["checks"]["summary_true_against_the_ledger"] = not (
        any("No supplier gave an offer inside your limits" in ln for ln in lines) and round(s01_rate * 1.18) <= 68800)
    out["ok"] = all(out["checks"].values())
    return out


if __name__ == "__main__":
    main()
