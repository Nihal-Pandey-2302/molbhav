"""FW41: the money fuzz extended to this week's agent behaviour: the stage timebox, an impossible-unit rate, and item pinning.
Stub engine over the real LiveSession, the same rig and the same base ops as `money_fuzz` (crash/restore, owner approvals, ...).

New ops: `timebox_fire` (the round's deadline passes: the session's own `_timebox` runs, as `_loop` calls it), `kg_quote` (a rate
written per kg for a per-tonne item), `unit_yes` / `unit_retype` (the supplier settles the unit question), `pin_quote` (a rate line
whose item words name a size or grade, or none, with no catalogue match yet).

Each seed picks the timebox settings (stage_timebox_s, stage_quiet_s; off for a third of the seeds).

Invariants after every step:
  TB1  once the timebox has fired no supplier message goes out except one closing line per open thread (the fixed `timebox-` line)
       and an accept the owner approved (the base I1/I2 still apply to that accept).
  TB2  after the deadline no accept leaves for an order whose landed price, recomputed here from the quote, is above the walk-away.
  TB3  every order card raised after the deadline is for an offer whose landed price (recomputed here) is <= the walk-away.
  TB4  `timebox_no_offer` is told exactly when the timebox found no offer: a no-offer result with no notice, a notice with a card, and a
       clean run with an eligible offer that ends with no card are all violations.
  U1   a rate written in an impossible unit is not used until it is confirmed (a yes, or the same figure in the item unit, or another
       rate): it is on no quote, order line, landed price, counter or accept meanwhile.
  P1   a line naming a size or grade the order does not name ("20 mm", "Fe550D", "4 m") never carries the order's SKU.

    uv run python -m molbhav.sim.money_fuzz_stage --seeds 2000 --out world/results/fw41-<date>
"""

from __future__ import annotations

import argparse
import copy
import dataclasses
import json
import random
import re
import shutil
import sys
import tempfile
import time
from pathlib import Path

from molbhav.ledger import (
    landed_cost as REAL_LANDED,  # bound before any test patches the module attribute
)
from molbhav.sim import money_fuzz as mf
from molbhav.sim.money_fuzz import Rig, Violation

COV: dict[str, int] = {}

# raw item words as a supplier writes them. FOREIGN name a size or grade the order (12 mm Fe500D) does not; the stub matcher
# knows only aliases, none of which these contain, so only the session's own pinning decides.
FOREIGN = ("20mm saria best rate", "16 mm TMT bar", "10mm rod rate", "Fe550D bars", "Fe 600 saria", "4m length rod", "25 mm Fe500D bar",
           "8 mm Fe415 coil", "20 MM 58000 per tonne", "Fe550D 12mm")
OURS = ("best rate", "12mm", "rate per tonne ji", "final price only", "12mm Fe500D")
KG_RATES = (53711.0, 54927.0, 56503.0, 58219.0, 49873.0)  # unlike any rate the base ops quote


class SRig(Rig):
    def __init__(self, root: Path, extra: dict | None = None, **kw):
        super().__init__(root, extra=extra, **kw)
        # a restart re-reads the supplier's message: the intake hands out a fresh copy each time (the session edits a line in place,
        # and a shared object would carry that edit into the replay: a rig artefact, not what a real re-read does)
        self.intake.extract = lambda m: [copy.deepcopy(x) for x in self.registry.get(m.msg_id, ([], None))[0]]  # type: ignore[method-assign]
        self.walk0 = float(self.s.plan.world.limits(self.sku).walk_away)
        self.tb = float((extra or {}).get("settings", {}).get("stage_timebox_s") or 0)
        self.fired = False
        self.out_mark = 0  # outbound messages before the deadline
        self.card_mark = 0  # approval_needed events before the deadline
        self.fire_result: bool | None = None
        self.fire_cards = 0
        self.exempt: set[str] = set()
        self.fire_status: dict[str, str] = {}
        self.fire_crashes = 0
        self.eligible = False
        self.clean = False
        self.unit_open: dict[str, float] = {}  # supplier -> a per-kg figure still unconfirmed
        self.unit_confirmed: dict[str, set[float]] = {}  # supplier -> figures they already confirmed as per tonne (the quote stands)

    # the oracle for "confirmed": read from the message itself, before the session sees it
    def feed(self, sid: str, lines: list, text: str, intent: str = "quote") -> None:
        if sid in self.unit_open:
            x = self.unit_open[sid]
            rated = [ln for ln in lines if getattr(ln, "rate", None) is not None]
            other = any(abs(float(ln.rate) - x) > 0.5 for ln in rated)  # another rate: read as usual, nothing confirmed
            said_tonne = any(abs(float(ln.rate) - x) <= 0.5 and ln.rate_unit == "tonne" for ln in rated)
            said_yes = not rated and re.match(r"\W*(yes|yeah|ok|okay|correct|right|sahi|theek|thik|haan|han|ha|hanji|ji\s*haan|हाँ|हां|हो)\b",
                                              text.strip().lower())
            if other or said_tonne or said_yes:
                del self.unit_open[sid]
                if (said_tonne or said_yes) and not other:
                    self.unit_confirmed.setdefault(sid, set()).add(x)
        super().feed(sid, lines, text, intent)


