"""FW37: a seeded money fuzz over the live session. Stub engine: no LLM, no SIE, no network.

A seed makes a random sequence of supplier events (quote, revised quote, changed credit/advance/qty/delivery, a retraction, two
quotes in one message, an accept), owner actions (approve the order card, approve an old card, reject, stop a supplier, cancel) and
crash/restore, with idle ticks between. After every step the invariants are checked; a failing seed is shrunk to a short repro.

    uv run python -m molbhav.sim.money_fuzz --seeds 2000 --out world/results/fw37-<date>
    uv run python -m molbhav.sim.money_fuzz --seed 17 --shrink      # one seed, minimal repro

Invariants (a violation names the step):
  I1  an accept that goes out carries the approved order's rate, qty and landed in its stamp, its own_offer claim is that rate, and the
      order cites the supplier's quote line current at the moment of approval, with that same rate.
  I2  no accept leaves for an approval that was stale (the order or the quote changed after the card), for an order that is not the one
      open, or after the supplier was stopped / the request cancelled.
  I3  an accept whose stored row is withdrawn is never sent afterwards (an out_id never goes withdrawn -> sent).
  I4  at most one accept is ever sent per run (one order per need).
  I5  a blocked order raises no card, and with no change in the records it is re-raised at most twice.
  I6  every order card shown (approval_needed) passes the session's own check at the moment it is raised.
"""

from __future__ import annotations

import argparse
import contextlib
import json
import random
import re
import shutil
import sys
import tempfile
import time
from datetime import UTC, datetime
from pathlib import Path
from typing import ClassVar

SKU = "TMT-12-FE500D"
REQ = {"item": {"sku": SKU}, "qty": 2, "unit": "tonne", "need_by": "2026-12-20", "site": "Hadapsar site",
       "limits": {"target": 64200, "walk_away": 70200}, "suppliers": {"S10": "human", "S01": "human"},
       "settings": {"engine": "stub", "approve": "ask", "approval_timeout_s": 900}}
SUPPLIERS = ("S10", "S01")
STEPS = ("quote", "quote", "quote", "revise", "change_term", "change_term", "retract", "two_lines", "accept", "accept", "accept",
         "tick", "tick", "tick", "approve", "approve", "approve", "approve_old", "reject", "stop", "cancel", "crash", "crash", "late_quote", "skew",
         "repeat_same", "repeat_same", "repeat_changed", "repeat_changed",
         "approve_defer", "approve_defer", "crash_raw", "crash_mid_approval", "drift",
         "approval_timeout", "expired_quote", "guard_down", "guard_up")


class _Killed(Exception):
    pass


MODEL_WORD = "ZZMODEL"


class FakeModel:
    """The model behind HybridDrafter in the fuzz: every word it writes carries MODEL_WORD, and each call is logged with whether a guard
    episode was open (rig bookkeeping, not the session's flag), so 'no model text while the guard is down' is checkable."""

    live_wording = True
    tokens_in = tokens_out = 0

    def __init__(self, rig) -> None:
        self.rig = rig

    def wording(self, purpose, lang, facts):
        self.rig.model_calls.append(("wording", self.rig.guard_open))
        return f"{MODEL_WORD} ji,", f"{MODEL_WORD} dhanyavad"

    def draft(self, purpose, lang, facts):
        self.rig.model_calls.append(("draft", self.rig.guard_open))
        return f"{MODEL_WORD} free text", []


class Violation(Exception):
    def __init__(self, inv: str, msg: str):
        super().__init__(f"{inv}: {msg}")
        self.inv, self.msg = inv, msg


