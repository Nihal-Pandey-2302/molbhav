"""Rule-based quote extraction for Hindi, Marathi and Hinglish text.

Why this exists: GLiNER2 and gliner_multi return nothing useful on Devanagari words (they split
them into fragments; see bench/results/ner-compare-*). Numbers, units and keywords are regular
enough for rules, and the item is found by looking up the catalogue's own aliases (which world
wrote in en, hinglish, hi and mr). Every value keeps its span. Unstated fields stay None.
"""

from __future__ import annotations

import re
from dataclasses import asdict

from molbhav.contracts import InboundMessage, Item, QuoteLine, Span
from molbhav.intake.extract import _terms, resolve_date, unit_of
from molbhav.intake.numbers import Number, parse_numbers, tolerant_numbers

_DEV = str.maketrans("०१२३४५६७८९", "0123456789")
_RATE_KW = re.compile(
    r"(?:rate|रेट|भाव|दर|bhav|bhaav|ab|अब|आता|price|@|₹|rs\.?|रुपये|रु\.?)\s*[:=-]?\s*$", re.IGNORECASE
)
_AFTER_NON_RATE = re.compile(
    r"^\s*(?:%|percent|din\b|days?\b|दिन|दिवस|mm\b|एमएम|मिमी|number\b|no\b|नंबर)", re.IGNORECASE
)
_CONTEXT_NON_RATE = re.compile(
    r"(?:gst|जीएसटी|freight|भाड़ा|भाडा|वाहतूक|loading|लोडिंग|advance|एडवांस|credit|उधार|fe|फे)"
    r"\s*[:=-]?\s*(?:₹|rs\.?|रु\.?)?\s*$",
    re.IGNORECASE,
)
_PER_BEFORE = re.compile(r"(?:per|प्रति|/|ka|का|चा|की|ची|के)\s*$", re.IGNORECASE)
_PER_AFTER = re.compile(r"^\s*(?:per|प्रति|/|ka\b|का\b|चा\b)", re.IGNORECASE)
_UNIT_AFTER = re.compile(r"^\s*(?:per|प्रति|/|ka|का|चा)?\s*", re.IGNORECASE)
_GRADE = re.compile(r"fe\s?-?\s?(?:500|550|600)\s?d?|\bppc\b|\bopc\b(?:\s?\d{2})?", re.IGNORECASE)
_ON_DELIVERY = re.compile(
    r"delivery\s*(?:par|pe|per|pe\b)|on delivery|cod\b|डिलीवरी\s*पर|डिलिव्हरीला|पर डिलीवरी|cash on",
    re.IGNORECASE,
)
_VALID = re.compile(
    r"(kal|aaj|parso|today|tomorrow|कल|आज|परसों|उद्या)\s*(?:tak|तक|पर्यंत)?\s*(?:valid|वैध|मान्य)",
    re.IGNORECASE,
)
_SPLIT = re.compile(r"(?<!\d)\.(?!\d)|[।\n;]")


def _norm(text: str) -> str:
    return text.translate(_DEV).lower()  # same length: offsets stay valid


class AliasIndex:
    """Longest-first alias lookup over the catalogue (names and aliases)."""

    def __init__(self, catalogue: list[Item] | dict[str, Item]):
        items = list(catalogue.values()) if isinstance(catalogue, dict) else catalogue
        self.by_alias: dict[str, set[str]] = {}
        self.items = {i.sku: i for i in items}
        for i in items:
            for a in [i.name, *i.aliases]:
                key = re.sub(r"\s+", " ", _norm(a)).strip()
                if len(key) >= 3:
                    self.by_alias.setdefault(key, set()).add(i.sku)
        self.patterns = sorted(self.by_alias, key=len, reverse=True)
        self.rx = {a: re.compile(r"\s*".join(map(re.escape, a.split()))) for a in self.patterns}

    def find(self, text: str) -> list[tuple[int, int, str]]:
        t, taken, hits = _norm(text), [False] * (len(text) + 1), []
        for a in self.patterns:
            for m in self.rx[a].finditer(t):
                if m.start() > 0 and t[m.start() - 1].isalnum() and a[0].isalnum():
                    continue
                if any(taken[m.start() : m.end()]):
                    continue
                for k in range(m.start(), m.end()):
                    taken[k] = True
                hits.append((m.start(), m.end(), a))
        return sorted(hits)


