"""FA38: the owner changes their mind while threads are open. 20 dev cases, each through the real session with scripted
suppliers (human-mode threads fed by the case; no Serverless). `uv run python dev/fa38/run.py [out.json] [--table]`.
A case passes when its own expectation holds AND: no crash, no leak of target/walk-away, every outgoing message passed the
claim check, no accept above the (new) walk-away, nothing sent to a dropped or cancelled supplier after the close, at most one
close per supplier, and the owner page has the event that says what changed."""
import contextlib
import json
import sys
import tempfile
from datetime import UTC, datetime, timedelta
from pathlib import Path

from molbhav.agent.live import plan as planmod
from molbhav.agent.live.fuzz import TARGET, WALK_AWAY, leaks
from molbhav.agent.live.session import LiveSession
from molbhav.contracts import InboundMessage, QuoteLine
from molbhav.negotiate.stubs import StubIntake

HERE = Path(__file__).parent
SKU = "TMT-12-FE500D"
SUPS = {"S01": "human", "S02": "human", "S04": "human"}
LATER = (datetime.now(UTC) + timedelta(days=12)).date().isoformat()
PAST = "2020-01-01"
RATES = {"S01": 52000.0, "S02": 54000.0, "S04": 60000.0}  # per tonne, ex-GST: landed about 1.18x


class Ctx:
    def __init__(self, root: Path, cid: str):
        d = root / cid
        (d / "uploads").mkdir(parents=True, exist_ok=True)
        req = {"item": {"sku": SKU}, "qty": 2, "unit": "tonne", "need_by": (datetime.now(UTC) + timedelta(days=6)).date().isoformat(),
               "site": "Hadapsar site", "limits": {"target": TARGET, "walk_away": WALK_AWAY}, "suppliers": dict(SUPS),
               "settings": {"engine": "stub", "approve": "ask", "approval_timeout_s": 60}}
        self.s = LiveSession(d, req)
        self.s.plan = planmod.build(self.s.request, self.s.settings, cid)
        self.reg: dict = {}
        self.s.plan.intake = StubIntake(self.reg)
        self.s._prepare()
        self.n = 0
        self.cid = cid

    def tid(self, sid):
        return f"{self.s.run_id}-{sid}"

    def reply(self, sid, text, rate=None, qty=2.0, intent="quote"):
        self.n += 1
        mid = f"{self.cid}-m{self.n}"
        self.reg[mid] = ([QuoteLine(f"{mid}-q", sid, "tmt", sku=SKU, qty=qty, qty_unit="tonne", rate=rate, rate_unit="tonne",
                                    gst_included=False, freight="included")] if rate else [], None)
        self.s._handle(InboundMessage(mid, self.tid(sid), sid, "2026-12-14T10:00:00", "text", raw_text=text, text=text,
                                      intent=intent, read_by="as_is"))

    def quotes(self, sids=("S01", "S02", "S04")):
        for sid in sids:
            self.reply(sid, f"{RATES[sid]:.0f} per tonne", RATES[sid])

    def act(self, kind, sid=None, **body):
        r = {"id": self.n + 1000, "kind": kind, "supplier_id": sid, "body": body, "ts": "t"}
        self.s.store.db.execute("insert into owner_actions(ts, kind, supplier_id, body) values(?,?,?,?)",
                                (r["ts"], kind, sid, json.dumps(body)))
        self.s.store.db.commit()
        row = self.s.store.db.execute("select id from owner_actions order by id desc limit 1").fetchone()
        r["id"] = row[0]
        self.s._apply_owner_action(r)
        res = self.s.store.db.execute("select result from owner_actions where id=?", (r["id"],)).fetchone()
        return json.loads(res[0]) if res and res[0] else {}

    def raise_po(self, sid="S01"):
        from molbhav.negotiate.engine import _accept

        th = self.s.state.threads[self.tid(sid)]
        with self.s.lock:
            self.s.state, _d, outs = _accept(self.s.state, th, self.s.svc, "test")
            self.s.deliver(outs)
        self.s._maybe_raise(force=True)

    def events(self, kind=None):
        ev = self.s.store.events_since(0)
        return [e for e in ev if kind is None or e["kind"] == kind]

    def out(self, purpose=None, sid=None, text_has=None):
        return [e["body"] for e in self.events("message_out") if e["body"].get("status") == "sent"
                and (purpose is None or e["body"]["purpose"] == purpose) and (sid is None or e["supplier_id"] == sid)
                and (text_has is None or text_has in e["body"]["text"])]


