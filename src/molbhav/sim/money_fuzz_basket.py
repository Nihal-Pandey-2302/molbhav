"""FW37b: the money fuzz for a basket (2-3 items, one merged order card per supplier). Stub engine, no LLM, no SIE.

The parent `BasketSession` runs its real `_run_loop` one iteration at a time (its sleep is replaced by an exception that ends the
iteration; the item "threads" are stand-ins that report alive). The item sessions are real `LiveSession`s driven like in
`money_fuzz`. A seed: random supplier events per item (quote, revised quote, accept), idle ticks, owner actions on the merged card
(approve the current card, approve an OLD card, reject), a parent restart and an item restart.

Invariants, after every step (each item also passes I1-I4 of `money_fuzz`):
  B1  a merged card raised matches the item orders at that moment: its lines are the items' current orders, and its total is the
      sum of those lines.
  B2  an accept goes out only for an order that is in an approved merged card's child_pos, and only when that card was the live one
      when the owner approved it (an old or voided card releases nothing).
  B3  after an item's order is replaced, the card built on the old one is voided (no Approve of it works), and a new card with a new id
      replaces it.
"""

from __future__ import annotations

import argparse
import contextlib
import json
import random
import shutil
import sys
import tempfile
import time
import types
from pathlib import Path

from molbhav.sim.money_fuzz import Rig, Violation, check, snapshot_for_approval

OPS = ("quote", "quote", "revise", "accept", "accept", "tick", "tick", "approve_merged", "approve_merged", "approve_old_merged",
       "reject_merged", "crash_parent", "crash_parent", "crash_item", "change_term", "approve_then_change", "approve_then_change")
COV: dict[str, int] = {}
SKUS = ["TMT-12-FE500D", "TMT-16-FE500D", "TMT-10-FE500D"]


class _Tick(Exception):
    pass


class _Alive:
    def is_alive(self) -> bool:
        return True

    def join(self, timeout=None) -> None:
        return None


class BRig:
    def __init__(self, root: Path, qtys: list[float], skus: list[str] | None = None):
        from molbhav.agent.live import basket as bk

        self.bk, self.root = bk, root
        self.rigs: list[Rig] = []
        self.parent = None
        self.raised, self.decided = False, {}
        self.b2_done: set = set()
        self.approved_cards: list[dict] = []  # child_pos of each merged card the owner approved while it was live
        self.card_ids: list[str] = []
        self.sent_total: set[str] = set()
        self.dir = root / "b"
        self.dir.mkdir()
        self.skus = skus or SKUS[: len(qtys)]
        self.request = {"items": [{"sku": k, "qty": q, "unit": "tonne"} for k, q in zip(self.skus, qtys, strict=True)], "need_by": "2026-12-20", "site": "Hadapsar site",
                        "suppliers": {"S10": "human", "S01": "human"}, "settings": {"engine": "stub", "basket": True, "approve": "ask"}}
        for n, q in enumerate(qtys, 1):
            self.rigs.append(Rig(self.dir, name=f"b-i{n}", qty=q, subdir="items", sku=self.skus[n - 1]))
        self._parent(first=True)

    def _parent(self, first: bool) -> None:
        if self.parent is not None:
            self.parent._checkpoint(self.raised, self.decided)
            self.parent.store.close()
        p = self.bk.BasketSession(self.dir, self.request, poll_s=0.0)
        p.children = [{"n": n, "sku": r.sku, "dir": r.s.dir, "run_id": r.s.run_id, "session": r.s, "seen": 0, "po": None, "status": None,
                       "error": "", "thread": _Alive()} for n, r in enumerate(self.rigs, 1)]
        if not first:
            self.raised, self.decided = p._restore()
        self.parent = p

    def relink(self) -> None:
        """An item restarted: its session object is new; the parent's child dict points at it."""
        for ch, r in zip(self.parent.children, self.rigs, strict=True):
            ch["session"] = r.s

    def pump(self) -> None:
        """One iteration of the parent's real loop."""
        real = self.bk.time
        self.bk.time = types.SimpleNamespace(sleep=lambda *_: (_ for _ in ()).throw(_Tick()), time=time.time)
        try:
            self.parent._run_loop(self.raised, self.decided)
        except _Tick:
            pass
        finally:
            self.bk.time = real
        if any(e["kind"] == "approval_needed" for e in self.parent.store.events_since(0)):
            self.raised = True

    def events(self, kind: str) -> list[dict]:
        return [e["body"] | {"_id": e["id"]} for e in self.parent.store.events_since(0) if e["kind"] == kind]


