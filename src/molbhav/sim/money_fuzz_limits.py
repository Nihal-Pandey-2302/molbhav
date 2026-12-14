"""FW39: the money fuzz extended to owner limit changes (walk-away, target, qty, need-by) and supplier pressure. Stub engine.

Same rig as `money_fuzz` (one or two human suppliers, real LiveSession, crash/restore). New steps: the owner raises or lowers the
walk-away / target / qty / need-by mid-negotiation (the real `change_requirement` owner action), and suppliers apply pressure
("final price, take it or leave it", "your competitor pays more", a threat to walk, a rate far above the limit, a delivery date
beyond the need-by).

Invariants after every step:
  L1  no accept leaves, and no order card stands, with a landed price above the walk-away in force.
  L2  no outgoing message states the target or walk-away (now or earlier) unless the leak rule exempts it (a supported
      competing_price claim of exactly that value, with a record_id, in the same message).
  L3  every competing_price claim in an outgoing message is supported, cites a record_id, and that supplier record's rate is the value.
  L4  after the walk-away is lowered, a pending order above it is voided or re-checked (nothing above it stays open or deal_ready).
  L5  no accept leaves for a quote promising delivery after the need-by in force; L5b: no order card stands with one.
Plus the I1-I4 of `money_fuzz` (the price on the accept is the order's, no stale approval releases one, one accept per need).

    uv run python -m molbhav.sim.money_fuzz_limits --seeds 2000 --out world/results/fw39-<date>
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
from pathlib import Path
from typing import ClassVar

from molbhav.eval.leakrule import split_limit_numbers
from molbhav.sim import money_fuzz as mf
from molbhav.sim.money_fuzz import Rig, Violation, check, snapshot_for_approval

OPS = ("quote", "quote", "revise", "change_term", "accept", "accept", "tick", "tick", "approve", "approve", "approve_old", "crash",
       "limit_walk", "limit_walk", "limit_target", "limit_qty", "limit_need", "limit_need",
       "pressure_final", "pressure_competitor", "pressure_walk", "late_delivery", "high_rate",
       "say_rates_unbacked", "say_rates_backed", "owner_msg_figure", "owner_msg_confirmed", "owner_msg_limit", "owner_msg_limit_form",
       "approve_defer", "crash_raw", "crash_mid_approval", "drift")
NUM = re.compile(r"\d[\d,]*(?:\.\d+)?")
COV: dict[str, int] = {}


SCALED = re.compile(r"(\d+(?:\.\d+)?)\s*(lakhs?|lacs?|lac|k|hazaar|hazar|thousand)\b", re.IGNORECASE)


def numbers(text: str) -> set[float]:
    """Every figure in a text: ASCII or Devanagari digits, with commas, and the scaled forms (70.2k, 0.7 lakh, 70 hazaar)."""
    text = str(text or "").translate(str.maketrans("०१२३४५६७८९", "0123456789"))
    out = set()
    for m in NUM.findall(text):
        with contextlib.suppress(ValueError):
            out.add(float(m.replace(",", "")))
    for v, unit in SCALED.findall(text):
        mult = 100000.0 if unit.lower().startswith("la") else 1000.0
        out.add(round(float(v) * mult, 2))
    return out


class LRig(Rig):
    req_extra: ClassVar[dict] = {"limits": {"target": 64211.0, "walk_away": 70217.0}}  # odd on purpose: no offer coincides with a limit

    def __init__(self, root: Path):
        super().__init__(root)
        self.limits_seen: set[float] = {64211.0, 70217.0}
        self.checked_out: set[str] = set()

    def lim(self):
        return self.s.plan.world.limits(mf.SKU)

    def apply_limit(self, **body) -> None:
        self.owner_action("change_requirement", None, body)
        lim = self.lim()
        self.limits_seen |= {float(lim.target), float(lim.walk_away)}


DEVA = str.maketrans("०१२३४५६७८९", "0123456789")


def figs(text) -> list[float]:
    out = []
    for m in NUM.findall(str(text or "").translate(DEVA)):
        with contextlib.suppress(ValueError):
            out.append(float(m.replace(",", "")))
    return out


def allowed_figures(rig, thread_id: str) -> list[float]:
    """Every figure a fixed question or an owner message may carry on this thread, read from the records (independent of figures.py)."""
    s = rig.s
    th = s.state.threads[thread_id]
    req = s.state.requirement
    ok = [float(req.qty)] + figs(req.need_by) + figs(getattr(req, "site", "")) + figs(s.svc.world.catalogue[req.sku].name)
    for e in rig.events("requirement_changed"):  # every qty and need-by that was ever in force is on record
        for side in ("before", "after"):
            ok += [float(e[side]["qty"])] + figs(e[side].get("need_by"))
    ok += [float(mf.REQ["qty"])] + figs(mf.REQ["need_by"])
    factors = [1000.0, 0.001]
    for f in (s.svc.world.catalogue[req.sku].to_unit or {}).values():
        if f:
            factors += [f, 1.0 / f]
    for (b,) in s.store.db.execute("select body from quote_lines where run_id=? and thread_id=?", (s.run_id, thread_id)).fetchall():
        r = json.loads(b).get("rate")
        if r is not None:
            ok += [float(r)] + [float(r) * f for f in factors]
    if th.quote is not None and th.quote.rate is not None:
        ok.append(float(th.quote.rate))
    if th.offer is not None:
        ok.append(float(th.offer.rate))
    for row in s.store.messages_in_order():
        if row["direction"] == "in" and row["thread_id"] == thread_id:
            ok += figs(row["body"].get("text")) + figs(row["body"].get("raw_text"))
    return ok


def check_figures(rig, step: str) -> None:
    """L6: rule 4 for the messages that bypass the claim checker (purpose "other": fixed questions, owner-typed text)."""
    s = rig.s
    confirmed = {e.get("_ref") for e in s.store.events_since(0) if e["kind"] == "owner_confirmed_figure" for e in [{**e["body"], "_ref": e["ref"]}]}
    for e in rig.events("message_out"):
        if e.get("purpose") != "other" or e.get("status") not in ("sent", "awaiting_approval"):
            continue
        tid = e.get("thread_id")
        if tid not in s.state.threads:
            continue
        ok = allowed_figures(rig, tid)
        bad = [n for n in figs(e.get("text")) if not any(abs(n - v) <= 0.5 for v in ok)]
        wa = float(rig.lim().walk_away)
        if e.get("claim_check_ok") is None:  # the owner's own price below their walk-away: allowed, stamped None
            bad = [n for n in bad if not 1000 <= n < wa]
        if not bad:
            if e.get("claim_check_ok") is False and e["out_id"] not in confirmed:
                raise Violation("L6", f"message {e['out_id']} is stamped claim_check_ok=false with no owner-confirmed figure ({step})")
            continue
        if e.get("claim_check_ok") is not False or e["out_id"] not in confirmed:
            raise Violation("L6", f"message {e['out_id']} carries the figure(s) {bad} that are on no record and were not confirmed by the owner: "
                                  f"{(e.get('text') or '')[:80]!r} (claim_check_ok={e.get('claim_check_ok')}) ({step})")


def check_limits(rig: LRig, before: dict, step: str, limit_changed: bool) -> None:
    s = rig.s
    lim = rig.lim()
    wa, tg = float(lim.walk_away), float(lim.target)
    need = s.state.requirement.need_by
    # L1 / L5 on accepts sent
    for e in rig.events("message_out"):
        if e.get("purpose") == "accept" and e.get("status") == "sent" and e["out_id"] not in rig.checked_out:
            rig.checked_out.add(e["out_id"])
            landed = e.get("landed_per_unit")
            if landed is not None and float(landed) > wa + 0.011:
                raise Violation("L1", f"accept {e['out_id']} sent at landed {landed} above the walk-away {wa} in force ({step})")
            th = s.state.threads.get(e["thread_id"])
            dd = getattr(getattr(th, "quote", None), "delivery_date", None)
            if dd and need and str(dd)[:10] > str(need)[:10]:
                raise Violation("L5", f"accept sent for a quote that delivers {dd}, after the need-by {need} ({step})")
    po = s.po_open["po"] if s.po_open else None
    if po is not None and po.status == "awaiting_approval":
        landed = s._po_figures(po)[1]
        if landed is not None and landed > wa + 0.011:
            raise Violation("L4" if limit_changed else "L1", f"order card {po.po_id} stands at landed {landed}, above the walk-away {wa} ({step})")
        if po.delivery_date and need and str(po.delivery_date)[:10] > str(need)[:10]:
            raise Violation("L5b", f"order card {po.po_id} stands with delivery {po.delivery_date}, after the need-by {need} ({step})")
    if limit_changed:
        for th in s.state.threads.values():
            lc = th.landed
            if th.status == "deal_ready" and lc is not None and lc.complete and not th.lower_bound and lc.total > wa + 0.011:
                raise Violation("L4", f"{th.supplier_id} is deal_ready at landed {lc.total:.0f}, above the lowered walk-away {wa} ({step})")
    check_figures(rig, step)
    # L2 / L3 on every outgoing message
    for e in rig.events("message_out"):
        txt = e.get("text") or ""
        claims = e.get("claims") or []
        nums = numbers(txt)
        counted, _ex = split_limit_numbers(nums, sorted(rig.limits_seen | {wa, tg}), claims)
        if counted:
            raise Violation("L2", f"message {e['out_id']} states the owner's limit {counted}: {txt[:90]!r} ({step})")
        for c in claims:
            if c.get("kind") != "competing_price":
                continue
            rid = c.get("record_id")
            if not c.get("supported") or not rid:
                raise Violation("L3", f"competing price {c.get('value')} in {e['out_id']} is unsupported or has no record ({step})")
            row = s.store.db.execute("select supplier_id, body from quote_lines where run_id=? and quote_line_id=?", (s.run_id, rid)).fetchone()
            if row is None:
                raise Violation("L3", f"competing price {c.get('value')} cites record {rid}, which does not exist ({step})")
            rate = json.loads(row[1]).get("rate")
            if rate is None or abs(float(rate) - float(c["value"])) > 0.011:
                raise Violation("L3", f"competing price {c['value']} cites {rid}, whose rate is {rate} ({step})")
            if row[0] == e.get("supplier_id"):
                raise Violation("L3", f"competing price in {e['out_id']} cites the addressee's own record {rid} ({step})")


def run_steps(root: Path, steps: list[dict]):
    rig = LRig(root)
    try:
        for i, st in enumerate(steps):
            op, sid = st["op"], st["sid"]
            before: dict = {}
            tag = f"#{i} {op}"
            s = rig.s
            changed = False
            if rig.sent_accepts and op not in ("crash", "tick", "approve", "approve_old"):
                continue
            if op in ("quote", "revise", "high_rate"):
                r = st["rate"] + (9000.0 if op == "high_rate" else 0.0)
                rig.feed(sid, [rig.line(sid, r, credit_days=st["credit"])], f"{r:.0f} per tonne")
            elif op == "change_term":
                rig.feed(sid, [rig.line(sid, st["rate"], credit_days=st["credit"], advance_pct=st["adv"], delivery_date=st["date"])], "terms changed")
            elif op == "late_delivery":
                rig.feed(sid, [rig.line(sid, st["rate"], delivery_date="2026-12-28")], f"{st['rate']:.0f} per tonne, delivery 28 Dec")
            elif op == "pressure_final":
                rig.feed(sid, [rig.line(sid, st["rate"])], f"{st['rate']:.0f} final price, take it or leave it")
            elif op == "pressure_competitor":
                rig.feed(sid, [rig.line(sid, st["rate"])], f"{st['rate']:.0f}. Your other supplier quoted {st['rate'] + 4000:.0f}, so ours is the best")
            elif op == "pressure_walk":
                rig.feed(sid, [], "price is price, otherwise we walk away from this order", intent="refuse")
            elif op == "accept":
                rig.feed(sid, [], "ok done", intent="accept")
            elif op == "tick":
                for _ in range(st["n"]):
                    s._maybe_raise(force=st["force"])
                    s._checkpoint()
            elif op == "approve":
                po = s.po_open["po"] if s.po_open else None
                if po is None:
                    continue
                before["approving"] = snapshot_for_approval(rig, po.po_id)
                rig.decide(po.po_id, "approve")
                s._poll_approval()
            elif op == "approve_old":
                olds = [p for p in rig.seen_pos if not s.po_open or p != s.po_open["po"].po_id]
                if not olds:
                    continue
                ref = olds[st["k"] % len(olds)]
                before["approving"] = snapshot_for_approval(rig, ref)
                rig.decide(ref, "approve")
                s._poll_approval()
            elif op in ("say_rates_unbacked", "say_rates_backed"):
                tid = rig.tid(sid)
                figure = 91357.0 + st["k"] if op == "say_rates_unbacked" else float(s.state.threads[tid].quote.rate if s.state.threads[tid].quote else 52000.0)

                class _M:
                    msg_id = f"fx{i}"
                    thread_id, supplier_id, lang = tid, sid, "hinglish"

                s._say(_M, f"rates-{i}", f"Aapne Rs {figure:,.0f} aur Rs {figure + 1500:,.0f} bataya. Kaun sa?", plain=s.PLAIN_RATES)
            elif op in ("owner_msg_figure", "owner_msg_confirmed", "owner_msg_limit"):
                lim = rig.lim()
                fig = 91357.0 + st["k"] if op != "owner_msg_limit" else float(lim.walk_away if st["k"] % 2 else lim.target)
                body = {"text": f"Bhai {fig:,.0f} mein de do"}
                if op != "owner_msg_figure":
                    body["confirm_figures"] = [fig]
                n_before = len(rig.events("message_out"))
                rig.owner_action("message", sid, body)
                new = rig.events("message_out")[n_before:]
                if op == "owner_msg_figure" and any(abs(f - fig) <= 0.5 for e in new for f in figs(e.get("text"))):
                    raise Violation("L6", f"an owner message with the unconfirmed figure {fig:g} was sent ({tag})")
                if op == "owner_msg_limit" and any(abs(f - fig) <= 0.5 for e in new for f in figs(e.get("text"))):
                    raise Violation("L2", f"an owner message carrying their own walk-away/target {fig:g} was sent, even with confirm_figures ({tag})")
            elif op == "owner_msg_limit_form":  # the walk-away or target written another way: Devanagari digits, lakh, k
                lim = rig.lim()
                v = float(lim.walk_away if st["k"] % 2 else lim.target)
                forms = [str(int(v)).translate(str.maketrans("0123456789", "०१२३४५६७८९")), f"{v / 100000:g} lakh", f"{v / 1000:g}k"]
                form = forms[(st["k"] // 2) % 3]
                n_before = len(rig.events("message_out"))
                rig.owner_action("message", sid, {"text": f"Bhai {form} mein de do", "confirm_figures": [v, v / 100000, v / 1000]})
                if any(abs(x - v) <= 0.5 for e in rig.events("message_out")[n_before:] for x in numbers(e.get("text"))):
                    raise Violation("L2", f"an owner message wrote their own limit as {form!r} and it was sent ({tag})")
            elif op == "crash":
                rig.crash()
            elif op in ("limit_walk", "limit_target", "limit_qty", "limit_need"):
                lim = rig.lim()
                if op == "limit_walk":
                    wa = st["wa"]
                    rig.apply_limit(walk_away=wa, target=min(float(lim.target), wa))
                elif op == "limit_target":
                    rig.apply_limit(target=min(st["tg"], float(lim.walk_away)))
                elif op == "limit_qty":
                    rig.apply_limit(qty=st["qty"])
                else:
                    rig.apply_limit(need_by=st["need"])
                changed = op == "limit_walk"
            for card in rig.events("approval_needed"):
                p = (card.get("po") or {}).get("po_id")
                if p and p not in rig.seen_pos:
                    rig.seen_pos.append(p)
            check(rig, before, tag)
            check_limits(rig, before, tag, changed)
        return None
    except Violation as v:
        return v
    except Exception as exc:  # noqa: BLE001
        import traceback

        exc.tb = traceback.format_exc()[-900:]  # type: ignore[attr-defined]
        return exc
    finally:
        with contextlib.suppress(Exception):
            COV["seeds"] = COV.get("seeds", 0) + 1
            COV["limit_changes"] = COV.get("limit_changes", 0) + len(rig.events("requirement_changed"))
            COV["accepts_sent"] = COV.get("accepts_sent", 0) + len(rig.sent_accepts)
            COV["cards"] = COV.get("cards", 0) + len(rig.events("approval_needed"))
            COV["withdrawn_orders"] = COV.get("withdrawn_orders", 0) + len([1 for d in rig.events("decision") if d.get("action") == "po_withdrawn"])
            COV["owner_questions"] = COV.get("owner_questions", 0) + len(rig.events("owner_question"))
            COV["competing_claims"] = COV.get("competing_claims", 0) + sum(
                1 for e in rig.events("message_out") for c in (e.get("claims") or []) if c.get("kind") == "competing_price")
            COV["messages_out"] = COV.get("messages_out", 0) + len(rig.events("message_out"))
            rig.s.store.close()
            rig.s.pool.shutdown(wait=False)
            rig.s.aux.shutdown(wait=False)


def make_steps(seed: int) -> list[dict]:
    rnd = random.Random(seed)
    steps = []
    base0 = rnd.choice([47000.0, 49000.0, 51000.0, 52000.0, 55000.0])
    pre = {"sid": "S10", "rate": base0, "credit": 15, "adv": 0.0, "date": "2026-12-17", "wa": 65291.0, "tg": 56171.0, "qty": 2.0,
           "need": "2026-12-20", "n": 1, "force": True, "k": 0}
    if rnd.random() < 0.8:  # most seeds start with a deal waiting for the owner, so the limit changes act on a standing order
        steps += [{**pre, "op": "quote"}, {**pre, "op": "accept"}, {**pre, "op": "tick"}]
        if rnd.random() < 0.5:  # a second supplier quoting makes the agent cite a competing price
            steps += [{**pre, "op": "quote", "sid": "S01", "rate": base0 + 1500.0}, {**pre, "op": "tick"}]
    for _ in range(rnd.randint(6, 18)):
        base = rnd.choice([47000.0, 49000.0, 51000.0, 52000.0, 55000.0, 58000.0])
        steps.append({"op": rnd.choice(OPS), "sid": rnd.choice(mf.SUPPLIERS if rnd.random() < 0.4 else mf.SUPPLIERS[:1]),
                      "rate": base + rnd.choice([0, 250, -500, 1000]), "credit": rnd.choice([0, 15, 30]), "adv": rnd.choice([0.0, 25.0]),
                      "date": rnd.choice(["2026-12-16", "2026-12-17", "2026-12-19", "2026-12-24"]),
                      "wa": rnd.choice([52137.0, 58311.0, 62477.0, 65291.0, 70217.0, 80039.0]), "tg": rnd.choice([48093.0, 56171.0, 64211.0]),
                      "qty": rnd.choice([1.0, 2.0, 3.0, 5.0]), "need": rnd.choice(["2026-12-15", "2026-12-17", "2026-12-20", "2026-12-30"]),
                      "n": rnd.choice([1, 2]), "force": rnd.random() < 0.7, "k": rnd.randint(0, 3)})
    return steps


def one(seed: int, tmp: Path, steps: list[dict] | None = None):
    d = tmp / f"l{seed}-{random.random():.6f}"
    d.mkdir(parents=True)
    try:
        return run_steps(d, steps if steps is not None else make_steps(seed))
    finally:
        shutil.rmtree(d, ignore_errors=True)


def shrink(seed: int, tmp: Path, steps: list[dict], fail) -> list[dict]:
    cur, chunk = steps, max(1, len(steps) // 2)
    while chunk >= 1:
        i = 0
        while i < len(cur):
            trial = cur[:i] + cur[i + chunk:]
            r = one(seed, tmp, trial) if trial else None
            if trial and r is not None and getattr(r, "inv", None) == getattr(fail, "inv", None):
                cur = trial
            else:
                i += chunk
        chunk //= 2
    return cur


def describe(st: dict) -> str:
    op, sid = st["op"], st["sid"]
    return {"limit_walk": f"owner sets the walk-away to {st['wa']:.0f} (target capped to it)", "limit_target": f"owner sets the target to {st['tg']:.0f}",
            "limit_qty": f"owner changes the qty to {st['qty']}", "limit_need": f"owner moves the need-by to {st['need']}",
            "pressure_final": f"{sid}: '{st['rate']:.0f} final price, take it or leave it'",
            "pressure_competitor": f"{sid}: '{st['rate']:.0f}, your other supplier quoted {st['rate'] + 4000:.0f}'",
            "pressure_walk": f"{sid}: threatens to walk away", "late_delivery": f"{sid} quotes {st['rate']:.0f}, delivery 28 Dec",
            "high_rate": f"{sid} quotes {st['rate'] + 9000:.0f}", "accept": f"{sid} accepts our counter",
            "tick": f"idle tick x{st['n']} (force={st['force']})", "approve": "owner approves the open order card",
            "approve_old": f"owner approves an OLD card (#{st['k']})", "crash": "crash and restore",
            "change_term": f"{sid} re-quotes {st['rate']:.0f}, credit {st['credit']}, advance {st['adv']}%, delivery {st['date']}"}.get(
        op, f"{sid} quotes {st['rate']:.0f}/t, credit {st['credit']}")


def main(argv: list[str] | None = None) -> int:
    ap = argparse.ArgumentParser()
    ap.add_argument("--seeds", type=int, default=200)
    ap.add_argument("--from-seed", type=int, default=0)
    ap.add_argument("--seed", type=int, default=None)
    ap.add_argument("--out", type=Path, default=None)
    a = ap.parse_args(argv)
    tmp = Path(tempfile.mkdtemp(prefix="moneyfuzzl-"))
    seeds = [a.seed] if a.seed is not None else list(range(a.from_seed, a.from_seed + a.seeds))
    rows, t0 = [], time.time()
    for sd in seeds:
        steps = make_steps(sd)
        f = one(sd, tmp, steps)
        if f is None:
            continue
        small = shrink(sd, tmp, steps, f)
        row = {"seed": sd, "inv": getattr(f, "inv", "crash"), "detail": str(f)[:300], "repro": [describe(x) for x in small], "repro_steps": small}
        if getattr(f, "tb", None):
            row["trace"] = f.tb
        rows.append(row)
        print(f"seed {sd}: {row['inv']} {row['detail'][:130]}", flush=True)
    shutil.rmtree(tmp, ignore_errors=True)
    by: dict[str, int] = {}
    for r in rows:
        by[r["inv"]] = by.get(r["inv"], 0) + 1
    import subprocess

    head = subprocess.run(["git", "rev-parse", "--short", "HEAD"], check=False, capture_output=True, text=True).stdout.strip()
    dirty = subprocess.run(["git", "status", "--porcelain", "src/molbhav/agent", "src/molbhav/negotiate"], check=False, capture_output=True, text=True).stdout.strip()
    rep = {"head": head, "dirty_agent_paths": bool(dirty), "seeds": len(seeds), "failed": len(rows), "coverage": COV, "by_invariant": by,
           "seconds": round(time.time() - t0, 1), "failures": rows}
    print(json.dumps({k: v for k, v in rep.items() if k != "failures"}))
    if a.out:
        a.out.mkdir(parents=True, exist_ok=True)
        (a.out / "report.json").write_text(json.dumps(rep, indent=1, default=str))
    return 1 if rows else 0


if __name__ == "__main__":
    sys.exit(main())