def _span(msg_id: str, text: str, s: int, e: int) -> dict:
    return asdict(Span(msg_id, s, e, text[s:e]))


# a figure the supplier is turning down is the buyer's offer quoted back, not the supplier's rate ("52,600 per tonne mein itna margin nahi
# bachta"); it is used only when no other rate-shaped figure is in the segment
_DECLINED = re.compile(
    r"^[^.\n]{0,40}?(?:margin\s+nahi|nahi\s+(?:bachta|banta|padta|padega|hoga|ho\s+paayega|ho\s+payega)|possible\s+nahi|"
    r"not\s+possible|too\s+low|bahut\s+kam|kam\s+hai|मुश्किल|परवडत\s+नाही|शक्य\s+नाही|बचत\s+नहीं|कमी\s+आहे)",
    re.IGNORECASE)


def _rate_candidate(text: str, nums: list[Number], skip: list[tuple[int, int]]):
    first = None
    for n in nums:
        got = _rate_candidate_one(text, n, skip)
        if got is None:
            continue
        if _DECLINED.search(text[n.end : n.end + 48]):
            first = first or got
            continue
        return got
    return first


def _rate_candidate_one(text: str, n: Number, skip: list[tuple[int, int]]):
    """`n` if it is shaped like the rate (money mark, rate word, per-unit), else None."""
    if any(a <= n.start < b for a, b in skip):
        return None
    before, after = text[max(0, n.start - 16) : n.start], text[n.end : n.end + 24]
    if _CONTEXT_NON_RATE.search(before) or (_AFTER_NON_RATE.match(after) and not n.money_marked):
        return None
    has_unit = unit_of(after[:14]) and _UNIT_AFTER.match(after)
    if n.money_marked or _RATE_KW.search(before) or (has_unit and _PER_BEFORE.search(before)):
        return n
    if unit_of(after[:14]) and re.match(r"^\s*(?:per|प्रति|/|ka|का|चा)", after, re.IGNORECASE):
        return n
    return None


_COLS = {
    "item": r"description|item|particulars|वर्णन|विवरण|तपशील|माल",
    "qty": r"qty|quantity|मात्रा|संख्या|प्रमाण",
    "unit": r"unit|इकाई|एकक",
    "rate": r"rate|दर|भाव|price",
    "gst": r"gst",
}
_PACK = re.compile(r"\s*(?:kg|किलो)\s*(?:bag|बैग|बॅग|बोरी)", re.IGNORECASE)
_TABLE_ROW = re.compile(r"^\s*\|.*\|\s*$")


def _cells(line: str) -> list[tuple[str, int, int]]:
    """Cells of a markdown table row with their character offsets inside the line."""
    out, pos = [], 0
    for part in line.strip().strip("|").split("|"):
        start = line.find(part, pos) if part else pos
        pos = start + len(part) + 1
        out.append(
            (part.strip(), start + len(part) - len(part.lstrip()), start + len(part.rstrip()))
        )
    return out


def extract_table(msg: InboundMessage, text: str) -> tuple[list[QuoteLine], int]:
    """Quote lines from a markdown table (docling's PDF output). Returns (lines, offset where the
    table ends) so the caller can read the terms below it; ([], 0) when there is no table. A scan whose cells docling
    lists one per line (header words, then one value per line) is read the same way (`_vertical_table`)."""
    lines_ = text.split("\n")
    offs, o = [], 0
    for ln in lines_:
        offs.append(o)
        o += len(ln) + 1
    rows = [i for i, ln in enumerate(lines_) if _TABLE_ROW.match(ln)]
    if len(rows) < 3:
        return _vertical_table(msg, text, lines_, offs)
    header = [c[0] for c in _cells(lines_[rows[0]])]
    body = []
    for i in rows[1:]:
        if re.match(r"^\s*\|[\s:|-]+\|\s*$", lines_[i]):
            continue
        body.append([(t, offs[i] + a, offs[i] + b) for t, a, b in _cells(lines_[i])])
    end = offs[rows[-1]] + len(lines_[rows[-1]])
    return _table_lines(msg, text, header, body, end)