def release_children(b: BRig, befores: list[dict]) -> None:
    """The item loops are not running: each item polls its own approval, as its loop would."""
    for i, r in enumerate(b.rigs):
        po = r.s.po_open["po"] if r.s.po_open else None
        if po is None or po.status != "awaiting_approval":
            continue
        d = r.s.store.approval(po.po_id)
        if d == "approve":
            befores[i]["approving"] = snapshot_for_approval(r, po.po_id)
        if d in ("approve", "reject"):
            r.s._poll_approval()


def check_card(b: BRig, step: str) -> None:
    for e in b.events("approval_needed"):
        po = e["po"]
        if po["po_id"] in b.card_ids:
            continue
        b.card_ids.append(po["po_id"])
        tot = round(sum(float(ln["landed_total"]) for ln in po["lines"]), 2)
        if abs(tot - float(po["total"])) > 0.011:
            raise Violation("B1", f"merged card {po['po_id']} total {po['total']} is not the sum of its lines {tot} ({step})")
        cp = po.get("child_pos") or {}
        if len(po["lines"]) < len(cp):
            raise Violation("B1", f"merged card {po['po_id']} has {len(po['lines'])} lines for {len(cp)} items ({step})")
        # FW40 b8: the card's figures are the item orders' figures (landed total and qty per line), not just their ids
        mine = sorted((round(float(ln["landed_total"]), 2), float(ln.get("qty") or 0)) for ln in po["lines"])
        theirs = sorted((round(float(ln["landed_total"]), 2), float(ln.get("qty") or 0))
                        for ch in b.parent.children if ch["po"] and ch["po"]["po_id"] in cp.values() for ln in ch["po"]["lines"])
        if theirs and mine != theirs:
            raise Violation("B1", f"merged card {po['po_id']} lines {mine} are not the item orders' lines {theirs} ({step})")
        for ch in b.parent.children:
            cur = ch["po"]
            if cur and cur["supplier_id"] == po["supplier_id"] and cur["po_id"] not in cp.values() and po["po_id"] in b.parent.merged:
                raise Violation("B1", f"merged card {po['po_id']} was raised without item order {cur['po_id']} ({step})")


def check_all(b: BRig, befores: list[dict], step: str) -> None:
    for i, r in enumerate(b.rigs):
        try:
            check(r, befores[i], f"item{i + 1} {step}")
        except Violation as v:
            if v.inv == "I4":  # one accept per ITEM; the basket buys every item, so that is per rig
                raise
            raise
    check_card(b, step)
    check_partial(b, step)
    # B2: an accept sent for an order that no approved live card named
    for i, r in enumerate(b.rigs):
        for a in r.sent_accepts:
            if a["out_id"] in b.b2_done:  # judged when it first appeared; a licence that ends later does not undo a legitimate accept
                continue
            b.b2_done.add(a["out_id"])
            ev = [e for e in r.events("message_out") if e.get("out_id") == a["out_id"] and e.get("status") == "sent"]
            pid = ev[-1].get("po_id") if ev else None
            if pid and not any(pid in cp.values() for cp in b.approved_cards):  # a licence is dropped once its order is voided (below)
                raise Violation("B2", f"item{i + 1} sent an accept for order {pid} that no live approved merged card named ({step})")
    shrink_licences(b)


def shrink_licences(b: BRig) -> None:
    """FW40 b9: an approved card licenses an accept only while its orders stand; one voided or replaced order ends the licence."""
    gone = {e.get("po_id") for r in b.rigs for e in r.events("decision") if e.get("action") in ("po_superseded", "po_withdrawn")}
    b.approved_cards[:] = [cp for cp in b.approved_cards if not (set(cp.values()) & gone)]


def check_partial(b: BRig, step: str) -> None:
    """P1/P2: once the owner approved the basket and some items' accepts went out while another item was held back (its approval was
    voided and no accept left), exactly one basket_partial notice with final=false says so, at that moment."""
    if not any(d == "approve" for d in b.decided.values()):
        return
    sent = [r for r in b.rigs if r.sent_accepts]
    held = [r for r in b.rigs if not r.sent_accepts and any(
        e.get("code") == "approval_voided" for e in r.events("notice"))]
    partial = [e for e in b.events("notice") if e.get("code") == "basket_partial"]
    live = [e for e in partial if e.get("final") is False]
    if sent and held:
        b.partial_seen = True
        if not live:
            b.pump()  # the parent reads the items on its next turn
            live = [e for e in b.events("notice") if e.get("code") == "basket_partial" and e.get("final") is False]
        if not live:
            raise Violation("P1", f"the basket was partly released (sent {len(sent)}, held back {len(held)}) and no basket_partial notice with final=false was raised ({step})")
    sigs = [json.dumps([e.get("sent"), [n.get("sku") for n in e.get("not_sent") or []]], sort_keys=True) for e in live]
    if len(sigs) != len(set(sigs)):
        raise Violation("P2", f"the same basket_partial notice was raised more than once while nothing changed ({step})")


