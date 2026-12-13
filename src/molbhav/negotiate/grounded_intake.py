"""`full` config reading: sie transcribes (whisper, OCR, docling) and tags intent and matches the
item; the frontier model extracts the typed fields from the text sie produced; code then checks
that every extracted value is grounded in that text. An ungrounded value is dropped, which makes
the field unknown, which the agent asks about. sie's rule extractor fills gaps and cross-checks."""

from __future__ import annotations

import re
from dataclasses import fields

from molbhav.contracts import InboundMessage, QuoteLine

EPS = 0.01
UNIT_WORDS = {
    "tonne": ["tonne", "tonnes", "ton", "tons", "mt", "m.t", "m.t.", "टन", "टॅन", "मेट्रिक"],
    "kg": ["kg", "kgs", "kilo", "kilogram", "किलो", "किग्रा", "के.जी"],
    "quintal": ["quintal", "क्विंटल", "क्विण्टल"],
    "piece": ["piece", "pieces", "pcs", "pc", "nos", "नग", "पीस"],
    "rod": ["rod", "rods", "सळई", "छड़"],
    "bundle": ["bundle", "बंडल", "गठ्ठा", "बण्डल"],
    "bag": ["bag", "bags", "बैग", "बॅग", "गोणी", "गोण"],
    "brass": ["brass", "ब्रास"],
    "cft": ["cft", "cubic feet", "सीएफटी"],
    "litre": ["litre", "liter", "ltr", "लीटर"],
}
GST_WORD = re.compile(r"gst|g\.s\.t|जीएसटी|जी\.एस\.टी|tax|टॅक्स|टैक्स", re.IGNORECASE)
GST_IN = re.compile(
    r"includ|incl|inclusive|सहित|धरून|धरलेला|समेत|शामिल|सामील|समाविष्ट|समावेश|samavesh|samaavesh|"
    r"samavisht|sahit|dharun|dharla|dharle|dharlel|shamil|shaamil|with gst|all[- ]in|"
    r"सह(?![\u093e-\u094d\u0902\u0903])", re.IGNORECASE)
GST_OUT = re.compile(
    r"extra|alag|अलग|वेगळ|vegla|vegle|vegali|vegal|plus|\+|separate|ऊपर|upar|additional|exclusive|excl",
    re.IGNORECASE)
FREIGHT_WORD = re.compile(r"freight|bhada|bhaada|bhade|भाड़ा|भाडा|भाडं|भाडे|delivery|pohoch|पोहच|डिलीवरी|पोहोच|transport|"
                          r"gaadi|vehicle|godown|गोदाम|गोडाउन|pickup|pick up|uthana|उठाना|न्यावं|"
                          r"ex[- ]works|loading", re.IGNORECASE)
FREIGHT_IN = re.compile(
    r"free|includ|incl|सहित|फ्री|मोफत|mofat|धरून|dharun|samavesh|समावेश|sahit|delivered|site tak|पोहोच",
    re.IGNORECASE)
FREIGHT_OUT = re.compile(
    r"extra|alag|अलग|वेगळ|vegla|vegle|vegali|actual|jitna|जो लगेगा|जसं लागेल|separate|ऊपर", re.IGNORECASE)
FREIGHT_PICKUP = re.compile(r"godown|गोदाम|गोडाउन|uthana|उठाना|न्यावं|pickup|pick up|ex[- ]works",
                            re.IGNORECASE)
CREDIT_WORD = re.compile(r"credit|udhaar|udhar|उधार|उधारी|क्रेडिट|din|दिन|days|baad|बाद", re.IGNORECASE)
ADV_WORD = re.compile(r"advance|एडवांस|अॅडव्हान्स|अडवान्स|पेशगी", re.IGNORECASE)
DATE_HINT = re.compile(r"\d|kal|aaj|parso|कल|आज|परसों|उद्या|आज|monday|tuesday|wednesday|thursday|"
                       r"friday|saturday|sunday|somvar|mangal|budh|guru|shukra|shani|ravi|"
                       r"सोमवार|शुक्रवार|शनिवार|रविवार|friday", re.IGNORECASE)
NUM_FIELDS = ("qty", "rate", "freight_amount", "loading_amount", "advance_pct", "credit_days")


_DEV = str.maketrans("०१२३४५६७८९", "0123456789")
_DIGITS = re.compile(r"[0-9०-९][0-9०-९,]*(?:\.[0-9०-९]+)?")
WORD_FIELDS = ("rate_unit", "qty_unit", "gst_included", "freight")


def digit_stream(text: str) -> list[float]:
    """Numbers written as digits (Latin or Devanagari); no number words."""
    out = []
    for t in _DIGITS.findall(text):
        try:
            out.append(float(t.translate(_DEV).replace(",", "")))
        except ValueError:
            pass
    return out