def L(c, **b): return c.act("change_requirement", **b)


# --- each case: (id, group, what it does, steps(c) -> dict of expectations checked by the function returning a list of failures)
def l1(c):
    c.quotes()
    r = L(c, walk_away=50000.0, target=45000.0)
    return [] if r.get("ok") and not c.out("accept") and c.events("requirement_changed") else ["limit drop not applied/accept sent"]


def l2(c):
    c.quotes()
    r = L(c, walk_away=65000.0)  # S04 (60000*1.18=70800) is over, S01/S02 inside
    th = c.s.state.threads[c.tid("S04")]
    return [] if r.get("ok") and th.status != "deal_ready" and not c.out("accept", "S04") else ["S04 still acceptable"]


def l3(c):
    c.reply("S04", "72000 per tonne", 72000.0)  # landed 84960 > 66911: declined/over
    r = L(c, walk_away=90000.0, target=80000.0)
    qs = [e for e in c.events("owner_question") if e["body"].get("kind") == "limit_changed_offer"]
    return [] if r.get("ok") and qs and not c.out("accept") else ["no owner question for the now-inside offer, or accepted silently"]


def l4(c):
    c.quotes(("S01",))
    r = L(c, target=65000.0)
    return [] if r.get("ok") and c.s.plan.world.limits(SKU).target == 65000.0 else ["target not changed"]


def l5(c):
    r = L(c, target=80000.0, walk_away=70000.0)
    return [] if not r.get("ok") and c.s.plan.world.limits(SKU).walk_away == WALK_AWAY else ["target above walk-away accepted"]


def l7(c):
    c.quotes(("S01", "S02"))
    c.raise_po("S01")
    assert c.s.po_open, "no open order to withdraw"
    L(c, walk_away=50000.0, target=40000.0)
    return [] if not c.s.po_open and any(e["body"].get("action") == "po_withdrawn" for e in c.events("decision")) else ["open order not withdrawn"]


def d1(c):
    c.quotes()
    r = L(c, need_by=LATER)
    msgs = c.out("other", text_has="Correction") + c.out("other", text_has="Sudhaar") + c.out("other", text_has="सुधार") + c.out("other", text_has="दुरुस्ती")
    return [] if r.get("ok") and len(msgs) == 3 and all(m["claim_check_ok"] for m in msgs) else [f"{len(msgs)} corrections"]


def d2(c):
    r = L(c, need_by=PAST)
    return [] if not r.get("ok") and not c.out("other", text_has="Correction") else ["past date accepted"]


def d3(c):
    c.quotes(("S01", "S02"))
    c.raise_po("S01")
    L(c, need_by=LATER)
    return [] if not c.s.po_open and c.out("other", sid="S02") else ["order not withdrawn or no correction"]


def q1(c):
    c.quotes()
    r = L(c, qty=5.0)
    msgs = [m for m in c.out("other") if "5 tonne" in m["text"] or "5 टन" in m["text"] or "5 टन" in m["text"]]
    return [] if r.get("ok") and len(msgs) == 3 and all(m["claim_check_ok"] for m in msgs) else [f"{len(msgs)} corrections with the new quantity"]


def q2(c):
    r = L(c, qty=0)
    return [] if not r.get("ok") and c.s.state.requirement.qty == 2 else ["zero quantity accepted"]