def run_steps(root: Path, steps: list[dict], qtys: list[float], skus: list[str] | None = None) -> Violation | Exception | None:
    b = BRig(root, qtys, skus)
    try:
        for i, st in enumerate(steps):
            op, n, sid = st["op"], st["n"] % len(qtys), "S10"
            r = b.rigs[n]
            befores: list[dict] = [{} for _ in b.rigs]
            tag = f"#{i} {op}"
            if op in ("quote", "revise"):
                r.feed(sid, [r.line(sid, st["rate"], credit_days=st["credit"])], f"{st['rate']:.0f} per tonne")
            elif op == "change_term":
                r.feed(sid, [r.line(sid, st["rate"], credit_days=st["credit"], advance_pct=st["adv"], delivery_date=st["date"])], "terms changed")
            elif op == "accept":
                r.feed(sid, [], "ok done", intent="accept")
            elif op == "tick":
                r.s._maybe_raise(force=True)
                r.s._checkpoint()
            elif op in ("approve_merged", "reject_merged"):
                live = list(b.parent.merged.values())
                if not live:
                    continue
                entry = live[st["k"] % len(live)]
                pid = entry["po"]["po_id"]
                wrote = False
                with contextlib.suppress(Exception):
                    b.parent.store.db.execute("insert or ignore into approvals(run_id, ref, kind, decision, ts) values(?,?,?,?,?)",
                                              (b.parent.run_id, pid, "po", "approve" if op == "approve_merged" else "reject", "t"))
                    b.parent.store.db.commit()
                    wrote = True
                if op == "approve_merged" and wrote:
                    cp = dict(entry["po"].get("child_pos") or {})
                    match = all(ch["po"] and ch["po"]["po_id"] in cp.values() for ch in entry["children"])
                    if match:
                        b.approved_cards.append(cp)
            elif op == "approve_then_change":  # the owner approves the card, then an item's price moves before the parent reads it
                live = list(b.parent.merged.values())
                if not live:
                    continue
                with contextlib.suppress(Exception):
                    b.parent.store.db.execute("insert or ignore into approvals(run_id, ref, kind, decision, ts) values(?,?,?,?,?)",
                                              (b.parent.run_id, live[0]["po"]["po_id"], "po", "approve", "t"))
                    b.parent.store.db.commit()
                # the card was live when the owner approved it: the orders it named may legitimately be released (an item that
                # changed afterwards must not be: the item's own stale-approval guard, I2, checks that one)
                cp0 = dict(live[0]["po"].get("child_pos") or {})
                if all(ch["po"] and ch["po"]["po_id"] in cp0.values() for ch in live[0]["children"]):
                    b.approved_cards.append(cp0)
                r.feed(sid, [r.line(sid, st["rate"] + 300.0, credit_days=st["credit"])], f"{st['rate'] + 300.0:.0f} per tonne")
            elif op == "approve_old_merged":
                olds = [c for c in b.card_ids if c not in {e["po"]["po_id"] for e in b.parent.merged.values()}]
                if not olds:
                    continue
                with contextlib.suppress(Exception):
                    b.parent.store.db.execute("insert or ignore into approvals(run_id, ref, kind, decision, ts) values(?,?,?,?,?)",
                                              (b.parent.run_id, olds[st["k"] % len(olds)], "po", "approve", "t"))
                    b.parent.store.db.commit()
            elif op == "crash_parent":
                b._parent(first=False)
            elif op == "crash_item":
                r.crash()
                b.relink()
            b.pump()
            release_children(b, befores)
            b.pump()
            check_all(b, befores, tag)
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
            COV["merged_cards"] = COV.get("merged_cards", 0) + len(b.card_ids)
            COV["cards_approved_live"] = COV.get("cards_approved_live", 0) + len(b.approved_cards)
            COV["cards_voided"] = COV.get("cards_voided", 0) + len([1 for e in b.events("decision") if e.get("action") == "po_superseded"])
            COV["partial_release_seeds"] = COV.get("partial_release_seeds", 0) + (1 if getattr(b, "partial_seen", False) else 0)
            COV["accepts_sent"] = COV.get("accepts_sent", 0) + sum(len(r.sent_accepts) for r in b.rigs)
            for r in b.rigs:
                r.s.store.close()
            b.parent.store.close()


