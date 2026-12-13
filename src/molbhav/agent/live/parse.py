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
 "items": [{"item_text": "...", "qty": number|null, "unit": "..."|null}, ...] (ONLY when the owner asks for
 two or more different items; then also fill item_text/qty/unit above with the first one),
 "same_as_last_time": true|false (the owner says to repeat an earlier order: "same as last time",
 "pichhli baar jaisa", "मागच्या वेळेसारखे"),
 "need_by": "YYYY-MM-DD"|null, "site": "<delivery place words or null>",
 "target": number|null, "walk_away": number|null}
Rules: copy numbers exactly as the owner said them; use null for anything not said; never guess a
quantity, unit, price or date. `target` is the price the owner would like, `walk_away` the most
they will pay, per unit, only if they said so. Resolve a weekday or "tomorrow" against TODAY. `need_by`
only when the owner named a day, date, weekday or tomorrow; "as soon as possible", "jaldi se jaldi",
"urgent" are NOT a date: use null. `site` is the place words exactly as said ("godown", "Wakad project")."""

PICK = """A small business owner's request is below, with the item words they used and the closest catalogue items
(an embedding search could not separate them). Pick the ONE catalogue item the owner means ONLY if their words
and the unit they use point to exactly one (a brand misspelt, "12 number" = 12 mm, brass is the unit of sand and
aggregate, bags of cement; read number words in Hindi and Marathi: das/dahaa = 10, barah/bara = 12, solah = 16,
bees/vees = 20, "dasmm" = 10 mm). If two or more fit equally, answer none. Reply with JSON only:
{"sku": "<one of the listed skus>" | null}"""

NUM = re.compile(r"[0-9०-९][0-9०-९,]*(?:\.[0-9०-९]+)?")


@dataclass
class Parsed:
    request: dict = field(default_factory=dict)
    questions: list[str] = field(default_factory=list)
    notes: list[str] = field(default_factory=list)  # what was dropped as ungrounded
    facts: list[dict] = field(default_factory=list)  # structured facts for each question
    refusals: list[str] = field(default_factory=list)  # lines for the owner: something typed cannot be done (FA27)
    hard: list[str] = field(default_factory=list)  # questions asked even when the request is otherwise complete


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


DATE_WORDS = re.compile(
    r"tomorrow|kal\b|udya|उद्या|कल|parso|परसों|day after|monday|tuesday|wednesday|thursday|friday|saturday|sunday|"
    r"somvar|mangalvar|budhvar|guruvar|shukravar|shanivar|ravivar|सोमवार|मंगळवार|मंगलवार|बुधवार|गुरुवार|गुरूवार|"
    r"शुक्रवार|शनिवार|रविवार|jan|feb|mar|apr|may|jun|jul|aug|sep|oct|nov|dec|"
    r"जनवरी|फरवरी|मार्च|अप्रैल|मई|जून|जुलाई|अगस्त|सितंबर|ऑक्टोबर|अक्टूबर|नवंबर|नोव्हेंबर|डिसेंबर|दिसंबर|डिसेंबर|"
    r"within|ke andar|दिवसात|दिनों|din mein|days", re.IGNORECASE)


def _date_grounded(text: str) -> bool:
    """A date is the owner's only if they said a day, date, weekday or "tomorrow"; "jaldi se jaldi" is not one."""
    return bool(DATE_WORDS.search(text) or re.search(r"tarikh|tareekh|तारीख|तारखे|\d\s*/\s*\d", text))