def is_image_input(m: InboundMessage) -> bool:
    """A photo, or a PDF whose text layer is (nearly) empty so it was read by OCR."""
    return m.kind == "photo" or (m.kind == "pdf" and len((m.text or "").strip()) < 200)


def lenient(m: InboundMessage) -> bool:
    """Voice, photo and scanned PDF: the reading itself is noisy, so grounding is by digits and
    agreement, not by word cues. Typed text and text-layer PDFs keep the full check."""
    return m.kind == "voice" or is_image_input(m)


def ground_lenient(line: QuoteLine, text: str, other: QuoteLine | None,
                   confusable: bool = False) -> list[str]:
    """Numbers must be in the digit stream; word fields (unit, GST flag, freight) survive only if
    sie's rule reader says the same, otherwise they become unknown and are asked in writing."""
    nums = digit_stream(text)
    dropped: list[str] = []

    def drop(f: str) -> None:
        if getattr(line, f) is not None:
            setattr(line, f, None)
            dropped.append(f)

    fuzzy_ok: list[str] = []
    for f in NUM_FIELDS:
        v = getattr(line, f)
        if v is not None and not any(abs(float(v) - n) <= EPS for n in nums):
            if confusable:  # OCR confusables ("SS,400" for 55,400): usable to compare, never to accept
                from molbhav.intake.digits import grounds

                found, fuzzy = grounds(float(v), text)
                if found and fuzzy:
                    fuzzy_ok.append(f)
                    continue
            drop(f)
    if fuzzy_ok:
        line.spans["_confusable"] = {"fields": fuzzy_ok}
    if line.gst_rate is not None and not any(abs(line.gst_rate * 100 - n) <= EPS for n in nums):
        drop("gst_rate")
    for f in WORD_FIELDS:
        v = getattr(line, f)
        if v is not None and (other is None or getattr(other, f) != v):
            drop(f)
    if line.rate is None:
        drop("rate_unit")
    if line.freight is None:
        drop("freight_amount")
    unverified = [f for f in dropped if f in NUM_FIELDS]
    if unverified:  # the agent must not treat these as 'not stated': they were stated, unreadably
        line.spans["_unverified"] = unverified
    return dropped


def _numbers(text: str) -> list[float]:
    from molbhav.intake.numbers import parse_numbers

    return [n.value for n in parse_numbers(text)]


def _has_unit(text: str, unit: str) -> bool:
    low = text.lower()
    return any(re.search(rf"(?<![a-z]){re.escape(w)}(?![a-z])", low) if w.isascii() else w in low
               for w in UNIT_WORDS.get(unit, [unit]))


def _near(word: re.Pattern, cue: re.Pattern, text: str, before: int = 30, after: int = 40) -> bool:
    """`cue` appears close to a `word` match (so "GST alag" is not read as "freight alag")."""
    for m in word.finditer(text):
        if cue.search(text[max(0, m.start() - before): m.end() + after]):
            return True
    return False


def ground(line: QuoteLine, text: str) -> list[str]:
    """Drop (set to None) every field of `line` not supported by `text`. Returns what was dropped."""
    nums = _numbers(text)
    dropped: list[str] = []

    def drop(f: str) -> None:
        if getattr(line, f) is not None:
            setattr(line, f, None)
            dropped.append(f)

    for f in NUM_FIELDS:
        v = getattr(line, f)
        if v is not None and not any(abs(float(v) - n) <= EPS for n in nums):
            drop(f)
    if line.advance_pct is not None and not ADV_WORD.search(text):
        drop("advance_pct")
    if line.credit_days is not None and not CREDIT_WORD.search(text):
        drop("credit_days")
    for f in ("rate_unit", "qty_unit"):
        u = getattr(line, f)
        if u is not None and not _has_unit(text, u):
            drop(f)
    if line.rate is None:
        drop("rate_unit")
    if line.gst_included is not None:
        cue = GST_IN if line.gst_included else GST_OUT
        if not GST_WORD.search(text) or not _near(GST_WORD, cue, text):
            drop("gst_included")
    if line.gst_rate is not None and not any(abs(line.gst_rate * 100 - n) <= EPS for n in nums):
        drop("gst_rate")
    if line.freight is not None:
        ok = FREIGHT_WORD.search(text) and (
            (line.freight == "included" and _near(FREIGHT_WORD, FREIGHT_IN, text))
            or (line.freight in ("extra_fixed", "extra_actual")
                and _near(FREIGHT_WORD, FREIGHT_OUT, text))
            or (line.freight == "buyer_pickup" and FREIGHT_PICKUP.search(text)))
        if not ok:
            drop("freight")
    if line.freight is None:
        drop("freight_amount")
    for f in ("delivery_date", "valid_until"):
        if getattr(line, f) and not DATE_HINT.search(text):
            drop(f)
    if line.raw_item and line.raw_item.lower() not in text.lower():
        line.raw_item = ""  # not a quote of the message: the matcher is asked with the text
    return dropped