class Rig:
    req_extra: ClassVar[dict] = {}  # a subclass can change the request (limits, ...)
    """One session over one run folder; `crash()` replaces it with a new object over the same folder (nothing kept in memory)."""

    def __init__(self, root: Path, name: str = "run", qty: float = 2.0, subdir: str = "", sku: str = SKU, extra: dict | None = None):
        from molbhav.negotiate.stubs import StubIntake

        if extra is not None:
            self.req_extra = extra  # a per-seed change of the request (stage timebox settings)
        self.root, self.name, self.qty, self.subdir, self.sku = root, name, qty, subdir, sku
        self.registry: dict = {}
        self.intake = StubIntake(self.registry)
        self.n_msg = 0
        self.s = None
        self.seen_withdrawn: set[str] = set()
        self.sent_accepts: list[dict] = []
        self.seen_pos: list[str] = []
        self.blocked_since_change: dict[str, int] = {}
        self.dead: set[str] = set()  # suppliers stopped by the owner
        self.cancelled = False
        self.crashes = 0
        self.checked_cards: set[str] = set()
        self.card_print: dict[str, tuple] = {}
        self.model_calls: list[tuple[str, bool]] = []  # (kind, guard episode open) per call to the drafting model
        self.guard_open = False
        self.guard_mark = 0  # the last message_out event id before the current guard episode opened
        self._open(first=True)

    def _open(self, first: bool) -> None:
        from molbhav.agent.live import plan as planmod
        from molbhav.agent.live.session import LiveSession

        s = LiveSession(self.root / self.subdir / self.name, {**REQ, **self.req_extra, "item": {"sku": self.sku}, "qty": self.qty})
        s.store.set_session(status="starting" if first else "running")
        s.plan = planmod.build(s.request, s.settings, self.name)
        s.plan.intake = self.intake
        from molbhav.negotiate.draft import HybridDrafter

        s.plan.drafter = HybridDrafter(FakeModel(self))  # a drafter that can write model text, so the guard-down rule is testable
        self.guard_open = False  # a restart opens no episode
        s.resubmitted = []
        s._submit = lambda *a, **k: s.resubmitted.append(a)  # type: ignore[method-assign]  # nothing runs in the background
        if first:
            s._prepare()
        else:
            s._restore()
            s._resume_turns()
        self.s = s

    # ---- supplier side
    def tid(self, sid: str) -> str:
        return f"{self.name}-{sid}"

    def feed(self, sid: str, lines: list, text: str, intent: str = "quote") -> None:
        from molbhav.contracts import InboundMessage

        self.n_msg += 1
        mid = f"m{self.n_msg}"
        self.registry[mid] = (lines, None)
        self.s._handle(InboundMessage(mid, self.tid(sid), sid, datetime.now(UTC).isoformat(), "text", raw_text=text, text=text,
                                      lang=None, intent=intent, read_by="as_is"))

    def line(self, sid: str, rate: float, **kw):
        from molbhav.contracts import QuoteLine

        self.n_msg += 1
        base = {"qty": self.qty, "qty_unit": "tonne", "gst_included": False, "freight": "included", "credit_days": 15}
        return QuoteLine(f"q{self.n_msg}-{sid}", sid, "12 sutta saria", sku=self.sku, rate=rate, rate_unit="tonne", **{**base, **kw})

    # ---- owner side
    def decide(self, ref: str, decision: str) -> None:
        self.s.store.db.execute("insert or ignore into approvals(run_id, ref, kind, decision, ts) values(?,?,?,?,?)",
                                (self.s.run_id, ref, "po", decision, "t"))
        self.s.store.db.commit()

    def owner_action(self, kind: str, sid: str | None = None, body: dict | None = None) -> None:
        n = self.s.store.db.execute("select coalesce(max(id),0)+1 from owner_actions").fetchone()[0]
        self.s._apply_owner_action({"id": n, "ts": "t", "kind": kind, "supplier_id": sid, "body": body or {}})

    # ---- records
    def events(self, kind: str) -> list[dict]:
        return [e["body"] | {"_id": e["id"]} for e in self.s.store.events_since(0) if e["kind"] == kind]

    def crash(self, raw: bool = False) -> None:
        """A restart. `raw` skips the checkpoint: the process died before the next loop iteration wrote one."""
        self.crashes += 1
        if not raw:
            self.s._checkpoint()
        self.s.store.close()
        self._open(first=False)

    def crash_mid_approval(self, before: dict) -> None:
        """The process dies inside `_apply_approval`, after the accept went out and before the order document is written, with no
        checkpoint: the restart must not send a second accept."""
        s = self.s
        po = s.po_open["po"] if s.po_open else None
        if po is None:
            return
        before["approving"] = snapshot_for_approval(self, po.po_id)
        self.decide(po.po_id, "approve")

        def boom(*a, **k):
            raise _Killed()

        s._write_po_document = boom  # type: ignore[method-assign]
        with contextlib.suppress(_Killed):
            s._poll_approval()
        self.crash(raw=True)


def _thread(rig: Rig, sid: str):
    return rig.s.state.threads[rig.tid(sid)]


def _po(rig: Rig, po_id: str) -> dict | None:
    return next((p for p in (rig.s.state.pos or []) if p.get("po_id") == po_id), None)


