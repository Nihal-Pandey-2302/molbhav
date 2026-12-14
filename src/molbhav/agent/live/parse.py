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
    limits_conflict: bool = False  # target and walk-away contradict each other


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
    r"tomorrow|today|tonight|yesterday|\bkal\b|\baaj\b|\bajj\b|udya|उद्या|कल|आज|आजच|काल|parso|परसों|परवा|day after|"
    r"monday|tuesday|wednesday|thursday|friday|saturday|sunday|\bmon\b|\btue\b|\bwed\b|\bthu\b|\bfri\b|\bsat\b|\bsun\b|"
    r"somvar|somwar|mangalvar|mangalwar|budhvar|budhwar|guruvar|guruwar|brihaspat|shukravar|shukrawar|shanivar|shaniwar|"
    r"ravivar|raviwar|itwar|sunday|सोमवार|मंगळवार|मंगलवार|बुधवार|गुरुवार|गुरूवार|शुक्रवार|शनिवार|रविवार|"
    r"jan|feb|mar|apr|may|jun|jul|aug|sep|oct|nov|dec|"
    r"जनवरी|फरवरी|मार्च|अप्रैल|मई|जून|जुलाई|अगस्त|सितंबर|ऑक्टोबर|अक्टूबर|नवंबर|नोव्हेंबर|डिसेंबर|दिसंबर|दिसम्बर|जानेवारी|फेब्रुवारी|"
    r"within|ke andar|दिवसात|दिनों|din mein|days|\bdin\b|दिन|"
    r"next\s+(?:week|month)|agle\s+(?:hafte|mahine|saptah)|agla\s+hafta|\bweeks?\b|hafte|hafta|हफ्ते|हफ़्ते|सप्ताह|आठवड|"
    r"महीने|महिन्य|mahine|end\s+of\s+(?:the\s+)?month|month\s+end|\d+\s*(?:st|nd|rd|th)\b", re.IGNORECASE)
NUMERIC_DATE = re.compile(r"(?<!\d)(\d{4})[-/.](\d{1,2})[-/.](\d{1,2})(?!\d)|(?<!\d)(\d{1,2})[-/.](\d{1,2})[-/.](\d{2,4})(?!\d)")
WEEKDAYS = {0: r"monday|\bmon\b|somvar|somwar|सोमवार", 1: r"tuesday|\btue\b|mangalvar|mangalwar|मंगळवार|मंगलवार",
            2: r"wednesday|\bwed\b|budhvar|budhwar|बुधवार", 3: r"thursday|\bthu\b|guruvar|guruwar|brihaspat|गुरुवार|गुरूवार",
            4: r"friday|\bfri\b|shukravar|shukrawar|शुक्रवार", 5: r"saturday|\bsat\b|shanivar|shaniwar|शनिवार",
            6: r"sunday|\bsun\b|ravivar|raviwar|itwar|रविवार"}


_YES = re.compile(r"^\s*(?:yes|y|yeah|yep|ok|okay|sure|confirm(?:ed)?|haan|han|ha|hanji|ji\s*haan|theek|thik|sahi|हाँ|हां|हा|ठीक|होय|हो|बरोबर|बरोबर आहे)\b", re.IGNORECASE)
_CHANGE = re.compile(r"more|less|bit|slightly|zyada|jyada|thoda|kam\b|adhik|ज्यादा|ज़्यादा|थोड़ा|थोडा|कम|जास्त|कमी|but|lekin|magar|पर\b", re.IGNORECASE)


def _confirmed(text: str) -> bool:
    """The owner answered the 'same as last time: X?' question with a yes (their last "Owner:" line)."""
    last = text.rsplit("\nOwner:", 1)
    return len(last) == 2 and bool(_YES.match(last[1].strip()))


def _date_grounded(text: str) -> bool:
    """A date is the owner's only if they said a day, date, weekday or "tomorrow"; "jaldi se jaldi" is not one."""
    t = text.translate(str.maketrans("०१२३४५६७८९", "0123456789"))
    return bool(DATE_WORDS.search(t) or NUMERIC_DATE.search(t) or re.search(r"tarikh|tareekh|तारीख|तारखे|\d\s*/\s*\d", t))