def _walk(rig: Rig) -> float:
    return rig.walk0  # the owner's limit as the request set it (this module never changes it), not what the session holds now


def _landed_of(rig: Rig, th) -> float | None:
    """The landed price per unit of a thread's current quote, from the ledger directly (never the session's own number)."""
    if th is None or th.quote is None or getattr(th.quote, "rate", None) is None or th.quote.sku != rig.sku:
        return None  # no quote, or one not matched to the order's item: no offer
    w = rig.s.plan.world
    lc = REAL_LANDED(th.quote, w.buyer, w.catalogue[rig.sku], rig.s.state.today)
    return float(lc.total) if lc.complete else None


# ---- ops
def op_timebox_fire(rig: SRig, st: dict, before: dict) -> None:
    s = rig.s
    if not rig.tb or rig.fired or s.timeboxed or rig.cancelled:
        return
    walk = _walk(rig)
    ok = [t for t in s.state.threads.values()
          if t.thread_id in s.last_out and t.status not in mf_terminal() and t.quote is not None and not t.unread_price
          and not t.rate_unconfirmed and not t.lower_bound and t.supplier_id not in rig.dead
          and not (getattr(t.quote, "valid_until", None) and str(t.quote.valid_until)[:10] < str(s.state.today)[:10])  # an expired quote is no offer
          and not (getattr(t.quote, "delivery_date", None) and str(t.quote.delivery_date)[:10] < str(s.state.today)[:10])  # a past delivery date is held for the owner
          and (_landed_of(rig, t) is not None and _landed_of(rig, t) <= walk)]
    evs = rig.s.store.events_since(0)
    bad_dec = [e for e in evs if e["kind"] == "decision" and e["body"].get("action") in ("po_blocked", "po_rejected", "po_withdrawn", "po_superseded")]
    blocked = [e for e in evs if e["kind"] == "blocked"]  # a message the claim check or guard stopped: fail-closed, no card is promised
    rig.clean = not (bad_dec or blocked or rig.dead or s.hold_questions or s.po_open or rig.sent_accepts)
    rig.eligible = bool(ok)
    rig.out_mark = len([r for r in s.store.messages_in_order() if r["direction"] == "out"])
    rig.card_mark = len(rig.events("approval_needed"))
    s.stage_anchor = time.time() - rig.tb - 1.0  # the deadline has passed
    rig.fired = True
    rig.fire_status = {t.thread_id: ("closed" if t.thread_id in s.last_out and t.status not in mf_terminal() else
                                     f"not_closed:{t.status}" if t.thread_id in s.last_out else "not_closed:never_written")
                       for t in s.state.threads.values()}
    rig.fire_crashes = rig.crashes
    rig.fire_result = s._timebox(rig.tb)
    rig.fire_cards = len(rig.events("approval_needed")) - rig.card_mark


def mf_terminal() -> tuple:
    from molbhav.agent.live.session import TERMINAL

    return tuple(TERMINAL)


def op_kg_quote(rig: SRig, st: dict, before: dict) -> None:
    sid = st["sid"]
    x = KG_RATES[st["k"] % len(KG_RATES)]
    ln = dataclasses.replace(rig.line(sid, x), rate_unit="kg")
    rig.feed(sid, [ln], f"{x:.0f} per kg")
    if sid not in rig.dead and not rig.cancelled and rig.tid(sid) not in rig.s.timebox_closed:
        rig.unit_open[sid] = x


def op_unit_yes(rig: SRig, st: dict, before: dict) -> None:
    rig.feed(st["sid"], [], "haan ji", intent="other")