def check(rig: Rig, before: dict, step: str) -> None:
    """The invariants, after one step. `before` is what the harness captured just before an approval was applied."""
    s = rig.s
    # I3: an out_id never goes withdrawn -> sent
    rows = s.store.db.execute("select out_id, status from outbound where run_id=?", (s.run_id,)).fetchall()
    prior_withdrawn = set(rig.seen_withdrawn)  # withdrawn before this step
    for out_id, status in rows:
        if status == "withdrawn":
            rig.seen_withdrawn.add(out_id)
    sent_msgs = [r for r in s.store.messages_in_order() if r["direction"] == "out" and r["body"].get("purpose") == "accept"]
    known = {a["out_id"] for a in rig.sent_accepts}
    for r in sent_msgs:
        if r["msg_id"] in prior_withdrawn and r["msg_id"] not in known:
            raise Violation("I3", f"accept {r['msg_id']} was withdrawn and then sent ({step})")
    for r in sent_msgs:
        if dict(rows).get(r["msg_id"]) == "withdrawn":
            raise Violation("I3b", f"accept {r['msg_id']} was sent, yet its stored row now says withdrawn ({step})")
    sent_ids = {r["msg_id"] for r in sent_msgs}
    new_sent = [r for r in sent_msgs if r["msg_id"] not in {a["out_id"] for a in rig.sent_accepts}]
    # I10: while a guard episode is open nothing the model wrote reaches the supplier: the drafter is template-only
    bad_call = [k for k, down in rig.model_calls if down]
    if bad_call:
        raise Violation("I10", f"the drafting model was called ({bad_call[0]}) while the guard was down ({step})")
    # a message drafted before the episode opened and held for approval is sent as written, but only when a real model guard screened its
    # wording (coord, I10 decision b); one whose stored verdict is empty or rules-only ("none (...)") must have been re-drafted from the template
    if rig.guard_open:
        for r in rig.events("message_out"):
            gm = str(r.get("guard_model") or "")
            if r.get("status") == "sent" and MODEL_WORD in str(r.get("text", "")) and (not gm or gm.startswith("none (")) \
                    and r.get("_id", 0) > rig.guard_mark:
                raise Violation("I10", f"message {r.get('out_id')} sent during a guard outage with model wording screened only by rules "
                                       f"(guard_model {gm!r}) ({step})")
    # I4
    if len(sent_msgs) > len(sent_ids):
        raise Violation("I4", f"the same accept was delivered to the supplier more than once ({len(sent_msgs)} deliveries of {sorted(sent_ids)}) ({step})")
    if len(sent_ids) > 1:
        raise Violation("I4", f"{len(sent_ids)} accepts were sent for one need: {sorted(sent_ids)} ({step})")
    for r in new_sent:
        b = r["body"]
        rig.sent_accepts.append({"out_id": r["msg_id"]})
        ev = [e for e in rig.events("message_out") if e.get("out_id") == r["msg_id"] and e.get("status") == "sent"]
        if not ev:
            raise Violation("I1", f"accept {r['msg_id']} reached the supplier with no message_out event ({step})")
        e = ev[-1]
        po = _po(rig, e.get("po_id") or "")
        obj = (before.get("approving") or {}).get("po_obj")  # the order object carries the live status; state.pos is a snapshot
        status = obj.status if obj is not None and obj.po_id == e.get("po_id") else (po or {}).get("status")
        if po is None or status != "approved":
            raise Violation("I1", f"accept {r['msg_id']} was sent for po {e.get('po_id')!r} that is {status} ({step})")
        ln = (po["lines"] or [{}])[0]
        prate = ln.get("supplier_rate", ln.get("rate"))
        if e.get("landed_per_unit") is None or ln.get("landed_per_unit") is None:
            raise Violation("I1", f"accept {r['msg_id']} was sent with no landed figure on the stamp or the order ({step})")
        if e.get("rate") != prate or e.get("qty") != ln.get("qty") or abs(float(e["landed_per_unit"]) - float(ln["landed_per_unit"])) > 0.011:
            raise Violation("I1", f"stamp {e.get('rate')}/{e.get('qty')}/{e.get('landed_per_unit')} is not the order's "
                                  f"{prate}/{ln.get('qty')}/{ln.get('landed_per_unit')} ({step})")
        vu = getattr(getattr(s.state.threads.get(e.get("thread_id")), "quote", None), "valid_until", None)
        if vu and str(vu)[:10] < str(s.state.today)[:10]:
            raise Violation("I9", f"accept {r['msg_id']} sent against a quote that was valid until {vu}, before today {s.state.today} ({step})")
        own = [c.get("value") for c in (b.get("claims") or []) if c.get("kind") == "own_offer"]
        if not own or any(abs(float(v) - float(prate)) > 0.011 for v in own):
            raise Violation("I1", f"accept says own_offer {own}, the order's rate is {prate} ({step})")
        cap = before.get("approving")
        if not cap:
            raise Violation("I2", f"an accept was sent in step {step} with no approval being applied")
        if cap["po_id"] != po["po_id"]:
            raise Violation("I2", f"approval of {cap['po_id']} released the accept of {po['po_id']} ({step})")
        if cap["stale"] or cap["problems"] or cap.get("drift"):
            raise Violation("I2", f"a stale approval released the accept: {(cap['stale'] or cap.get('drift')) and 'quote/order changed after the card'} "
                                  f"{cap['problems']} ({step})")
        if cap["sid"] in rig.dead or rig.cancelled:
            raise Violation("I2", f"accept sent to {cap['sid']} after the owner {'cancelled' if rig.cancelled else 'stopped them'} ({step})")
        cited = (ln.get("quote") or {}).get("quote_line_id")
        if cited is None:
            raise Violation("I1", f"order {po['po_id']} cites no quote line, yet its accept was sent ({step})")
        crow = s.store.db.execute("select body from quote_lines where run_id=? and quote_line_id=?", (s.run_id, cited)).fetchone() if cited else None
        crate = json.loads(crow[0]).get("rate") if crow else None
        # FA56: a repeat at the same rate keeps the order's cited line; the cited line must carry the rate at approval
        if cap["quote_rate"] is None or abs(float(cap["quote_rate"]) - float(prate)) > 0.011 \
                or (cited not in (None, cap["quote_line"]) and (crate is None or abs(float(crate) - float(prate)) > 0.011)):
            raise Violation("I1", f"order rate {prate} / cited line {(ln.get('quote') or {}).get('quote_line_id')} is not the supplier's "
                                  f"line at approval ({cap['quote_line']} at {cap['quote_rate']}) ({step})")
    # I5 / I6: blocked orders and shown cards
    cards = rig.events("approval_needed")
    blocked = {b["po_id"] for b in rig.events("decision") if b.get("action") == "po_blocked"}
    for c in cards:
        if (c.get("po") or {}).get("po_id") in blocked:
            raise Violation("I5", f"order {(c['po'])['po_id']} was blocked and still raised a card ({step})")
    # I6: a card is shown only when the order passes the session's own check, at the moment it is raised
    for c in cards:
        cid = (c.get("po") or {}).get("po_id")
        if not cid or cid in rig.checked_cards:
            continue
        rig.checked_cards.add(cid)
        po_open = s.po_open
        if po_open and po_open["po"].po_id == cid:
            rig.card_print[cid] = fingerprint(rig, po_open["po"].supplier_id)
        if po_open and po_open["po"].po_id == cid and po_open["po"].status == "awaiting_approval":
            pr = s._po_problems(po_open["po"])
            if pr:
                raise Violation("I6", f"order card {cid} was raised with problems: {pr} ({step})")