SPAN_FIELDS = ("rate", "qty", "freight_amount", "loading_amount", "advance_pct", "credit_days")


def record_spans(lines, m: InboundMessage, text: str) -> None:
    """FH16: where each numeric value sits in the message text, `spans[field] = {msg_id, start, end, text}`, found by
    the same digit match the grounding step uses; then sie's evidence.attach adds the carrier from the cached layout."""
    toks = []
    for mt in _DIGITS.finditer(text or ""):
        try:
            toks.append((float(mt.group().translate(_DEV).replace(",", "")), mt.start(), mt.end(), mt.group()))
        except ValueError:
            pass
    for ln in lines:
        used: set[int] = set()
        for f in SPAN_FIELDS:
            v = getattr(ln, f, None)
            if v is None or isinstance(ln.spans.get(f), dict) and "start" in ln.spans[f]:
                continue
            for i, (n, a, b, t) in enumerate(toks):
                if i not in used and abs(float(v) - n) <= EPS:
                    used.add(i)
                    ln.spans[f] = {"msg_id": m.msg_id, "start": a, "end": b, "text": t}
                    break
    from molbhav.intake import evidence

    evidence.attach(lines, m)


class GroundedIntake:
    """sie reads and matches; the frontier extracts; code grounds. `report[msg_id]` says what was
    dropped or disagreed, for the audit log."""

    def __init__(self, sie_intake, frontier):
        self.sie, self.frontier, self.report = sie_intake, frontier, {}
        self.parallel = False  # live sessions switch this on
        self.fill_missing = None  # live sessions set the catalogue: restore dropped fields from the rules reader
        self.context_item = None  # live sessions set the enquired item's name: a rate reply that omits it is read with it

    @property
    def tokens_in(self):
        return self.frontier.tokens_in

    @property
    def tokens_out(self):
        return self.frontier.tokens_out

    @property
    def negotiating(self):
        return getattr(self.sie, "negotiating", None)

    @negotiating.setter
    def negotiating(self, v):
        self.sie.negotiating = v

    def read(self, m: InboundMessage) -> InboundMessage:
        return self.sie.read(m)

    def read_text(self, m: InboundMessage) -> InboundMessage:
        return self.sie.read_text(m) if hasattr(self.sie, "read_text") else self.sie.read(m)

    def note_turn(self, m: InboundMessage, negotiating: bool) -> None:
        if getattr(self.frontier, "combined", False):
            self.frontier.note_turn(m.msg_id, negotiating)

    def tag_intent(self, m: InboundMessage, negotiating: bool | None) -> InboundMessage:
        if getattr(self.frontier, "combined", False) and m.kind == "text" and m.intent is None:
            got = self.frontier.wait_intent(m.msg_id)
            if got:  # the combined call already classified this reply: no second chat call
                m.intent = got
                return m
        return self.sie.tag_intent(m, negotiating) if hasattr(self.sie, "tag_intent") else m

    def extract(self, m: InboundMessage) -> list[QuoteLine]:
        text = m.text or m.raw_text or ""
        rep: dict = {"dropped": [], "filled_from_sie": [], "disagreements": [], "errors": []}
        noisy = lenient(m)
        images = [m.raw_path] if is_image_input(m) and m.raw_path else None
        sie_job = None
        lazy_sie = self.parallel and getattr(self.frontier, "cascade", False) and m.kind == "text" and not noisy
        if self.parallel and not lazy_sie:  # sie's rule reader and the frontier model do not need each other
            import contextvars
            from concurrent.futures import ThreadPoolExecutor

            pool = ThreadPoolExecutor(max_workers=1)
            sie_job = pool.submit(contextvars.copy_context().run, self.sie.extract, m)
            pool.shutdown(wait=False)
        try:
            lines = (self.frontier.extract_text(m, text, images=images) if images
                     else self.frontier.extract_text(m, text))
        except Exception as exc:  # noqa: BLE001  # frontier down or unparseable: sie is the fallback
            rep["errors"].append(f"frontier: {type(exc).__name__}: {exc}"[:200])
            lines = []
        if lazy_sie and self.frontier.last.get(m.msg_id, {}).get("answered_by") == "gemma":
            sie_job, sie_lines = None, []  # Gemma's read passed the cascade's checks: no second Serverless read
            rep["rules_reader"] = "skipped (cascade trusted Gemma)"
        else:
            sie_lines = None
        try:
            if sie_lines is None:
                sie_lines = sie_job.result() if sie_job else self.sie.extract(m)
        except Exception as exc:  # noqa: BLE001
            rep["errors"].append(f"sie: {type(exc).__name__}: {exc}"[:200])
            sie_lines = []
        if m.intent is None and self.frontier.intents.get(m.msg_id):
            m.intent = self.frontier.intents[m.msg_id]  # debug runs without sie's intent model
        for ln in lines:
            ln.sku = None  # matching stays with sie
            if noisy:
                rep["dropped"] += [f"{ln.quote_line_id}:{f}" for f in
                                   ground_lenient(ln, text, sie_lines[0] if sie_lines else None,
                                                  confusable=m.kind != "voice")]
            else:
                rep["dropped"] += [f"{ln.quote_line_id}:{f}" for f in ground(ln, text)]
        casc = getattr(self.frontier, "last", {}).get(m.msg_id)
        if casc:
            rep["cascade"] = casc  # which reader answered and why the frontier model was asked
        rep["mode"] = "lenient" if noisy else "strict"
        rep["image_read"] = bool(images)
        if not lines:
            lines = sie_lines
            rep["filled_from_sie"].append("all (frontier gave no line)")
        if not lines and self.context_item and m.kind == "text" and re.search(r"\d{3}", text):
            # a reply in a one-item thread that states a rate without naming the item ("aaj ka rate 56,700 per
            # tonne"): read it again with the enquired item in front, grounded against the supplier's own words
            try:
                ctx = self.frontier.extract_text(m, f"{self.context_item}: {text}")
            except Exception as exc:  # noqa: BLE001
                ctx = []
                rep["errors"].append(f"context read: {type(exc).__name__}: {exc}"[:160])
            for ln in ctx:
                ln.sku = None
                rep["dropped"] += [f"{ln.quote_line_id}:{f}" for f in ground(ln, text)]
                ln.raw_item = ln.raw_item or self.context_item  # the item is the thread's, not the supplier's words
            if ctx:
                lines = ctx
                rep["context_item"] = self.context_item
        if lines and sie_lines and lines is not sie_lines:
            s0, f0 = sie_lines[0], lines[0]
            for f in fields(QuoteLine):
                if f.name in ("quote_line_id", "supplier_id", "spans", "extracted_by", "sku",
                              "raw_item", "match_score", "match_margin"):
                    continue
                a, b = getattr(f0, f.name), getattr(s0, f.name)
                if noisy and f.name in WORD_FIELDS and a is None:
                    continue  # unverified words are asked about, not filled from one reader
                if a is None and b is not None:
                    setattr(f0, f.name, b)
                    rep["filled_from_sie"].append(f.name)
                    sz = s0.spans.get("_fuzzy")
                    if isinstance(sz, dict) and f.name in sz.get("fields", []):
                        cur = f0.spans.setdefault("_fuzzy", {"fields": []})
                        cur["fields"] = [*cur.get("fields", []), f.name]  # unconfirmed number
                elif a is not None and b is not None and a != b:
                    rep["disagreements"].append(f"{f.name}: frontier {a!r} vs sie {b!r}")
        if self.fill_missing is not None and lines:
            rep["filled_by_rules"] = self._fill_missing(lines, m)
        try:
            record_spans(lines, m, text)
        except Exception as exc:  # noqa: BLE001  (evidence for the inspector is never worth a failed read)
            rep["errors"].append(f"spans: {type(exc).__name__}: {exc}"[:160])
        self.report[m.msg_id] = rep
        return lines

    def _fill_missing(self, lines, m) -> list[dict]:
        """sie's `fill_missing`: unit, freight, GST, credit the frontier dropped but the text
        states, restored by the rules reader (grounded in words, never overwriting)."""
        from molbhav.intake.cascade import FILL_FIELDS, fill_missing

        try:
            rows = [{"rate": ln.rate, "raw_item": ln.raw_item, **{f: getattr(ln, f, None) for f in FILL_FIELDS}}
                    for ln in lines]
            rows, filled = fill_missing(rows, m, self.fill_missing)
        except Exception as exc:  # noqa: BLE001  # the rules reader failing never blocks a turn
            return [{"error": f"{type(exc).__name__}: {exc}"[:160]}]
        for ln, row in zip(lines, rows, strict=True):
            for f in FILL_FIELDS:
                if getattr(ln, f, None) is None and row.get(f) is not None:
                    setattr(ln, f, row[f])
        return filled


class PassthroughSie:
    """Debug stand-in for sie's reading when SIE is down: text passes through, nothing else."""

    def read(self, m: InboundMessage) -> InboundMessage:
        return m

    def extract(self, m: InboundMessage) -> list[QuoteLine]:
        return []
