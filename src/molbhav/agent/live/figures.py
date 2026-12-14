"""Rule 4 for the messages that bypass the claim checker (fixed questions, owner-typed text): every figure in the text must be one
on record: the thread's inbound text, a quote line of the thread (with unit conversion), our own offer, the requirement, the item
name or the site. Devanagari digits count the same as ASCII ones. Plain code, no model."""

from __future__ import annotations

import re

NUM = re.compile(r"(\d[\d,]*(?:\.\d+)?)(?:\s*(lakhs?|lacs?|lac|hazaa?r|thousand|k(?![a-z])|लाख|हजार|हज़ार)(?![a-z]))?", re.IGNORECASE)
MULT = {"lakh": 1e5, "lakhs": 1e5, "lac": 1e5, "lacs": 1e5, "लाख": 1e5, "k": 1e3, "thousand": 1e3, "hazar": 1e3, "hazaar": 1e3, "हजार": 1e3, "हज़ार": 1e3}
DEV = str.maketrans("०१२३४५६७८९", "0123456789")
EPS = 0.5  # an OCR'd or rounded rate is the same figure within half a rupee


def figs(text) -> list[float]:
    """The figures in a text, "64.2k" / "0.64 lakh" / "64 hazaar" read as the full value they say (never the bare 0.64)."""
    out = []
    for num, mult in NUM.findall(str(text or "").translate(DEV)):
        try:
            v = float(num.replace(",", ""))
        except ValueError:
            continue
        out.append(round(v * MULT[mult.lower()], 6) if mult else v)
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