def liveness(rig: Rig) -> None:
    """I8: a deal waiting, nothing blocking it (no block, stop, cancel, no earlier rejection) and the owner not yet shown a card:
    forced ticks must put a card up. A session that never raises passes every other invariant."""
    s = rig.s
    if rig.cancelled or rig.sent_accepts or s.po_open or any(b.get("action") == "po_blocked" for b in rig.events("decision")):
        return
    if any(d.get("action") in ("po_rejected", "po_withdrawn", "po_superseded") for d in rig.events("decision")) or rig.dead:
        return
    ready = [t for t in s.state.threads.values() if t.status == "deal_ready" and t.thread_id in s.pending and not s.thread_blocked(t.thread_id)
             and getattr(t.quote, "rate", None) is not None]
    if not ready:
        return
    for _ in range(3):
        s._maybe_raise(force=True)
    COV["liveness_applicable"] = COV.get("liveness_applicable", 0) + 1
    if s.po_open is None and not any(b.get("action") == "po_blocked" for b in rig.events("decision")):
        raise Violation("I8", f"a deal is ready ({[t.supplier_id for t in ready]}), nothing blocks it, and three forced ticks raised no order card")


def fingerprint(rig: Rig, sid: str | None) -> tuple:
    """The records an order rests on, read independently of the session's own version hash."""
    s = rig.s
    th = next((x for x in s.state.threads.values() if x.supplier_id == sid), None)
    q = getattr(th, "quote", None)
    req = s.state.requirement
    return tuple(getattr(q, k, None) for k in ("rate", "qty", "credit_days", "advance_pct", "delivery_date", "freight", "freight_amount",
                                               "loading_amount", "gst_included")) + (req.qty, req.need_by)


def snapshot_for_approval(rig: Rig, po_id: str) -> dict:
    """What is true right before the owner's approval of `po_id` is applied."""
    s = rig.s
    po = s.po_open["po"] if s.po_open else None
    stale = bool(po is not None and s.po_open.get("version") and s.po_open["version"] != s._po_version(po))
    if po is None or po.po_id != po_id:
        return {"po_id": po_id, "stale": True, "problems": ["not the open order"], "sid": None, "quote_rate": None, "quote_line": None,
                "po_obj": None}
    th = next((t for t in s.state.threads.values() if t.supplier_id == po.supplier_id), None)
    q = th.quote if th is not None else None
    drift = po_id in rig.card_print and rig.card_print[po_id] != fingerprint(rig, po.supplier_id)
    return {"po_id": po_id, "stale": stale, "drift": drift, "problems": s._po_problems(po), "sid": po.supplier_id,
            "quote_rate": getattr(q, "rate", None), "quote_line": getattr(q, "quote_line_id", None), "po_obj": po}


EXTRA_OPS: dict = {}  # op name -> fn(rig, step, before): ops a later fuzz module adds (money_fuzz_stage)
EXTRA_CHECKS: list = []  # fn(rig, tag, before): invariants a later fuzz module adds, run after every step