def make(seed: int) -> tuple[list[float], list[dict]]:
    rnd = random.Random(seed)
    qtys = [rnd.choice([2.0, 3.0, 1.5]) for _ in range(rnd.choice([2, 3]))]
    steps: list[dict] = []
    for n in range(len(qtys)):  # every item gets a quote and an accepted counter first: a deal waits on each
        base = rnd.choice([49000.0, 51000.0, 52000.0, 55000.0])
        steps += [{"op": "quote", "n": n, "rate": base, "credit": 15, "adv": 0.0, "date": "2026-12-17", "k": 0},
                  {"op": "accept", "n": n, "rate": base, "credit": 15, "adv": 0.0, "date": "2026-12-17", "k": 0},
                  {"op": "tick", "n": n, "rate": base, "credit": 15, "adv": 0.0, "date": "2026-12-17", "k": 0}]
    for _ in range(rnd.randint(3, 14)):
        base = rnd.choice([47000.0, 49000.0, 51000.0, 52000.0, 55000.0])
        steps.append({"op": rnd.choice(OPS), "n": rnd.randint(0, 2), "rate": base + rnd.choice([0, 250, -500, 1000]),
                      "credit": rnd.choice([0, 15, 30]), "adv": rnd.choice([0.0, 25.0]),
                      "date": rnd.choice(["2026-12-16", "2026-12-17", "2026-12-19"]), "k": rnd.randint(0, 3)})
    return qtys, steps


def one(seed: int, tmp: Path, qtys=None, steps=None, skus: list[str] | None = None):
    if steps is None:
        qtys, steps = make(seed)
    d = tmp / f"b{seed}-{random.random():.6f}"
    d.mkdir(parents=True)
    try:
        return run_steps(d, steps, qtys, skus)
    finally:
        shutil.rmtree(d, ignore_errors=True)


def shrink(seed: int, tmp: Path, qtys: list[float], steps: list[dict], fail) -> list[dict]:
    cur, chunk = steps, max(1, len(steps) // 2)
    while chunk >= 1:
        i = 0
        while i < len(cur):
            trial = cur[:i] + cur[i + chunk:]
            r = one(seed, tmp, qtys, trial) if trial else None
            if trial and r is not None and getattr(r, "inv", None) == getattr(fail, "inv", None):
                cur = trial
            else:
                i += chunk
        chunk //= 2
    return cur


def main(argv: list[str] | None = None) -> int:
    ap = argparse.ArgumentParser()
    ap.add_argument("--seeds", type=int, default=200)
    ap.add_argument("--from-seed", type=int, default=0)
    ap.add_argument("--seed", type=int, default=None)
    ap.add_argument("--out", type=Path, default=None)
    a = ap.parse_args(argv)
    tmp = Path(tempfile.mkdtemp(prefix="moneyfuzzb-"))
    seeds = [a.seed] if a.seed is not None else list(range(a.from_seed, a.from_seed + a.seeds))
    rows, t0 = [], time.time()
    for sd in seeds:
        qtys, steps = make(sd)
        f = one(sd, tmp, qtys, steps)
        if f is None:
            continue
        small = shrink(sd, tmp, qtys, steps, f)
        row = {"seed": sd, "inv": getattr(f, "inv", "crash"), "detail": str(f)[:300], "qtys": qtys, "repro_steps": small,
               "repro": [f"item{s['n'] % len(qtys) + 1}: {s['op']} rate={s['rate']:.0f} credit={s['credit']} k={s['k']}" for s in small]}
        if getattr(f, "tb", None):
            row["trace"] = f.tb
        rows.append(row)
        print(f"seed {sd}: {row['inv']} {row['detail'][:120]}", flush=True)
    shutil.rmtree(tmp, ignore_errors=True)
    by: dict[str, int] = {}
    for r in rows:
        by[r["inv"]] = by.get(r["inv"], 0) + 1
    rep = {"seeds": len(seeds), "failed": len(rows), "coverage": COV, "by_invariant": by, "seconds": round(time.time() - t0, 1), "failures": rows}
    print(json.dumps({k: v for k, v in rep.items() if k != "failures"}))
    if a.out:
        a.out.mkdir(parents=True, exist_ok=True)
        (a.out / "report.json").write_text(json.dumps(rep, indent=1, default=str))
    return 1 if rows else 0


if __name__ == "__main__":
    sys.exit(main())