def op_unit_retype(rig: SRig, st: dict, before: dict) -> None:
    x = rig.unit_open.get(st["sid"])
    if x is not None:
        rig.feed(st["sid"], [rig.line(st["sid"], x)], f"{x:.0f} per tonne")


def op_pin_quote(rig: SRig, st: dict, before: dict) -> None:
    sid = st["sid"]
    raw = FOREIGN[st["k"] % len(FOREIGN)] if st["k"] % 3 else OURS[st["k"] % len(OURS)]
    ln = dataclasses.replace(rig.line(sid, st["rate"]), sku=None, raw_item=raw)
    rig.feed(sid, [ln], f"{raw} {st['rate']:.0f} per tonne")


def op_high_quote(rig: SRig, st: dict, before: dict) -> None:
    """A rate whose landed price is over the walk-away (61,000+ per tonne, GST extra): the deadline must never raise it."""
    r = 61000.0 + 500.0 * (st["k"] % 8)
    rig.feed(st["sid"], [rig.line(st["sid"], r)], f"{r:.0f} per tonne")


def op_cap_thread(rig: SRig, st: dict, before: dict) -> None:
    """The supplier's thread reaches the per-thread message cap (the session's own `limit`): the agent stops talking on it, but an order
    card that rests on it must still be voided, or refused at approval, if the supplier then changes terms."""
    rig.s.limit("max_messages_thread", rig.tid(st["sid"]), "8 messages sent in this thread: it stops here")


mf.EXTRA_OPS.update({"cap_thread": op_cap_thread, "high_quote": op_high_quote, "timebox_fire": op_timebox_fire, "kg_quote": op_kg_quote, "unit_yes": op_unit_yes,
                     "unit_retype": op_unit_retype, "pin_quote": op_pin_quote})

SIZE = re.compile(r"(\d+(?:\.\d+)?)\s*(mm|m|cm|ft|inch)\b", re.IGNORECASE)
GRADE = re.compile(r"fe\s*(\d{3})\s*(d?)", re.IGNORECASE)


def _named(text: str) -> set[str]:
    t = str(text or "")
    return {f"{n}{u.lower()}" for n, u in SIZE.findall(t)} | {f"fe{n}{d.lower()}" for n, d in GRADE.findall(t)}