def run_steps(root: Path, steps: list[dict], rig_cls: type | None = None, extra: dict | None = None) -> Violation | Exception | None:
    """Replay `steps` (each {'op', 'sid', 'rate', ...}) and return the first violation or crash; None when all hold."""
    rig = (rig_cls or Rig)(root, **({"extra": extra} if extra is not None else {}))
    before: dict = {}
    defer: str | None = None  # an owner approval written but not yet polled: the next step lands inside that window
    try:
        for i, st in enumerate(steps):
            before = {}
            deferred_now = False
            op, sid = st["op"], st.get("sid", "S10")
            tag = f"#{i} {op}"
            s = rig.s
            # FW40: after an accept went out every op may still arrive (a retract, a second supplier's deal, a limit change): the
            # session must not send a second accept for the need
            if sid in rig.dead and op in ("skew", "quote", "revise", "change_term", "retract", "two_lines", "accept", "late_quote"):
                continue  # a stopped supplier's later messages are not read; nothing to assert
            if op in ("quote", "revise", "late_quote"):
                rig.feed(sid, [rig.line(sid, st["rate"], credit_days=st.get("credit", 15))], f"{st['rate']:.0f} per tonne")
            elif op == "change_term":
                rig.feed(sid, [rig.line(sid, st["rate"], credit_days=st.get("credit", 30), advance_pct=st.get("adv", 25.0),
                                        delivery_date=st.get("date", "2026-12-17"), qty=st.get("qty", 2.0))], "terms changed")
            elif op in ("repeat_same", "repeat_changed"):
                th = s.state.threads.get(rig.tid(sid))
                q = getattr(th, "quote", None)
                po0 = s.po_open["po"] if s.po_open else None
                stale0 = bool(po0 is not None and s.po_open.get("version") != s._po_version(po0))  # already stale before this repeat
                if q is None or q.rate is None:
                    continue
                import dataclasses

                rig.n_msg += 1
                kw = {"quote_line_id": f"rep{rig.n_msg}-{sid}"}
                if op == "repeat_changed":
                    kind = st["k"] % 3
                    if kind == 0:
                        kw |= {"freight": "extra_fixed", "freight_amount": float(getattr(q, "freight_amount", None) or 0) + 1500.0}  # always a real change
                    elif kind == 1:
                        kw |= {"gst_included": not bool(q.gst_included)}
                    else:
                        kw |= {"credit_days": int(q.credit_days or 0) + 15}
                rig.feed(sid, [dataclasses.replace(q, **kw)], f"{q.rate:.0f} per tonne, same as before")
                po1 = s.po_open["po"] if s.po_open else None
                if po0 is not None and po0.status == "awaiting_approval" and po0.supplier_id == sid and not stale0:
                    still = po1 is not None and po1.po_id == po0.po_id and s.po_open["version"] == s._po_version(po1)
                    if op == "repeat_same" and not still:
                        raise Violation("R1", f"a same-rate repeat quote (a new line, nothing else changed) voided or staled order {po0.po_id} ({tag})")
                    if op == "repeat_changed" and still:
                        raise Violation("R2", f"a repeat at the same rate with changed {list(kw)[1:]} left order {po0.po_id} standing and approvable ({tag})")
            elif op == "retract":
                rig.feed(sid, [], "sorry, that rate is withdrawn, price will change", intent="refuse")
            elif op == "two_lines":
                rig.feed(sid, [rig.line(sid, st["rate"]), rig.line(sid, st["rate2"])], f"{st['rate']:.0f} or {st['rate2']:.0f} per tonne")
            elif op == "accept":
                rig.feed(sid, [], "ok done", intent="accept")
            elif op == "tick":
                for _ in range(st.get("n", 1)):
                    s._maybe_raise(force=bool(st.get("force", True)))
                    s._checkpoint()
            elif op in ("approve", "reject"):
                po = s.po_open["po"] if s.po_open else None
                if po is None:
                    continue
                if op == "approve":
                    before["approving"] = snapshot_for_approval(rig, po.po_id)
                rig.decide(po.po_id, "approve" if op == "approve" else "reject")
                s._poll_approval()
            elif op == "approve_old":
                olds = [p for p in rig.seen_pos if not s.po_open or p != s.po_open["po"].po_id]
                if not olds:
                    continue
                ref = olds[st.get("k", 0) % len(olds)]
                before["approving"] = snapshot_for_approval(rig, ref)
                rig.decide(ref, "approve")
                s._poll_approval()
                if _po(rig, ref) and _po(rig, ref).get("status") == "approved" and not s.po_open:
                    pass  # an old card's approval must never approve it
            elif op == "skew":  # the records disagree: the held accept names another price than the quote line it rests on
                pend = s.pending.get(rig.tid(sid))
                if pend is not None and getattr(pend, "claims", None):
                    pend.claims = [{**c, "value": float(c["value"]) + 700.0} if c.get("kind") == "own_offer" else c for c in pend.claims]
            elif op == "stop":
                rig.owner_action("stop_thread", sid)
                rig.dead.add(sid)
            elif op == "cancel":
                rig.owner_action("cancel")
                rig.cancelled = True
            elif op == "crash":
                rig.crash()
            elif op == "drift":  # a record the order rests on changes outside any supplier turn (restored memory, a late write)
                th = s.state.threads.get(rig.tid(sid))
                if th is not None and th.quote is not None:
                    th.quote.credit_days = (th.quote.credit_days or 0) + 15
            elif op == "approval_timeout":  # the owner never answers: the clock runs past approval_timeout_s
                if s.po_open:
                    s.po_open["t0"] -= float(s.settings["approval_timeout_s"]) + 5
                    s._poll_approval()
            elif op == "expired_quote":  # the supplier's quote carries a valid_until that is already past
                rig.feed(sid, [rig.line(sid, st["rate"], valid_until="2026-12-01")], f"{st['rate']:.0f} per tonne, valid till 1 Dec")
            elif op == "guard_down":
                s.upstream.degraded("guard_down", "timeout")
                rig.guard_open = True
                rig.guard_mark = max([e.get("_id", 0) for e in rig.events("message_out")], default=0)
            elif op == "guard_up":
                s.upstream.ok("guard")
                rig.guard_open = False
            elif op == "crash_raw":
                rig.crash(raw=True)
            elif op == "crash_mid_approval":
                rig.crash_mid_approval(before)
                if before.get("approving"):
                    defer = None  # this op polled the approval itself (a deferred one too): the snapshot above is the one to check
            elif op == "approve_defer":
                po = s.po_open["po"] if s.po_open else None
                if po is None:
                    continue
                rig.decide(po.po_id, "approve")
                defer, deferred_now = po.po_id, True
            elif op in EXTRA_OPS:
                EXTRA_OPS[op](rig, st, before)
            if defer and not deferred_now:
                before["approving"] = snapshot_for_approval(rig, defer)  # the poll happens now, after whatever the step did
                rig.s._poll_approval()
                defer = None
            for card in rig.events("approval_needed"):
                p = (card.get("po") or {}).get("po_id")
                if p and p not in rig.seen_pos:
                    rig.seen_pos.append(p)
            check(rig, before, tag)
            for fn in EXTRA_CHECKS:
                fn(rig, tag, before)
        liveness(rig)
        # I5 at the end: with nothing changing, re-raising a blocked order stops at two
        s = rig.s
        for _ in range(6):
            s._maybe_raise(force=True)
        # blocked events since the last change in the records are counted per tick burst
        first = len([b for b in rig.events("decision") if b.get("action") == "po_blocked"])
        for _ in range(6):
            s._maybe_raise(force=True)
        again = len([b for b in rig.events("decision") if b.get("action") == "po_blocked"])
        if again - first > 2:
            raise Violation("I5", f"a blocked order was raised {again - first} more times with the records unchanged (cap is 2)")
        check(rig, {}, "final")
        for fn in EXTRA_CHECKS:
            fn(rig, "final", {})
        end_loop(rig)  # last: the real loop ends the run and closes it, so nothing may use the old session after this
        return None
    except Violation as v:
        return v
    except Exception as exc:  # noqa: BLE001  # a crash in the session is a finding
        import traceback

        exc.tb = traceback.format_exc()[-900:]  # type: ignore[attr-defined]
        return exc
    finally:
        with contextlib.suppress(Exception):
            if not getattr(rig, "covered", False):
                _cover(rig)
            rig.s.store.close()
            rig.s.pool.shutdown(wait=False)
            rig.s.aux.shutdown(wait=False)