def parse_request(text: str, today: str, backend, matcher, catalogue: dict,
                  buyer=None, owner_db=None) -> Parsed:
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

    def one(item_text, qty_raw, unit_raw, label: str = "") -> tuple[dict, bool]:
        """(entry with sku None when unmatched, complete): grounds qty/unit in the owner's words, matches the item."""
        qty = grounded(qty_raw)
        unit = unit_raw if unit_raw and _has_unit(text, unit_raw) else None
        if unit_raw and not unit:
            out.notes.append(f"unit {unit_raw} is not in the owner's words: dropped")
        item_text = (item_text or "").strip()
        sku, alts = None, []
        if item_text:
            mr = matcher.match(item_text, catalogue)
            sku, alts = mr.sku, mr.alternatives
            if sku and (mr.score or 0) < 0.65 and not _shares_word(item_text, catalogue[sku]):
                out.notes.append(f"'{item_text}' matched {sku} on a weak score with no word in common: asked")
                sku = None  # FA27: a catalogue item the owner's words do not name is a question, not a guess
            if not sku and len(alts) >= 2:
                sku = _pick(backend, text, item_text, alts[:5], catalogue, unit_raw)
        if not sku:
            cands = [{"sku": a["sku"], "name": catalogue[a["sku"]].name}
                     for a in alts[:3] if a.get("sku") in catalogue]
            names = [c["name"] for c in cands]
            out.questions.append("Which item do you mean" + (f" by \"{item_text}\"" if label else "") + "?"
                                 + (" " + " or ".join(names) + "?" if names else ""))
            out.facts.append({"field": "item", "rule": "unmatched_item", "heard": item_text, "candidates": cands})
        if sku and qty and unit == "kg" and catalogue[sku].unit == "bag" and re.search(
                rf"\b{qty:g}\s*(kg|किलो|किलोग्राम)", catalogue[sku].name + " " + text, re.IGNORECASE) \
                and len(re.findall(r"\d+", text)) <= 2:
            out.notes.append(f"{qty:g} kg is the bag size, not a quantity: asked")
            qty, unit = None, None
        full = bool(qty and unit)
        if not full:
            what = f" of {catalogue[sku].name}" if (label and sku) else ""
            out.questions.append(f"How much{what} do you need, and in what unit (for example 2 tonne)?")
            out.facts.append({"field": "qty" if not qty else "unit", "rule": "unknown_field",
                              "item": sku, "heard_qty": qty_raw, "heard_unit": unit_raw})
        return {"sku": sku, "qty": qty, "unit": unit}, full

    req: dict = {"text": text}
    listed = [i for i in (d.get("items") or []) if isinstance(i, dict)]
    if d.get("same_as_last_time") and not (d.get("item_text") or listed):
        last = _last_purchases(owner_db)
        if last:
            rows = [{"sku": r["sku"], "qty": r["qty"], "unit": r["unit"]} for r in last if r.get("sku") in catalogue]
            if len(rows) == 1:
                req["item"], req["qty"], req["unit"] = {"sku": rows[0]["sku"]}, rows[0]["qty"], rows[0]["unit"]
            elif rows:
                req["items"] = rows
            req["repeat_of"] = last[0]["po_id"] if len(rows) == 1 else [r["po_id"] for r in last]
            out.notes.append("repeated from the owner's last order: " + ", ".join(
                f"{r['qty']:g} {r['unit']} {r['sku']}" for r in rows))
        else:
            out.questions.append("I have no earlier order on record. Which item and how much do you need?")
            out.facts.append({"field": "item", "rule": "no_history"})
    elif len(listed) >= 2:
        entries = []
        for it in listed:
            e, _ = one(it.get("item_text"), it.get("qty"), it.get("unit"), label="multi")
            if e["sku"]:
                entries.append(e)
        if len(entries) >= 2 and not out.questions:
            req["items"] = entries
        elif len(entries) >= 2:
            req["items"] = [e for e in entries if e["qty"] and e["unit"]] or entries
            req["items_pending"] = True
    else:
        e, full = one(d.get("item_text"), d.get("qty"), d.get("unit"))
        if e["sku"]:
            req["item"] = {"sku": e["sku"]}
        if full:
            req["qty"], req["unit"] = e["qty"], e["unit"]
    if d.get("need_by") and re.fullmatch(r"\d{4}-\d{2}-\d{2}", str(d["need_by"])):
        if _date_grounded(text):
            req["need_by"] = d["need_by"]
        else:
            out.notes.append(f"date {d['need_by']} is not in the owner's words: dropped")
    if d.get("site"):
        words = str(d["site"])[:120]
        addr = _resolve_site(words, owner_db)
        req["site"] = addr or words
        if addr:
            req["site_nickname"] = words
        elif not _known_site(words, buyer):
            req["site_nickname"] = words  # the owner's own name for a place: kept as said, flagged
            out.notes.append(f"site '{words}' is not a saved address: kept as the owner's words")
    lim = {k: grounded(d.get(k)) for k in ("target", "walk_away")}
    if lim["target"] and lim["walk_away"]:
        if lim["walk_away"] >= lim["target"]:
            req["limits"] = lim
        else:
            out.notes.append("walk-away below target: ignored")
    elif lim["walk_away"]:
        req["limits"] = {"walk_away": lim["walk_away"]}  # their ceiling; the saved target is kept (capped by it)
    elif lim["target"]:
        out.notes.append("only a target given: the owner's saved walk-away is used")
    from molbhav.agent.live import sanity

    sanity.apply(req, text, today, out)
    out.request = req
    out.questions = [q for q in out.questions if q]
    return out


def _shares_word(text: str, item) -> bool:
    toks = lambda t: {w for w in re.findall(r"\w+", t.lower()) if len(w) > 2 or w.isdigit()}
    have = toks(item.name) | toks(item.sku.replace("-", " ")) | {w for a in item.aliases for w in toks(a)}
    return bool(toks(text) & have)


def _pick(backend, text: str, item_text: str, alts: list[dict], catalogue: dict, unit: str | None) -> str | None:
    """The model chooses among the matcher's own candidates when the words make one of them clear;
    code accepts only a sku from that list."""
    names = "\n".join(f"- {a['sku']}: {catalogue[a['sku']].name}" for a in alts if a.get("sku") in catalogue)
    r = backend.complete(PICK, [{"role": "user", "content":
                                 f"REQUEST: {text}\nITEM WORDS: {item_text}\nUNIT USED: {unit}\nCANDIDATES:\n{names}"}])
    m = re.search(r"\{.*\}", r.text, re.DOTALL)
    try:
        sku = (json.loads(m.group(0)) if m else {}).get("sku")
    except json.JSONDecodeError:
        return None
    return sku if sku in {a.get("sku") for a in alts} else None


def _last_purchases(path=None) -> list[dict]:
    from molbhav.agent.history import last_purchases

    return last_purchases(path)


def _resolve_site(words: str, path=None) -> str | None:
    from molbhav.agent.history import resolve_site

    return resolve_site(words, path)


def _known_site(words: str, buyer) -> bool:
    """Do the words name the buyer's saved site (an address part or the city)?"""
    addr = (getattr(buyer, "site_address", "") or "").lower()
    toks = [t for t in re.split(r"\W+", words.lower()) if len(t) > 3 and t not in ("site", "project", "godown")]
    return bool(toks) and all(t in addr for t in toks)


def units_known() -> list[str]:
    return list(UNIT_WORDS)