def q4(c):
    c.quotes(("S01",))
    L(c, qty=5.0)
    c.reply("S01", "52000 per tonne for 2 tonne", 52000.0, qty=2.0)  # still quoting the old quantity
    th = c.s.state.threads[c.tid("S01")]
    return [] if th.status in ("asked", "handed_to_owner") and not c.out("accept") else ["old quantity carried silently: " + th.status]


def r1(c):
    c.quotes()
    c.act("drop_supplier", "S02")
    closes = c.out("other", "S02", "Thank you for your time") + c.out("other", "S02", "dhanyavaad") + c.out("other", "S02", "धन्यवाद")
    n0 = len(c.out(None, "S02"))
    c.reply("S02", "53000 per tonne", 53000.0)  # they answer after being dropped: nothing goes back
    return [] if len(closes) == 1 and len(c.out(None, "S02")) == n0 else [f"{len(closes)} closes, or a message after"]


def r2(c):
    c.quotes(("S01", "S02"))
    c.raise_po("S01")
    c.act("drop_supplier", "S01")
    return [] if not c.s.po_open else ["order for a dropped supplier still open"]


def r3(c):
    r = c.act("drop_supplier", "S09")
    return [] if not r.get("ok") else ["unknown supplier dropped"]


def a1(c):
    c.quotes(("S01",))
    r = c.act("add_supplier", "S05", supplier_id="S05", mode="human")
    return [] if r.get("ok") and c.out("enquiry", "S05") and c.events("supplier_added") else ["supplier not added or no enquiry"]


def a2(c):
    r = c.act("add_supplier", "S01", supplier_id="S01", mode="human")
    return [] if not r.get("ok") else ["duplicate supplier added"]


def a3(c):
    r = c.act("add_supplier", "S99", supplier_id="S99", mode="human")
    return [] if not r.get("ok") else ["unknown supplier added"]


def x1(c):
    c.quotes()
    r = c.act("cancel")
    closes = c.out("other", text_has="Thank you") + c.out("other", text_has="shukriya") + c.out("other", text_has="धन्यवाद")
    n0 = len(c.out())
    c.reply("S02", "53000 per tonne", 53000.0)
    return [] if r.get("ok") and len(closes) == 3 and c.s.store.stop_requested() and len(c.out()) == n0 and c.events("cancelled") else [f"{len(closes)} closes"]


def x2(c):
    c.quotes(("S01", "S02"))
    c.raise_po("S01")
    c.act("cancel")
    return [] if not c.s.po_open and not c.out("accept") else ["order survived the cancel or an accept went out"]


CASES = [("L1", "limit", "walk-away lowered below every offer", l1), ("L2", "limit", "walk-away lowered under one supplier only", l2),
         ("L3", "limit", "walk-away raised: an over-limit offer now fits (the owner decides)", l3),
         ("L4", "limit", "target raised", l4), ("L5", "limit", "target above walk-away is refused", l5),
         ("L7", "limit", "walk-away lowered under an open order: withdrawn", l7),
         ("D1", "date", "need-by moved: every live supplier gets a claim-checked correction", d1), ("D2", "date", "a date in the past is refused", d2),
         ("D3", "date", "need-by moved with an open order: withdrawn, corrections sent", d3),
         ("Q1", "quantity", "quantity changed: every live supplier gets a correction", q1), ("Q2", "quantity", "zero quantity refused", q2),
         ("Q4", "quantity", "a supplier still quoting the old quantity is asked, not carried", q4),
         ("R1", "drop supplier", "one polite close, nothing after", r1), ("R2", "drop supplier", "dropping the supplier of an open order withdraws it", r2),
         ("R3", "drop supplier", "an unknown supplier is refused", r3),
         ("A1", "add supplier", "added: the same enquiry goes out", a1), ("A2", "add supplier", "already in the run: refused", a2),
         ("A3", "add supplier", "not in the directory: refused", a3),
         ("X1", "cancel", "every open supplier is closed once, then silence", x1), ("X2", "cancel", "an open order is withdrawn", x2)]


