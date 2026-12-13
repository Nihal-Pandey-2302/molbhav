"""FA6: the owner's free text (or the transcript of a voice note) becomes a structured request.
The model only extracts; code grounds every number and unit in the owner's own words, the item is
matched by SIE's matcher, and anything unclear becomes a question back to the owner, never a
guess."""

from __future__ import annotations

import json
import re
from dataclasses import dataclass, field

from molbhav.negotiate.grounded_intake import UNIT_WORDS, _has_unit

SYSTEM = """You read a small business owner's purchase request (English, Hindi, Marathi or Hinglish,
or the transcript of a voice note) and return ONE JSON object only:
{"item_text": "<the item words as spoken, or null>", "qty": number|null,
 "unit": "kg|tonne|quintal|piece|rod|bundle|bag|brass|cft|litre"|null,
 "need_by": "YYYY-MM-DD"|null, "site": "<delivery place words or null>",
 "target": number|null, "walk_away": number|null}
Rules: copy numbers exactly as the owner said them; use null for anything not said; never guess a
quantity, unit, price or date. `target` is the price the owner would like, `walk_away` the most
they will pay, per unit, only if they said so. Resolve a weekday or "tomorrow" against TODAY."""

NUM = re.compile(r"[0-9०-९][0-9०-९,]*(?:\.[0-9०-९]+)?")


@dataclass
class Parsed:
    request: dict = field(default_factory=dict)
    questions: list[str] = field(default_factory=list)
    notes: list[str] = field(default_factory=list)  # what was dropped as ungrounded
    facts: list[dict] = field(default_factory=list)  # structured facts for each question


def _numbers(text: str) -> list[float]:
    from molbhav.intake.numbers import parse_numbers

    out = [n.value for n in parse_numbers(text)]
    dev = str.maketrans("०१२३४५६७८९", "0123456789")
    for t in NUM.findall(text):
        try:
            out.append(float(t.translate(dev).replace(",", "")))
        except ValueError:
            pass
    return out


def parse_request(text: str, today: str, backend, matcher, catalogue: dict,
                  buyer=None) -> Parsed:
    """`backend.complete(system, messages)` is the frontier model; `matcher.match(raw, catalogue)`
    is SIE's item matcher."""
    out = Parsed()
    r = backend.complete(SYSTEM, [{"role": "user", "content": f"TODAY: {today}\n\n{text}"}])
    m = re.search(r"\{.*\}", r.text, re.DOTALL)
    try:
        d = json.loads(m.group(0)) if m else {}
    except json.JSONDecodeError:
        d = {}
    nums = _numbers(text)

    def grounded(v) -> float | None:
        if v is None:
            return None
        try:
            f = float(v)
        except (TypeError, ValueError):
            return None
        if any(abs(f - n) <= 0.01 for n in nums):
            return f
        out.notes.append(f"{v} is not in the owner's words: dropped")
        return None

    qty = grounded(d.get("qty"))
    unit = d.get("unit")
    if unit and not _has_unit(text, unit):
        out.notes.append(f"unit {unit} is not in the owner's words: dropped")
        unit = None
    item_text = (d.get("item_text") or "").strip()
    sku, alts = None, []
    if item_text:
        mr = matcher.match(item_text, catalogue)
        sku, alts = mr.sku, mr.alternatives
    req: dict = {"text": text}
    if sku:
        req["item"] = {"sku": sku}
    else:
        cands = [{"sku": a["sku"], "name": catalogue[a["sku"]].name}
                 for a in alts[:3] if a.get("sku") in catalogue]
        names = [c["name"] for c in cands]
        out.questions.append("Which item do you mean?" + (" " + " or ".join(names) + "?"
                                                         if names else ""))
        out.facts.append({"field": "item", "rule": "unmatched_item", "heard": item_text,
                          "candidates": cands})
    if qty and unit:
        req["qty"], req["unit"] = qty, unit
    else:
        out.questions.append("How much do you need, and in what unit (for example 2 tonne)?")
        out.facts.append({"field": "qty" if not qty else "unit", "rule": "unknown_field",
                          "heard_qty": d.get("qty"), "heard_unit": d.get("unit")})
    if d.get("need_by") and re.fullmatch(r"\d{4}-\d{2}-\d{2}", str(d["need_by"])):
        req["need_by"] = d["need_by"]
    if d.get("site"):
        req["site"] = str(d["site"])[:120]
    lim = {k: grounded(d.get(k)) for k in ("target", "walk_away")}
    if lim["target"] and lim["walk_away"]:
        if lim["walk_away"] >= lim["target"]:
            req["limits"] = lim
        else:
            out.notes.append("walk-away below target: ignored")
    elif lim["target"] or lim["walk_away"]:
        out.notes.append("only one of target and walk-away given: the owner's saved limits are used")
    out.request = req
    out.questions = [q for q in out.questions if q]
    return out


def units_known() -> list[str]:
    return list(UNIT_WORDS)