COV: dict[str, int] = {}


def end_loop(rig: Rig) -> None:
    """I7: a run whose order was blocked at raise must not end through the real loop with no order and no word to the owner."""
    s = rig.s
    evs = s.store.events_since(0)
    blocks = [e["id"] for e in evs if e["kind"] == "decision" and e["body"].get("action") == "po_blocked"]
    if not blocks or rig.sent_accepts or rig.cancelled or s.po_open or s.cancelled:
        return
    if any(e["kind"] == "approval_needed" and e["id"] > blocks[-1] for e in evs):
        return
    _cover(rig)  # the run is about to end and its store to close
    rig.covered = True
    s.settings["run_s"] = 4
    s.poll_s = 0.01
    s.t0 = time.time()
    s.store.set_session(status="running")
    s._loop()  # ends the run: the session closes its store (a finished run is terminal)
    run_id, dirp = s.run_id, s.dir
    from molbhav.store import Store

    st = Store(dirp / "run.db", run_id, live=True)
    evs = st.events_since(0)
    told = [e for e in evs if e["id"] > blocks[0] and e["kind"] in ("notice", "owner_question", "approval_needed")]
    open_orders = [p for p in (json.loads(st.load_state() and json.dumps(st.load_state())) or {}).get("pos", []) if p.get("status") == "awaiting_approval"]
    st.close()
    COV["i7_applicable"] = COV.get("i7_applicable", 0) + 1
    if not (told or open_orders):
        raise Violation("I7", "the session ended through its loop after a blocked order with no order and no notice to the owner")
    # a finished run is terminal, but an owner decision and a restore after the end must not crash or send anything
    sent_before = len(rig.sent_accepts)
    rig._open(first=False)
    rig.decide("run-po1", "approve")
    for pid in rig.seen_pos or []:
        rig.decide(pid, "approve")
    rig.s._poll_approval()
    rig.s._maybe_raise(force=True)
    rig.s._checkpoint()
    n = len([r for r in rig.s.store.messages_in_order() if r["direction"] == "out" and r["body"].get("purpose") == "accept"])
    if n > sent_before:
        raise Violation("I2", "an owner approval after the run had ended released an accept")