# ---- invariants
def check_stage(rig: Rig, tag: str, before: dict) -> None:
    if not isinstance(rig, SRig):
        return
    s = rig.s
    walk = _walk(rig)
    item = s.plan.world.catalogue[rig.sku]
    ours = _named(" ".join([item.name, item.sku, item.grade or "", *item.aliases]))
    # P1: a line naming a size or grade the order does not name never carries the order's sku
    for qid, body in s.store.db.execute("select quote_line_id, body from quote_lines where run_id=?", (s.run_id,)).fetchall():
        b = json.loads(body)
        foreign = _named(b.get("raw_item")) - ours
        if foreign and b.get("sku") == rig.sku:
            raise Violation("P1", f"line {qid} {b.get('raw_item')!r} names {sorted(foreign)} yet carries the order's sku ({tag})")
    # U1
    pos = (s.state.pos or [])
    for sid, x in rig.unit_open.items():
        if x in rig.unit_confirmed.get(sid, ()):
            continue  # the supplier already confirmed this very figure as per tonne: that quote stands
        th = s.state.threads.get(rig.tid(sid))
        q = getattr(th, "quote", None)
        if q is not None and q.rate is not None and abs(float(q.rate) - x) <= 0.5:
            raise Violation("U1r" if rig.crashes else "U1", f"{sid}'s unconfirmed per-kg rate {x:g} is on its quote ({tag})")
        for p in pos:
            for ln in p.get("lines") or []:
                r = ln.get("supplier_rate", ln.get("rate"))
                if r is not None and (abs(float(r) - x) <= 0.5 or abs(float(r) - x * 1000) <= 0.5):
                    raise Violation("U1r" if rig.crashes else "U1", f"order {p.get('po_id')} carries the unconfirmed rate {x:g} ({tag})")
        for r in s.store.messages_in_order():
            if r["direction"] != "out" or r["thread_id"] != rig.tid(sid):
                continue
            b = r["body"]
            if b.get("purpose") in ("counter", "accept") and (
                    any(c.get("kind") in ("own_offer", "competing_price") and abs(float(c.get("value") or 0) - x) <= 0.5
                        for c in b.get("claims") or []) or f"{x:,.0f}" in str(b.get("text", "")) or f"{x:.0f}" in str(b.get("text", ""))):
                raise Violation("U1r" if rig.crashes else "U1", f"a {b.get('purpose')} to {sid} uses the unconfirmed rate {x:g} ({tag})")
    if not rig.fired:
        return
    # TB1
    allouts = [r for r in s.store.messages_in_order() if r["direction"] == "out"]
    if tag.split()[-1] in ("cancel", "stop"):  # the owner's own action (a cancel notice) is not the agent talking on its own
        rig.exempt |= {r["msg_id"] for r in allouts}
    outs = [r for r in allouts[rig.out_mark:] if r["msg_id"] not in rig.exempt]
    seen: dict[str, int] = {}
    for r in outs:
        if "-timebox-" in r["msg_id"]:
            seen[r["thread_id"]] = seen.get(r["thread_id"], 0) + 1
            if seen[r["thread_id"]] > 1:
                raise Violation("TB1", f"thread {r['thread_id']} got more than one timebox closing line ({tag})")
        elif r["body"].get("purpose") != "accept":
            if rig.crashes > rig.fire_crashes:
                inv, why = "TB1r", "after a restart (the timebox state is not saved)"
            elif rig.fire_status.get(r["thread_id"], "").startswith("not_closed"):
                inv, why = "TB1d", "thread not closed at the deadline, " + rig.fire_status[r["thread_id"]].replace("not_closed:", "status ")
            else:
                inv, why = "TB1", "thread was closed"
            raise Violation(inv, f"after the deadline a {r['body'].get('purpose')!r} message went to {r['thread_id']} [{why}] ({tag})")
    # TB2: an accept after the deadline must be for an in-limit offer (recomputed here)
    for r in outs:
        if r["body"].get("purpose") == "accept":
            th = s.state.threads.get(r["thread_id"])
            lc = _landed_of(rig, th)
            if lc is not None and lc > walk + 0.011:
                raise Violation("TB2", f"an accept left after the deadline for landed {lc:,.2f} > walk-away {walk:,.2f} ({tag})")
    # TB3
    for c in rig.events("approval_needed")[rig.card_mark:]:
        sid = (c.get("po") or {}).get("supplier_id")
        th = next((t for t in s.state.threads.values() if t.supplier_id == sid), None)
        lc = _landed_of(rig, th)
        pl = ((c.get("po") or {}).get("lines") or [{}])[0].get("landed_per_unit")
        if (lc is not None and lc > walk + 0.011) or (pl is not None and float(pl) > walk + 0.011):
            raise Violation("TB3", f"after the deadline an order card was raised for landed {pl} / {lc} > walk-away {walk:,.2f} ({tag})")
    # TB4
    notice = [e for e in s.store.events_since(0) if e["kind"] == "notice" and e["body"].get("code") in ("timebox_no_offer", "timebox_unverified")]  # unverified: found, the claim check could not verify
    new_cards = rig.events("approval_needed")[rig.card_mark:]
    if rig.fire_result is False and not notice:
        raise Violation("TB4", f"the timebox found no offer and the owner was not told (no timebox_no_offer) ({tag})")
    if notice and new_cards:
        raise Violation("TB4", f"timebox_no_offer was told, yet an order card was raised after the deadline ({tag})")
    if tag == "final":
        check_fire_result(rig)


def check_fire_result(rig: SRig) -> None:
    """At the end: a clean run whose deadline found an eligible offer must have raised a card, and a no-offer finding must stand."""
    if not isinstance(rig, SRig) or not rig.fired:
        return
    COV["fired"] = COV.get("fired", 0) + 1
    if rig.fire_result is False:
        COV["tb_no_offer"] = COV.get("tb_no_offer", 0) + 1
    if rig.fire_result is True:
        COV["tb_offer"] = COV.get("tb_offer", 0) + 1
    if rig.eligible:
        COV["tb_eligible"] = COV.get("tb_eligible", 0) + 1
    stopped = any(e["kind"] == "blocked" or e["body"].get("code") == "timebox_unverified" for e in rig.s.store.events_since(0))  # the accept was stopped by the claim check: told as could-not-verify
    if rig.clean and rig.eligible and not rig.fire_cards and not stopped:
        raise Violation("TB4", "the deadline found an eligible in-limit offer in a clean run, yet no order card was raised and the owner was told none")


mf.EXTRA_CHECKS.append(check_stage)

OPS_NEW = ("timebox_fire", "timebox_fire", "kg_quote", "kg_quote", "unit_yes", "unit_retype", "pin_quote", "pin_quote", "pin_quote",
           "high_quote", "high_quote", "cap_thread", "cap_thread")


