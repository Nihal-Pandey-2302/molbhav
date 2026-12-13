"""FA14: what the owner's history says about each supplier. Every figure is computed here from
`owner.db` (rounds the live sessions recorded) and `world/history.json` (delivery record); a
language model never does this arithmetic. The profile feeds the opening counter (behind the
`supplier_memory` setting) and a reason line the owner reads."""

from __future__ import annotations

from collections import defaultdict
from pathlib import Path
from statistics import median

MIN_DEALS = 3          # fewer past negotiations than this and the profile says nothing
CONCEDES = 0.02        # a drop of at least 2% of the previous landed price counts as a concession
MAX_OPEN_SHIFT = 0.015  # the opening counter moves by at most 1.5% of the ladder price


def profile(supplier_id: str, sku: str | None = None, path: Path | None = None,
            world_history: list[dict] | None = None) -> dict:
    from molbhav.agent import history

    c = history._db(path)
    q = "select run_id, round, landed, reply_s from rounds where supplier_id=?"
    args: list = [supplier_id]
    if sku:
        q += " and sku=?"
        args.append(sku)
    rows = c.execute(q + " order by run_id, round", args).fetchall()
    c.close()
    by_run: dict[str, dict[int, float]] = defaultdict(dict)
    replies = []
    for run_id, rnd, landed, reply_s in rows:
        by_run[run_id][int(rnd)] = float(landed)
        if reply_s is not None:
            replies.append(float(reply_s))
    drops: dict[int, list[float]] = defaultdict(list)  # counter number -> % dropped vs the round before
    for rounds in by_run.values():
        for k, landed in rounds.items():
            prev = rounds.get(k - 1)
            if k >= 1 and prev:
                drops[k].append((prev - landed) / prev)
    hist = [h for h in (world_history or []) if h.get("supplier_id") == supplier_id
            and h.get("delivered_on_time") is not None]
    return {"supplier_id": supplier_id, "sku": sku,
            "deals": sum(1 for r in by_run.values() if len(r) >= 2),
            "drops": {k: [round(d, 4) for d in v] for k, v in sorted(drops.items())},
            "median_reply_s": round(median(replies), 1) if replies else None,
            "delivered": len(hist), "on_time": sum(bool(h["delivered_on_time"]) for h in hist)}


def second_counter(p: dict) -> dict | None:
    """The supplier's behaviour on our second counter (round 2 against round 1), or None when
    there are too few past negotiations to say anything."""
    d = p["drops"].get(2) or []
    if len(d) < MIN_DEALS:
        return None
    hit = [x for x in d if x >= CONCEDES]
    return {"n": len(d), "conceded": len(hit),
            "lo": min(hit) if hit else 0.0, "hi": max(hit) if hit else 0.0,
            "mean": sum(hit) / len(hit) if hit else 0.0}


def reason_line(p: dict) -> str | None:
    s = second_counter(p)
    if s is None or not s["conceded"]:
        return None
    return (f"{p['supplier_id']} conceded {s['lo'] * 100:.0f}-{s['hi'] * 100:.0f}% on the second "
            f"counter in {s['conceded']} of {s['n']} past deals")


def open_shift(p: dict) -> tuple[float, str | None]:
    """How much lower than the ladder to open, as a share of the ladder price, and why. Only a
    supplier who conceded on the second counter in at least 60% of three or more deals moves
    it, by half their mean concession and never past MAX_OPEN_SHIFT."""
    s = second_counter(p)
    if s is None or s["conceded"] / s["n"] < 0.6:
        return 0.0, None
    return min(s["mean"] / 2, MAX_OPEN_SHIFT), reason_line(p)


def press_order(profiles: dict[str, dict]) -> list[dict]:
    """Suppliers most likely to concede first: highest share of past deals with a concession on
    the second counter, then the larger mean. Suppliers without a profile come last."""
    rows = []
    for sid, p in profiles.items():
        s = second_counter(p)
        rows.append({"supplier_id": sid, "score": (s["conceded"] / s["n"], s["mean"]) if s else (-1.0, 0.0),
                     "reason": reason_line(p) or "no history yet"})
    rows.sort(key=lambda r: r["score"], reverse=True)
    return [{"supplier_id": r["supplier_id"], "reason": r["reason"]} for r in rows]


def similar_deals(query: str, supplier_id: str | None, sku: str | None, root: Path, k: int = 3) -> list[dict]:
    """Past purchases like this one, through sie's memory index (bge-m3 + reranker). Best effort:
    an unreachable SIE gives an empty list, never a failed session."""
    try:
        from molbhav.agent import history
        from molbhav.sie.memory import MemoryIndex, MemoryRecord

        idx = MemoryIndex(root)
        recs = [MemoryRecord(f"po:{r['po_id']}", "purchase_order",
                             f"Purchase {r['po_id']} on {(r['ts'] or '')[:10]} from {r['supplier_id']}: "
                             f"{r['qty']:g} {r['unit']} {r['sku']}, rate {r['rate']:g}, total {r['total']:g}",
                             r["supplier_id"], r["sku"], r["ts"],
                             {k2: r[k2] for k2 in ("po_id", "rate", "landed_per_unit", "total", "qty", "unit")})
                for r in history.list_purchases(200) if r["status"] == "approved" and r.get("rate")]
        if recs:
            idx.add(recs)
        return [{"text": h.record.text, "meta": h.record.meta, "score": h.rerank}
                for h in idx.search(query, k, kind="purchase_order", sku=sku, supplier_id=supplier_id)]
    except Exception:  # noqa: BLE001
        return []