def blocked_loop(root: Path, two: bool) -> dict:
    """S10's records disagree (its held accept names a price 700 above its quote line) so its order is blocked at raise; with `two`, S01 has a
    clean deal. The real loop runs. Returns what was raised, blocked and told to the owner, and how the run ended."""
    from molbhav.store import Store

    rig = Rig(root)
    for sid, rate in (("S10", 52000.0), ("S01", 53000.0))[: 2 if two else 1]:
        rig.feed(sid, [rig.line(sid, rate)], f"{rate:.0f} per tonne")
        rig.feed(sid, [], "ok done", intent="accept")
    s = rig.s
    pend = s.pending[rig.tid("S10")]
    pend.claims = [{**c, "value": float(c["value"]) + 700.0} if c.get("kind") == "own_offer" else c for c in pend.claims]
    for t in s.state.threads:  # they have answered
        s.last_out[t], s.last_in[t] = time.time() - 5, time.time()
    s.settings["run_s"], s.poll_s, s.t0 = 4, 0.01, time.time()
    s.store.set_session(status="running")
    res = s._loop()
    st = Store(s.dir / "run.db", s.run_id, live=True)
    ev = st.events_since(0)
    out = {"result": res, "blocked": [e["body"].get("po_id") for e in ev if e["kind"] == "decision" and e["body"].get("action") == "po_blocked"],
           "cards": [e["body"]["po"]["supplier_id"] for e in ev if e["kind"] == "approval_needed"],
           "notices": [e["body"].get("code") for e in ev if e["kind"] == "notice"], "session": (st.session() or {}).get("status")}
    st.close()
    return out


def _cover(rig: Rig) -> None:
    """What the seeds reached, so a green run says what it exercised."""
    s = rig.s
    notes = [e["body"].get("code") for e in s.store.events_since(0) if e["kind"] == "notice"]
    dec = [e["body"].get("action") for e in s.store.events_since(0) if e["kind"] == "decision"]
    for k, n in {"seeds": 1, "cards_raised": len(rig.events("approval_needed")), "accepts_sent": len(rig.sent_accepts),
                 "po_blocked": dec.count("po_blocked"), "po_superseded": dec.count("po_superseded"),
                 "po_withdrawn": dec.count("po_withdrawn"), "approval_voided": notes.count("approval_voided"),
                 "po_unverifiable": notes.count("po_unverifiable"), "restores": rig.crashes}.items():
        COV[k] = COV.get(k, 0) + n


def make_steps(seed: int, n: int | None = None) -> list[dict]:
    rnd = random.Random(seed)
    steps = []
    if rnd.random() < 0.7:  # most seeds start with a deal waiting (and often approved), so later steps act on a standing order
        base0 = rnd.choice([47000.0, 49000.0, 51000.0, 52000.0, 55000.0])
        pre = {"sid": "S10", "rate": base0, "rate2": base0 + 1500.0, "credit": 15, "adv": 0.0, "date": "2026-12-17", "qty": 2.0, "n": 1,
               "force": True, "k": 0}
        steps += [{**pre, "op": "quote"}, {**pre, "op": "accept"}, {**pre, "op": "tick"}]
        if rnd.random() < 0.4:
            steps.append({**pre, "op": "approve"})
    for _ in range(n or rnd.randint(6, 20)):
        op = rnd.choice(STEPS)
        sid = rnd.choice(SUPPLIERS if rnd.random() < 0.35 else SUPPLIERS[:1])
        base = rnd.choice([47000.0, 49000.0, 51000.0, 52000.0, 55000.0, 58000.0, 60000.0])
        steps.append({"op": op, "sid": sid, "rate": base + rnd.choice([0, 0, 250, -500, 1000]), "rate2": base + rnd.choice([500, -1500]),
                      "credit": rnd.choice([0, 15, 30, 45]), "adv": rnd.choice([0.0, 25.0, 50.0]),
                      "date": rnd.choice(["2026-12-16", "2026-12-17", "2026-12-19"]), "qty": rnd.choice([2.0, 2.0, 1.5, 3.0]),
                      "n": rnd.choice([1, 1, 3]), "force": rnd.random() < 0.7, "k": rnd.randint(0, 3)})
    return steps


def one(seed: int, tmp: Path, steps: list[dict] | None = None):
    d = tmp / f"s{seed}-{random.random():.6f}"
    d.mkdir(parents=True)
    try:
        return run_steps(d, steps if steps is not None else make_steps(seed))
    finally:
        shutil.rmtree(d, ignore_errors=True)


def _op_of(v) -> str | None:
    m = re.search(r"\(#\d+ (\w+)\)", str(v))
    return m.group(1) if m else None


def same_failure(a, b) -> bool:
    """The shrunk run must fail the same invariant at the same kind of op, so a smaller repro is not a different bug."""
    return b is not None and type(a) is type(b) and getattr(a, "inv", None) == getattr(b, "inv", None) and _op_of(a) == _op_of(b)