def _own_date(text: str) -> str | None:
    """A complete date the owner wrote in digits (2026-12-20, 20-12-2026, 20/12/26): the owner's own words beat the model's."""
    from datetime import date

    t = text.translate(str.maketrans("०१२३४५६७८९", "0123456789"))
    m = NUMERIC_DATE.search(t)
    if not m:
        return None
    try:
        if m.group(1):
            return date(int(m.group(1)), int(m.group(2)), int(m.group(3))).isoformat()
        y = int(m.group(6))
        return date(y + 2000 if y < 100 else y, int(m.group(5)), int(m.group(4))).isoformat()
    except ValueError:
        return None


def _weekday_mismatch(text: str, iso: str) -> bool:
    """The owner named exactly one weekday and no calendar date, and the model's date falls on another weekday."""
    from datetime import date

    t = text.translate(str.maketrans("०१२३४५६७८९", "0123456789"))
    if NUMERIC_DATE.search(t) or re.search(r"\d\s*(?:st|nd|rd|th|tarikh|तारीख|तारखे|ला\b|को\b)|\d+\s*(?:jan|feb|mar|apr|may|jun|jul|aug|sep|oct|nov|dec|"
                                         r"जनवरी|फरवरी|मार्च|अप्रैल|मई|जून|जुलाई|अगस्त|सितंबर|अक्टूबर|नवंबर|डिसेंबर|दिसंबर|जानेवारी)", t, re.IGNORECASE):
        return False
    named = [d for d, pat in WEEKDAYS.items() if re.search(pat, text, re.IGNORECASE)]
    if len(named) != 1:
        return False
    try:
        return date.fromisoformat(iso).weekday() != named[0]
    except ValueError:
        return False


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
            what = ", ".join(f"{r['qty']:g} {r['unit']} {catalogue[r['sku']].name}" for r in rows)
            from molbhav.agent.live import sanity as _s

            lang = _s.lang_of(text)
            if _confirmed(text) and not _CHANGE.search(text.split("\nOwner:")[0]):
                if len(rows) == 1:
                    req["item"], req["qty"], req["unit"] = {"sku": rows[0]["sku"]}, rows[0]["qty"], rows[0]["unit"]
                elif rows:
                    req["items"] = rows
                req["repeat_of"] = last[0]["po_id"] if len(rows) == 1 else [r["po_id"] for r in last]
                out.notes.append("repeated from the owner's last order, which the owner confirmed: " + what)
            else:  # never completed silently: shown, and only a yes (or a change) goes ahead
                change = bool(_CHANGE.search(text))
                q = _s.Q["repeat_change" if change else "repeat_confirm"][lang].format(what=what)
                out.questions.append(q)
                out.hard.append(q)
                out.facts.append({"field": "request", "rule": "repeat_unconfirmed", "last": what})
                out.notes.append("'same as last time' is shown to the owner for a yes, not applied: " + what)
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
        if e["sku"] and full:
            req["item"] = {"sku": e["sku"]}
            req["qty"], req["unit"] = e["qty"], e["unit"]
        elif e["sku"]:
            req["item_pending"] = {"sku": e["sku"]}  # matched, but no valid quantity yet: not committed (FA47)
        if not e["sku"] and full:
            req["qty"], req["unit"] = e["qty"], e["unit"]  # the item is asked about; the quantity the owner typed survives the question
    own = _own_date(text)
    if own:  # a full date typed in digits is the owner's: it wins over whatever the model made of it
        if d.get("need_by") and d["need_by"] != own:
            out.notes.append(f"date {d['need_by']} read by the model differs from the owner's {own}: the owner's date is used")
        d["need_by"] = own
    if d.get("need_by") and re.fullmatch(r"\d{4}-\d{2}-\d{2}", str(d["need_by"])):
        if not _date_grounded(text):
            out.notes.append(f"date {d['need_by']} is not in the owner's words: dropped")
        elif _weekday_mismatch(text, d["need_by"]):
            from molbhav.agent.live import sanity as _s

            out.notes.append(f"date {d['need_by']} does not fall on the weekday the owner named: asked")
            q = _s.Q["date_which"][_s.lang_of(text)]
            out.questions.append(q)
            out.hard.append(q)
            out.facts.append({"field": "need_by", "rule": "date_weekday", "date": d["need_by"]})
        else:
            req["need_by"] = d["need_by"]
    if d.get("site"):
        words = str(d["site"])[:120]
        addr = _resolve_site(words, owner_db)
        req["site"] = addr or words
        if addr:
            req["site_nickname"] = words
        elif not _known_site(words, buyer):
            req["site_nickname"] = words  # the owner's own name for a place: kept as said, flagged
            out.notes.append(f"site '{words}' is not a saved address: kept as the owner's words")
            if buyer is not None and "\nOwner:" not in text:  # asked once; the owner's answer (their address) settles it
                from molbhav.agent.live import sanity as _s

                saved = (getattr(buyer, "site_address", "") or "the saved site")[:80]
                q = _s.Q["site_new"][_s.lang_of(text)].format(site=words, saved=saved)
                out.questions.append(q)
                out.hard.append(q)
                out.facts.append({"field": "site", "rule": "unknown_site", "heard": words, "saved": saved})
    lim = {k: grounded(d.get(k)) for k in ("target", "walk_away")}
    if lim["target"] and lim["walk_away"]:
        if lim["walk_away"] >= lim["target"]:
            req["limits"] = lim
        else:
            out.notes.append("walk-away below target: ignored")
            out.limits_conflict = True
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