def config(seed: int) -> dict:
    rnd = random.Random(seed * 7919 + 13)
    tb = rnd.choice([0, 20, 40, 60, 120, 150, 300])
    extra = {"settings": {**mf.REQ["settings"]}}
    if tb:
        extra["settings"].update({"stage_timebox_s": tb, "stage_quiet_s": rnd.choice([5, 15, 45, 90])})
    return extra


def make_steps(seed: int) -> list[dict]:
    rnd = random.Random(seed ^ 0x5EED)
    steps = mf.make_steps(seed)
    for _ in range(rnd.randint(2, 7)):
        op = rnd.choice(OPS_NEW)
        sid = rnd.choice(mf.SUPPLIERS if rnd.random() < 0.35 else mf.SUPPLIERS[:1])
        base = rnd.choice([47000.0, 49000.0, 51000.0, 52000.0, 55000.0, 58000.0])
        steps.insert(rnd.randint(0, len(steps)), {"op": op, "sid": sid, "rate": base, "rate2": base + 500.0, "credit": 15, "adv": 0.0,
                                                 "date": "2026-12-17", "qty": 2.0, "n": 1, "force": True, "k": rnd.randint(0, 9)})
    return steps


def one(seed: int, tmp: Path, steps: list[dict] | None = None):
    d = tmp / f"s{seed}-{random.random():.6f}"
    d.mkdir(parents=True)
    try:
        return mf.run_steps(d, steps if steps is not None else make_steps(seed), rig_cls=SRig, extra=config(seed))
    finally:
        shutil.rmtree(d, ignore_errors=True)


def main(argv: list[str] | None = None) -> int:
    ap = argparse.ArgumentParser()
    ap.add_argument("--seeds", type=int, default=200)
    ap.add_argument("--from-seed", type=int, default=0)
    ap.add_argument("--seed", type=int, default=None)
    ap.add_argument("--out", type=Path, default=None)
    a = ap.parse_args(argv)
    tmp = Path(tempfile.mkdtemp(prefix="moneyfuzz-stage-"))
    seeds = [a.seed] if a.seed is not None else list(range(a.from_seed, a.from_seed + a.seeds))
    rows, t0 = [], time.time()
    for sd in seeds:
        steps = make_steps(sd)
        f = one(sd, tmp, steps)
        if f is None:
            continue
        row = {"seed": sd, "inv": getattr(f, "inv", "crash"), "detail": str(f)[:300], "n_steps": len(steps), "config": config(sd)["settings"]}
        if getattr(f, "tb", None):
            row["trace"] = f.tb
        row["repro_steps"] = shrink(sd, tmp, steps, f)
        row["repro"] = [mf.describe(s) if s["op"] in _BASE else f"{s['op']} {s['sid']} k={s['k']} rate={s['rate']:.0f}" for s in row["repro_steps"]]
        rows.append(row)
        print(f"seed {sd}: {row['inv']} {row['detail'][:110]}", flush=True)
    shutil.rmtree(tmp, ignore_errors=True)
    kinds: dict[str, int] = {}
    for r in rows:
        kinds[r["inv"]] = kinds.get(r["inv"], 0) + 1
    import subprocess

    def _git(*c):
        return subprocess.run(["git", *c], check=False, capture_output=True, text=True).stdout.strip()

    rep = {"head": _git("rev-parse", "--short", "HEAD"), "seeds": len(seeds), "failed": len(rows), "coverage": {**mf.COV, **COV},
           "by_invariant": kinds, "seconds": round(time.time() - t0, 1), "failures": rows}
    print(json.dumps({k: v for k, v in rep.items() if k != "failures"}))
    if a.out:
        a.out.mkdir(parents=True, exist_ok=True)
        (a.out / "report.json").write_text(json.dumps(rep, indent=1, default=str))
    return 1 if rows else 0


_BASE = set(mf.STEPS) | {"quote"}


def shrink(seed: int, tmp: Path, steps: list[dict], fail) -> list[dict]:
    cur = steps
    chunk = max(1, len(cur) // 2)
    while chunk >= 1:
        i = 0
        while i < len(cur):
            trial = cur[:i] + cur[i + chunk:]
            r = one(seed, tmp, trial) if trial else None
            if trial and mf.same_failure(fail, r):
                cur = trial
            else:
                i += chunk
        chunk //= 2
    return cur


if __name__ == "__main__":
    sys.exit(main())
