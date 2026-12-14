"""Rule 4 for the messages that bypass the claim checker (fixed questions, owner-typed text): every figure in the text must be one
on record: the thread's inbound text, a quote line of the thread (with unit conversion), our own offer, the requirement, the item
name or the site. Devanagari digits count the same as ASCII ones. Plain code, no model."""

from __future__ import annotations

import re

NUM = re.compile(r"\d[\d,]*(?:\.\d+)?")
DEV = str.maketrans("०१२३४५६७८९", "0123456789")
EPS = 0.5  # an OCR'd or rounded rate is the same figure within half a rupee


def figs(text) -> list[float]:
    out = []
    for m in NUM.findall(str(text or "").translate(DEV)):
        try:
            out.append(float(m.replace(",", "")))
        except ValueError:
            pass
    return out


def on_record(s, th) -> list[float]:
    """Every figure the agent may say on this thread."""
    req = s.state.requirement
    ok: list[float] = [float(req.qty)] if req.qty is not None else []
    ok += figs(req.need_by) + figs(req.site)
    item = s.svc.world.catalogue.get(req.sku)
    factors = [1000.0, 0.001]
    if item is not None:
        ok += figs(item.name)
        for f in (item.to_unit or {}).values():
            if f:
                factors += [f, 1.0 / f]
    rows = s.store.db.execute("select body from quote_lines where run_id=? and thread_id=?", (s.run_id, th.thread_id)).fetchall()
    import json

    for (b,) in rows:
        r = json.loads(b).get("rate")
        if r is not None:
            ok += [float(r), *[float(r) * f for f in factors]]
    if th.quote is not None and th.quote.rate is not None:
        ok.append(float(th.quote.rate))
    if th.offer is not None:
        ok.append(float(th.offer.rate))
    for row in s.store.messages_in_order():
        if row["direction"] == "in" and row["thread_id"] == th.thread_id:
            b = row["body"]
            ok += figs(b.get("text")) + figs(b.get("raw_text"))
    return ok


def unbacked(s, th, text: str) -> list[float]:
    ok = on_record(s, th)
    return [n for n in figs(text) if not any(abs(n - v) <= EPS for v in ok)]