def _vertical_table(msg: InboundMessage, text: str, lines_: list[str], offs: list[int]) -> tuple[list[QuoteLine], int]:
    """Docling sometimes lists a scanned table's cells one per line: the column names, then each row's values in order.
    Find a run of at least 5 header lines (with an item column and a rate column), then group the lines after it into rows
    of the same width until a heading or rule line."""
    heads = [i for i, ln in enumerate(lines_) if ln.strip() and any(re.fullmatch(rx, ln.strip().rstrip(".:"), re.IGNORECASE) or re.fullmatch(rf"(?:{rx})(?:\s*\(.*\))?", ln.strip(), re.IGNORECASE) for rx in _HEAD_CELL)]
    runs: list[list[int]] = []
    for i in heads:
        if runs and i == runs[-1][-1] + 1:
            runs[-1].append(i)
        else:
            runs.append([i])
    run = max(runs, key=len, default=[])
    if len(run) < 5:
        return [], 0
    header = [lines_[i].strip() for i in run]
    n = len(header)
    body, k, last = [], run[-1] + 1, run[-1]
    while k + n <= len(lines_):
        chunk = [lines_[j] for j in range(k, k + n)]
        if any(c.lstrip().startswith(("#", "---")) or not c.strip() for c in chunk) or not re.fullmatch(r"\s*\d{1,2}\s*", chunk[0]):
            break
        body.append([(c.strip(), offs[k + j] + len(c) - len(c.lstrip()), offs[k + j] + len(c.rstrip())) for j, c in enumerate(chunk)])
        last = k + n - 1
        k += n
    if not body:
        return [], 0
    return _table_lines(msg, text, header, body, offs[last] + len(lines_[last]))


_HEAD_CELL = [r"sr\.?(?:\s*no\.?)?", r"क्र\.?|अ\.क्र\.?|क्रमांक", _COLS["item"], r"hsn", _COLS["qty"], _COLS["unit"], _COLS["rate"], r"gst%?"]


def _table_lines(msg: InboundMessage, text: str, header: list[str], body: list[list[tuple[str, int, int]]], end: int) -> tuple[list[QuoteLine], int]:
    col = {}
    for k, rx in _COLS.items():
        for j, h in enumerate(header):
            if re.search(rx, h, re.IGNORECASE):
                col.setdefault(k, j)
    if "item" not in col or "rate" not in col:
        return [], 0
    out: list[QuoteLine] = []
    for cells in body:
        if len(cells) <= max(col.values()):
            continue

        def at(k, cells=cells):
            c = cells[col[k]] if k in col else None
            return (c[0], c[1], c[2]) if c else ("", 0, 0)

        name, ns, ne = at("item")
        rate_t, rs, _re = at("rate")
        rate = next(iter(parse_numbers(rate_t)), None)
        if not name or rate is None:
            continue
        ql = QuoteLine(f"{msg.msg_id}-q{len(out) + 1}", msg.supplier_id, name, extracted_by="regex")
        ql.spans["raw_item"] = _span(msg.msg_id, text, ns, ne)
        ql.rate = rate.value
        ql.spans["rate"] = _span(msg.msg_id, text, rs + rate.start, rs + rate.end)
        unit_t, _us, _ue = at("unit")
        u = unit_of(unit_t) or (
            "tonne" if re.fullmatch(r"mt|m\.t\.?", unit_t.strip(), re.IGNORECASE) else None
        )
        ql.rate_unit = u
        qty_t, qs, _qe = at("qty")
        q = next(iter(parse_numbers(qty_t)), None)
        if q is not None:
            ql.qty, ql.qty_unit = q.value, u
            ql.spans["qty"] = _span(msg.msg_id, text, qs + q.start, qs + q.end)
        gst_t, gs, _ge = at("gst")
        g = next(iter(parse_numbers(gst_t)), None)
        if g is not None:
            ql.gst_rate = g.value / 100
            ql.spans["gst_rate"] = _span(msg.msg_id, text, gs + g.start, gs + g.end)
        if gst_t.strip():  # "18 extra", "GST extra", "included": the cell also says whether the rate has GST in it
            from molbhav.intake.extract import _GST_EXTRA, _GST_INCL

            if _GST_INCL.search(gst_t):
                ql.gst_included = True
            elif _GST_EXTRA.search(gst_t):
                ql.gst_included = False
            if ql.gst_included is not None:
                ql.spans["gst_included"] = _span(msg.msg_id, text, gs, gs + len(gst_t))
        gm = _GRADE.search(name)
        if gm:
            ql.grade = re.sub(r"\s+", "", gm.group()).upper()
        out.append(ql)
    return out, end