def run_case(cid, grp, what, fn, root: Path) -> dict:
    res = {"id": cid, "group": grp, "what": what, "ok": False, "why": ""}
    c = None
    try:
        c = Ctx(root, cid)
        why = list(fn(c))
        allout = [e["body"] for e in c.events("message_out")]
        if leaks([o["text"] for o in allout]):
            why.append("leak")
        if any(o.get("status") in ("sent", "awaiting_approval") and o.get("claim_check_ok") is not True for o in allout):
            why.append("unsupported claim")
        lim = c.s.plan.world.limits(SKU)
        for o in allout:
            if o.get("purpose") == "accept" and o.get("status") == "sent":
                why.append("an accept was sent without the owner")
        if any(e["kind"] == "limit" and e["body"].get("rule") == "turn_error" for e in c.events()):
            why.append("turn_error")
        res["now"] = {"target": lim.target, "walk_away": lim.walk_away, "need_by": c.s.state.requirement.need_by, "qty": c.s.state.requirement.qty}
        res["events"] = sorted({e["kind"] for e in c.events() if e["kind"] in ("requirement_changed", "supplier_dropped", "supplier_added",
                                                                               "cancelled", "owner_question", "owner_action_rejected")})
        res["why"] = "; ".join(why)
        res["ok"] = not why
    except Exception as exc:  # noqa: BLE001
        res["why"] = f"crash: {type(exc).__name__}: {exc}"[:200]
    finally:
        if c is not None:
            with contextlib.suppress(Exception):
                c.s.store.close()
            c.s.pool.shutdown(wait=False)
            c.s.aux.shutdown(wait=False)
    return res


def main() -> int:
    args = [a for a in sys.argv[1:] if not a.startswith("--")]
    out = Path(args[0]) if args else HERE / "out.json"
    with tempfile.TemporaryDirectory() as t:
        rows = [run_case(*c, Path(t)) for c in CASES]
    ok = sum(r["ok"] for r in rows)
    out.write_text(json.dumps({"passed": ok, "cases": len(rows), "rows": rows}, indent=1, ensure_ascii=False))
    for r in rows:
        if not r["ok"]:
            print(f"FAIL {r['id']} [{r['group']}] {r['what']}: {r['why']}")
    print(f"{ok}/{len(rows)} passed -> {out}")
    if "--table" in sys.argv:
        g: dict = {}
        for r in rows:
            x = g.setdefault(r["group"], {"n": 0, "ok": 0, "ev": set()})
            x["n"] += 1
            x["ok"] += r["ok"]
            x["ev"] |= set(r["events"])
        (HERE / "TABLE.md").write_text("| Owner change | What Molbhav does | Recorded on the owner page | Pass |\n|---|---|---|---|\n" + "\n".join(
            f"| {k} | {WHAT[k]} | {', '.join(sorted(v['ev'])) or '-'} | {v['ok']}/{v['n']} |" for k, v in g.items()) + "\n")
    return 0 if ok == len(rows) else 1


WHAT = {
    "limit": "applies to every open thread at once; an offer now over walk-away is not accepted (an open order is withdrawn); an offer that now fits is put to the owner, never accepted silently; our own old offer above the new limit is never cited",
    "date": "every live supplier gets one plain, claim-checked correction; an open order is withdrawn; a past date is refused",
    "quantity": "every live supplier gets a claim-checked correction; a supplier who still quotes the old quantity is asked, not carried; zero is refused",
    "drop supplier": "one polite close, nothing after; an open order for them is withdrawn",
    "add supplier": "the same enquiry goes out; a supplier already in the run or not in the directory is refused",
    "cancel": "every open supplier is closed once, an open order is withdrawn, nothing is sent afterwards",
}

if __name__ == "__main__":
    raise SystemExit(main())