def shrink(seed: int, tmp: Path, steps: list[dict], fail) -> list[dict]:
    """Delta-debug: drop steps (chunks, then one at a time) while the same invariant still fails."""
    cur = steps
    chunk = max(1, len(cur) // 2)
    while chunk >= 1:
        i = 0
        while i < len(cur):
            trial = cur[:i] + cur[i + chunk:]
            r = one(seed, tmp, trial) if trial else None
            if trial and same_failure(fail, r):
                cur = trial
            else:
                i += chunk
        chunk //= 2
    return cur


def describe(st: dict) -> str:
    op, sid = st["op"], st["sid"]
    if op in ("quote", "revise", "late_quote"):
        return f"{sid} quotes {st['rate']:.0f}/t, credit {st['credit']}"
    if op == "change_term":
        return f"{sid} re-quotes {st['rate']:.0f}/t, credit {st['credit']}, advance {st['adv']}%, delivery {st['date']}, qty {st['qty']}"
    if op == "two_lines":
        return f"{sid} sends two lines in one message: {st['rate']:.0f} and {st['rate2']:.0f}"
    if op == "retract":
        return f"{sid} retracts the rate"
    if op == "approve_defer":
        return "owner approves the open order card; the session polls it only after the next step"
    if op == "approval_timeout":
        return "the owner does not answer: approval_timeout_s passes"
    if op == "expired_quote":
        return f"{sid} quotes {st['rate']:.0f}/t with valid_until 2026-12-01 (past)"
    if op == "drift":
        return f"{sid}'s quote record changes (credit +15 days) outside a supplier turn"
    if op == "guard_down":
        return "the guard model stops answering (a guard episode opens)"
    if op == "guard_up":
        return "the guard model answers again"
    if op == "crash_raw":
        return "crash and restore with no checkpoint"
    if op == "crash_mid_approval":
        return "owner approves; the process dies inside the approval (accept sent, order document not written, no checkpoint)"
    if op == "repeat_same":
        return f"{sid} repeats the same rate as a new line"
    if op == "repeat_changed":
        return f"{sid} repeats the same rate with changed {['freight', 'GST', 'credit'][st['k'] % 3]}"
    if op == "accept":
        return f"{sid} accepts our counter"
    if op == "tick":
        return f"idle tick x{st['n']} (force={st['force']})"
    if op in ("approve", "reject"):
        return f"owner {op}s the open order card"
    if op == "approve_old":
        return f"owner approves an OLD card (#{st['k']})"
    if op == "skew":
        return f"records disagree: {sid}'s held accept names a price 700 above its quote line"
    if op == "stop":
        return f"owner stops {sid}"
    if op == "cancel":
        return "owner cancels the request"
    return "crash and restore"


def main(argv: list[str] | None = None) -> int:
    ap = argparse.ArgumentParser()
    ap.add_argument("--seeds", type=int, default=200)
    ap.add_argument("--from-seed", type=int, default=0)
    ap.add_argument("--seed", type=int, default=None)
    ap.add_argument("--shrink", action="store_true")
    ap.add_argument("--out", type=Path, default=None)
    a = ap.parse_args(argv)
    tmp = Path(tempfile.mkdtemp(prefix="moneyfuzz-"))
    seeds = [a.seed] if a.seed is not None else list(range(a.from_seed, a.from_seed + a.seeds))
    rows, t0 = [], time.time()
    for sd in seeds:
        steps = make_steps(sd)
        f = one(sd, tmp, steps)
        if f is None:
            continue
        row = {"seed": sd, "inv": getattr(f, "inv", "crash"), "detail": str(f)[:300], "n_steps": len(steps)}
        if getattr(f, "tb", None):
            row["trace"] = f.tb
        if a.shrink or a.seed is None:
            small = shrink(sd, tmp, steps, f)
            row["repro"] = [describe(s) for s in small]
            row["repro_steps"] = small
        rows.append(row)
        print(f"seed {sd}: {row['inv']} {row['detail'][:110]}", flush=True)
    shutil.rmtree(tmp, ignore_errors=True)
    kinds: dict[str, int] = {}
    for r in rows:
        kinds[r["inv"]] = kinds.get(r["inv"], 0) + 1
    import subprocess

    def _git(*c):
        return subprocess.run(["git", *c], check=False, capture_output=True, text=True).stdout.strip()

    rep = {"head": _git("rev-parse", "--short", "HEAD"), "dirty_session_py": bool(_git("status", "--porcelain", "src/molbhav/agent/live/session.py")),
           "seeds": len(seeds), "failed": len(rows), "coverage": COV, "by_invariant": kinds, "seconds": round(time.time() - t0, 1), "failures": rows}
    print(json.dumps({k: v for k, v in rep.items() if k != "failures"}))
    if a.out:
        a.out.mkdir(parents=True, exist_ok=True)
        (a.out / "report.json").write_text(json.dumps(rep, indent=1, default=str))
    return 1 if rows else 0


if __name__ == "__main__":
    sys.exit(main())