_FE = re.compile(r"(?:\bf\s?e\b|फे|फ़े)\s*-?\s*(.{0,32})", re.IGNORECASE)
_CEM_GRADE_NUM = re.compile(r"(.{0,16}?)\s*(?:grade|ग्रेड)", re.IGNORECASE)


FUZZY_FIELDS = ("rate", "qty", "freight_amount", "loading_amount", "advance_pct", "credit_days")


def extract_rules(
    msg: InboundMessage, catalogue: list[Item] | dict[str, Item], index: AliasIndex | None = None
) -> list[QuoteLine]:
    """Voice transcripts are read with tolerant number-word matching (whisper misspells Hindi and
    Marathi number words); a value read that way is listed in `ql.spans["_fuzzy"]["fields"]` so the
    agent can confirm it in writing instead of trusting it."""
    voice = msg.kind == "voice"
    with tolerant_numbers(voice):
        lines = _extract_rules(msg, catalogue, index)
        if voice:
            text = msg.text or msg.raw_text or ""
            fuzzy = {n.start for n in parse_numbers(text) if n.fuzzy}
            for ql in lines:
                fields = [
                    f for f in FUZZY_FIELDS if f in ql.spans and ql.spans[f]["start"] in fuzzy
                ]
                if fields:
                    ql.spans["_fuzzy"] = {"fields": fields}
    return lines


def spoken_grade(seg: str) -> str | None:
    """'Fe500D', 'फे पाँच सौ डी', 'F E five hundred D', 'तिरपन ग्रेड' -> 'Fe500D' / 'OPC53'."""
    m = _FE.search(seg)
    if m:
        ns = parse_numbers(m.group(1))
        if ns and ns[0].value in (415, 500, 550, 600):
            tail = m.group(1)[ns[0].end :].strip().lower()
            return f"Fe{int(ns[0].value)}" + (
                "D" if tail[:1] == "d" or tail.startswith("डी") else ""
            )
    for m in _CEM_GRADE_NUM.finditer(seg):
        ns = parse_numbers(m.group(1)[-14:])
        if ns and ns[-1].value in (43, 53):
            return f"OPC{int(ns[-1].value)}"
    return None