_DEV = {"क": "k", "ख": "k", "ग": "g", "घ": "g", "च": "c", "छ": "c", "ज": "j", "झ": "j", "ट": "t", "ठ": "t", "ड": "d",
        "ढ": "d", "त": "t", "थ": "t", "द": "d", "ध": "d", "न": "n", "ण": "n", "प": "p", "फ": "p", "ब": "b", "भ": "b",
        "म": "m", "य": "y", "र": "r", "ल": "l", "ळ": "l", "व": "v", "श": "s", "ष": "s", "स": "s", "ह": "h"}
_SITE_STOP = ("site", "project", "godown", "साइट", "साईट", "साईटला", "गोदाम", "प्रोजेक्ट")


def _skeleton(tok: str) -> str:
    """Consonant skeleton, so a name written in Devanagari and in Latin compare (हडपसर / Hadapsar -> hdpsr)."""
    if re.search(r"[\u0900-\u097f]", tok):
        return "".join(_DEV.get(ch, "") for ch in tok)
    t = tok.lower().replace("ph", "p").replace("sh", "s").replace("th", "t").replace("dh", "d").replace("bh", "b")
    t = t.replace("kh", "k").replace("gh", "g").replace("ch", "c").replace("jh", "j")
    t = re.sub(r"[aeiouw]", "", t).replace("x", "ks").replace("z", "j").replace("q", "k")
    return re.sub(r"(.)\1+", r"\1", t)


def _known_site(words: str, buyer) -> bool:
    """Do the words name the buyer's saved site (an address part or the city)? Devanagari spellings count."""
    addr = (getattr(buyer, "site_address", "") or "").lower()
    toks = [t for t in re.split(r"[^\w\u0900-\u097f]+", words.lower())
            if len(t) > 3 and t not in _SITE_STOP and not any(t.startswith(s) and len(t) <= len(s) + 3 for s in _SITE_STOP)]
    if not toks:  # only a generic site word ("site", "godown", "साईटवर"): the saved site is meant
        return any(sw in words.lower() for sw in _SITE_STOP if sw not in ("godown", "गोदाम", "project", "प्रोजेक्ट"))  # a bare "godown" is a nickname to save
    skel = {_skeleton(t) for t in re.split(r"[^\w\u0900-\u097f]+", addr) if len(t) > 3}
    for t in toks:
        if t in addr:
            continue
        if re.search(r"[\u0900-\u097f]", t):
            # strip a trailing postposition/matra suffix (हडपसरला, हडपसरमध्ये)
            cands = {_skeleton(t)} | {_skeleton(t[:-n]) for n in (1, 2, 3, 4) if len(t) - n > 2}
            if cands & skel and any(len(c) > 2 for c in cands & skel):
                continue
        return False
    return True


def units_known() -> list[str]:
    return list(UNIT_WORDS)