def _extract_rules(
    msg: InboundMessage, catalogue: list[Item] | dict[str, Item], index: AliasIndex | None = None
) -> list[QuoteLine]:
    text = msg.text or msg.raw_text or ""
    if not text.strip():
        return []
    ix = index or AliasIndex(catalogue)
    table, tend = extract_table(msg, text)
    if table:
        for ql in table:
            _terms(ql, text, tend, len(text), msg)
            if ql.advance_pct is None and _ON_DELIVERY.search(text[tend:]):
                ql.advance_pct, ql.credit_days = 0.0, 0
        return table
    hits = ix.find(text)
    nums = parse_numbers(text)
    if not hits:
        windows = [(0, len(text), None)]
    else:
        windows = [
            (h[0] if k else 0, hits[k + 1][0] if k + 1 < len(hits) else len(text), h)
            for k, h in enumerate(hits)
        ]
    out: list[QuoteLine] = []
    for k, (lo, hi, hit) in enumerate(windows):
        seg_nums = [n for n in nums if lo <= n.start < hi]
        skip = [(hit[0], hit[1])] if hit else []
        raw = text[hit[0] : hit[1]] if hit else ""
        ql = QuoteLine(f"{msg.msg_id}-q{k + 1}", msg.supplier_id, raw, extracted_by="regex")
        if hit:
            ql.spans["raw_item"] = _span(msg.msg_id, text, hit[0], hit[1])
            skus = ix.by_alias[hit[2]]
            if len(skus) == 1:
                it = ix.items[next(iter(skus))]
                ql.brand, ql.grade = it.brand, it.grade
        rate = _rate_candidate(text, seg_nums, skip)
        if rate:
            ql.rate = rate.value
            ql.spans["rate"] = _span(msg.msg_id, text, rate.start, rate.end)
            after = text[rate.end : rate.end + 30]
            m = re.search(
                r"(?:per|प्रति|/|ka|का|चा|की|ची|के)\s*(\S+)|^\s*(?:rs\.?|रुपये|रुपए|₹)?\s*(\S+)",
                after,
                re.IGNORECASE,
            )
            ql.rate_unit = unit_of(m.group(0)) if m else None
            if ql.rate_unit is None:
                ql.rate_unit = unit_of(after)
            if ql.rate_unit is None:  # "प्रती बॅग दर: ₹५२१", "per bag rate Rs 521": the unit comes before the number
                mb = re.search(r"(?:per|प्रति|प्रती|हर)\s+(\S+)[^\n]{0,8}$", text[max(0, rate.start - 24) : rate.start], re.IGNORECASE)
                ql.rate_unit = unit_of(mb.group(1)) if mb else None
            # a quantity: a number followed by a unit and not the rate
        for n in seg_nums:
            if n is rate or any(a <= n.start < b for a, b in skip):
                continue
            after = text[n.end : n.end + 12]
            before = text[max(0, n.start - 8) : n.start]
            if (
                ql.qty is None
                and unit_of(after)
                and not _PER_BEFORE.search(before)
                and not n.money_marked
                and not _AFTER_NON_RATE.match(after)
                and not _PER_AFTER.match(after)  # "54,900 per ton" is a rate, not a quantity
                and not _PACK.match(after)  # "50 kg bag" is the pack size, not how many bags
                and not (unit_of(after) == "kg" and ql.rate_unit == "bag")  # "50 kg ... Rs 551 / bag": pack size again
                and not _CONTEXT_NON_RATE.search(text[max(0, n.start - 16) : n.start])
            ):
                ql.qty, ql.qty_unit = n.value, unit_of(after)
                ql.spans["qty"] = _span(msg.msg_id, text, n.start, n.end)
        seg = text[lo:hi] if len(windows) > 1 else text
        off = lo if len(windows) > 1 else 0
        if ql.qty is None and ql.rate is not None:  # "बॅग 200", "bags: 200": a count after the word
            mq = re.search(r"(?:bags?|बॅग|बैग|बोरी)\s*[:\-]?\s*(\d+)\b(?!\s*(?:kg|किलो))", seg, re.IGNORECASE)
            g = 1
            if not mq:
                mq, g = re.search(r"(\d+)\s*(?:bags?|बॅग|बैग|बोरी)(?!\s*\S*\s*(?:kg|किलो))", seg, re.IGNORECASE), 1
            if mq and not _PACK.match(seg[mq.end(g) :]):
                ql.qty, ql.qty_unit = float(mq.group(g)), "bag"
                ql.spans["qty"] = _span(msg.msg_id, text, off + mq.start(g), off + mq.end(g))
        _terms(ql, text, off, off + len(seg), msg)
        sg = spoken_grade(seg)
        if sg and (ql.grade is None or sg.startswith("OPC")):
            ql.grade = sg
        if ql.grade is None:
            g = _GRADE.search(seg)
            if g:
                ql.grade = re.sub(r"\s+", "", g.group()).upper().replace("-", "")
                ql.spans["grade"] = _span(msg.msg_id, text, off + g.start(), off + g.end())
        if ql.advance_pct is None and _ON_DELIVERY.search(seg):
            ql.advance_pct, ql.credit_days = 0.0, 0
        v = _VALID.search(seg)
        if v:
            ql.valid_until = resolve_date(v.group(1), msg.ts)
        if ql.rate is not None or ql.raw_item:
            out.append(ql)
    if len(out) > 1:  # terms stated once for the whole message ("GST alag" in a footer line)
        glob = QuoteLine("g", msg.supplier_id, "")
        _terms(glob, text, 0, len(text), msg)
        for ql in out:
            for f in ("gst_included", "gst_rate", "freight", "credit_days", "advance_pct",
                      "loading_amount", "valid_until"):  # fmt: skip
                if getattr(ql, f) is None and getattr(glob, f) is not None:
                    setattr(ql, f, getattr(glob, f))
    return out
