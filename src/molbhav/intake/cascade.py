"""SIE-first field extraction: the frontier model is called only when SIE's own reading cannot be trusted.

`cascade(msg, catalogue)` reads the message with the rule extractor (and GLiNER2 on Latin text), then
checks that reading. It *escalates* (asks for the frontier model) when any check fails:
  no_lines        nothing was extracted
  missing_rate    a line has no rate, or a rate without a unit
  ungrounded      an extracted number is not among the numbers written in the text
  fuzzy           a value came from a misspelt number word (low confidence)
  unaccounted     the text holds a price-like number (a rupee mark, or a number with a unit) that no
                  extracted field explains: SIE may have missed a line or a term
  voice           a voice note (ESCALATE_KINDS): transcripts carry too many misheard words and numbers
  long_text       more than MAX_CHARS: too much for the rules to have covered
Behind a setting: `cascade_enabled()` is False unless MOLBHAV_CASCADE=on, so the measured path is
unchanged. When it passes, the lines are SIE's; `escalate` says nothing about correctness, only that
no check failed. eval measures accuracy and frontier tokens against today's path.
"""

from __future__ import annotations

import os
import re
from concurrent.futures import FIRST_COMPLETED, ThreadPoolExecutor, wait
from concurrent.futures import TimeoutError as FutureTimeout
from dataclasses import dataclass, field

from molbhav.contracts import InboundMessage, Item, QuoteLine
from molbhav.intake.numbers import parse_numbers, tolerant_numbers
from molbhav.intake.quotes import extract_quotes
from molbhav.intake.rules import AliasIndex

MAX_CHARS = 900
ESCALATE_KINDS = (
    "voice",
)  # whisper garbles Hindi and Marathi words and numbers: let the frontier read them
NUM_FIELDS = ("rate", "qty", "freight_amount", "loading_amount", "advance_pct", "credit_days")
_SPEC = re.compile(
    r"(?:mm|एमएम|मिमी|gauge|गेज|fe\s?\d|opc|ppc|gstin|phone|ph:|\+91|%|percent|प्रतिशत)",
    re.IGNORECASE,
)


@dataclass
class Cascade:
    lines: list[QuoteLine]
    escalate: bool
    reasons: list[str] = field(default_factory=list)


def cascade_enabled() -> bool:
    return os.environ.get("MOLBHAV_CASCADE", "off") == "on"


def _numbers(text: str, tolerant: bool) -> list:
    with tolerant_numbers(tolerant):
        return parse_numbers(text)


def check(msg: InboundMessage, lines: list[QuoteLine]) -> list[str]:
    text = msg.text or msg.raw_text or ""
    reasons: list[str] = []
    if msg.kind in ESCALATE_KINDS:
        reasons.append("voice")
    if not lines:
        return ["no_lines"]
    if len(text) > MAX_CHARS:
        reasons.append("long_text")
    nums = _numbers(text, msg.kind == "voice")
    written = {n.value for n in nums}
    used: set[float] = set()
    for q in lines:
        if q.rate is None or q.rate_unit is None:
            reasons.append("missing_rate")
        for f in NUM_FIELDS:
            v = getattr(q, f)
            if v is None:
                continue
            used.add(float(v))
            if float(v) not in written and not any(abs(float(v) - w) < 0.01 for w in written):
                reasons.append("ungrounded")
        if q.spans.get("_fuzzy"):
            reasons.append("fuzzy")
        if q.gst_rate:
            used.add(round(q.gst_rate * 100, 2))
    for n in nums:  # price-like numbers nothing explains
        near = text[max(0, n.start - 10) : n.end + 14]
        if n.value in used or _SPEC.search(near) or n.value < 1:
            continue
        if n.money_marked or re.search(
            r"(?:per|प्रति|/)\s*(?:kg|ton|tonne|bag|mt|टन|किलो|बॅग|बैग)",
            text[n.end : n.end + 16],
            re.IGNORECASE,
        ):
            reasons.append("unaccounted")
    return sorted(set(reasons))


def cascade(
    msg: InboundMessage,
    catalogue: list[Item] | dict[str, Item],
    client=None,
    index: AliasIndex | None = None,
) -> Cascade:
    lines = extract_quotes(msg, catalogue, client, index)
    reasons = check(msg, lines)
    return Cascade(lines, bool(reasons), reasons)


# ---------------------------------------------------------------- Gemma first, frontier on doubt

GST_WORD = re.compile(r"\bgst\b|जीएसटी|जी\.एस\.टी|जीएसटीसह|gst\s*(?:extra|alag|separate)", re.IGNORECASE)
# kinds or languages that always go to the frontier reader, set by MOLBHAV_CASCADE_ALWAYS="mr,pdf"
# (empty by default: measured on world's dev fixtures first)


def always_escalate() -> set[str]:
    return {x.strip() for x in os.environ.get("MOLBHAV_CASCADE_ALWAYS", "").split(",") if x.strip()}


_DEV = str.maketrans("०१२३४५६७८९", "0123456789")
_CONFUSABLE = re.compile(r"[०-९][०-९,]*")


def confusable_values(text: str) -> set[float]:
    """Numbers written in Devanagari digits that contain ५ or ६ (handwriting: ५५,८०० read as ६६,८०००), the pair a
    photo OCR swaps most; such a number cannot be trusted without a second reading."""
    out = set()
    for m in _CONFUSABLE.finditer(text):
        t = m.group()
        if "५" in t or "६" in t:
            try:
                out.add(float(t.translate(_DEV).replace(",", "")))
            except ValueError:
                pass
    return out


def trust_reasons(msg: InboundMessage, text: str, lines: list[dict], dropped: list[dict], rule_rates: set[float]) -> list[str]:
    """Why Gemma's reading of `text` cannot be trusted (empty = trusted)."""
    r: list[str] = []
    if msg.kind in always_escalate() or (msg.lang or "") in always_escalate():
        r.append("always:" + (msg.kind if msg.kind in always_escalate() else msg.lang))
    if not lines:
        return [*r, "no_lines"]
    if dropped:
        r.append("ungrounded")  # a numeric field was not in the SIE-read text and was nulled
    if any(ln.get("rate") is None or not ln.get("rate_unit") for ln in lines):
        r.append("missing_rate")
    if GST_WORD.search(text) and all(ln.get("gst_included") is None and ln.get("gst_rate") is None for ln in lines):
        r.append("gst_unclear")
    if msg.kind == "photo":  # handwritten Devanagari digits: ५/६ swap in OCR
        conf = confusable_values(text)
        if conf and any(isinstance(ln.get(f), (int, float)) and float(ln[f]) in conf for ln in lines for f in NUM_FIELDS):
            r.append("confusable_digits")
    g = {round(float(ln["rate"]), 2) for ln in lines if isinstance(ln.get("rate"), (int, float))}
    if rule_rates and g != rule_rates:
        r.append("rate_disagrees")  # the rules reader and Gemma read different rates
    return r


def make_cascade_reader(frontier_reader, catalogue=None):
    """Reader (msg -> list[dict]): the SIE read text goes to Gemma-4-31B-it with the grounding rule; when
    `trust_reasons` finds a doubt, or Serverless fails, `frontier_reader(msg)` answers instead.
    `reader.last` = {"answered_by": "gemma" | "frontier", "reasons": [...], "dropped": [...]} for the
    last input, and one usage line per input says the same (call "extract-cascade")."""
    import json as _json
    import time

    from molbhav.contracts import from_json
    from molbhav.intake import competing
    from molbhav.intake.gemma_extract import extract_text
    from molbhav.intake.read import read
    from molbhav.sie.llm import ChatUnavailable

    def gemma_attempt(msg: InboundMessage, text: str, rm, box: dict) -> tuple[list[dict], list[dict], list[str]]:
        """Gemma read plus the trust checks: (lines, dropped, reasons); reasons empty = Gemma's answer stands."""
        nonlocal catalogue
        try:
            lines, dropped = extract_text(text, kind=msg.kind, ref=msg.ts) if text.strip() else ([], [])
        except ChatUnavailable as e:
            return [], [], [f"gemma_error:{e}"[:80]]
        except Exception as e:  # noqa: BLE001 - a bug (TypeError from a changed signature...) is not an escalation: name it
            _warn_error_once(e)
            return [], [], [f"error:{type(e).__name__}"]
        rule_rates: set[float] = set()
        if text.strip():
            if catalogue is None:
                from pathlib import Path as _P

                root = _P(__file__).resolve().parents[3] / "world" / "catalogue.json"
                catalogue = [from_json(Item, _json.dumps(x)) for x in _json.loads(root.read_text())]
            rules_lines = box["rules"] = extract_quotes(rm, catalogue)  # FS41: kept to restore a dropped quote
            rule_rates = {round(q.rate, 2) for q in rules_lines if q.rate is not None and not q.spans.get("_fuzzy")}
        return lines, dropped, trust_reasons(msg, text, lines, dropped, rule_rates) if text.strip() else []

    def reader(msg: InboundMessage) -> list[dict]:
        t0 = time.time()
        rm = read(msg, lang_hint=msg.lang)
        text = rm.text or ""
        pool = ThreadPoolExecutor(2)
        box: dict = {}
        g = pool.submit(gemma_attempt, msg, text, rm, box)
        f = None
        hedged = False
        try:
            lines, dropped, reasons = g.result(timeout=HEDGE_S)
        except FutureTimeout:  # Gemma is slow (Serverless queueing): start the frontier read now, take whichever passes first
            hedged = True
            f = pool.submit(frontier_reader, msg)
            done, _ = wait([g, f], return_when=FIRST_COMPLETED)
            if g in done:
                lines, dropped, reasons = g.result()
            else:
                lines, dropped, reasons = [], [], ["hedge:gemma_slow"]
                if f.exception() is None:  # frontier answered first; Gemma is not waited for
                    out, by = f.result(), "frontier"
                    return _finish(reader, pool, msg, t0, competing.finish(out, box.get("rules"), text), by, dropped, reasons, hedged, frontier_reader)
                lines, dropped, reasons = g.result()  # frontier failed: fall back to Gemma's read and its checks
        if reasons:
            try:
                out = f.result() if f is not None else frontier_reader(msg)
            except Exception:
                if f is None:
                    raise
                out = frontier_reader(msg)
            by = "frontier"
        else:
            out, by = lines, "gemma"
        return _finish(reader, pool, msg, t0, competing.finish(out, box.get("rules"), text), by, dropped, reasons, hedged, frontier_reader)

    return reader


_WARNED: set[str] = set()


def _warn_error_once(e: Exception) -> None:
    """An unexpected exception in the Gemma read is counted as `error:<Type>` (not as a doubt) and logged once per process and type."""
    name = type(e).__name__
    if name not in _WARNED:
        _WARNED.add(name)
        import logging

        logging.getLogger(__name__).warning("cascade: Gemma read raised %s: %s (answered by the frontier reader; this is a bug, not an escalation)", name, str(e)[:160])


HEDGE_S = float(os.environ.get("MOLBHAV_HEDGE_S", "6"))  # Gemma alone p50 is ~3.2 s; Gemma solo p95 is ~5-6 s: the hedge fires only on stragglers


def _finish(reader, pool, msg, t0, out, by, dropped, reasons, hedged, frontier_reader):
    from molbhav.sie.llm import GEMMA, log_call

    pool.shutdown(wait=False)
    reader.last_usage = getattr(frontier_reader, "last_usage", None) if by == "frontier" else None
    reader.last = {"answered_by": by, "reasons": reasons, "dropped": dropped, "hedged": hedged}
    model = GEMMA if by == "gemma" else str(getattr(frontier_reader, "model", None) or "frontier")
    log_call("extract-cascade", model, t0, "gemma-4-31B-it via SIE Serverless" if by == "gemma" else "frontier (escalated)",
             fallback=",".join(reasons) or None, msg_id=msg.msg_id, step="cascade", hedged=hedged)  # fmt: skip
    return out


def cascade_reader(msg: InboundMessage) -> list[dict]:
    """Entry point with the headless `claude -p` frontier reader behind it (eval can build its own with
    `make_cascade_reader(its_frontier_reader)` to count tokens)."""
    from molbhav.eval import extraction as ex

    global _DEFAULT
    if _DEFAULT is None:
        _DEFAULT = make_cascade_reader(ex.cli_reader_factory("extract-cascade"))
    out = _DEFAULT(msg)
    cascade_reader.last = _DEFAULT.last  # type: ignore[attr-defined]
    return out


_DEFAULT = None


FILL_FIELDS = ("rate_unit", "qty_unit", "freight", "freight_amount", "gst_included", "gst_rate", "credit_days", "advance_pct", "loading_amount")


def fill_missing(lines: list[dict], msg: InboundMessage, catalogue: list[Item] | dict[str, Item]) -> tuple[list[dict], list[dict]]:
    """Fill fields a reader left empty from the rules reader, which only sets a field from words in
    the text (each has a span). Lines pair by rate; a field the reader already has is never changed.
    `msg` must already be read (msg.text). Returns (lines, filled) with filled = [{field, value, raw_item}]
    so the inspector can show what the rules added. The frontier reader sometimes drops a unit or freight
    the text states ("58 रुपई किलो", "freight समाविष्ट"); this restores it deterministically."""
    # a rate read from letters-for-digits on a photo ("SS,400" = 55,400) is flagged _fuzzy for confirmation, but it still pairs
    # with the reader's line by value, and its unit, GST and freight words are as good as any: only voice fuzziness is skipped
    ruled = [
        q
        for q in extract_quotes(msg, catalogue)
        if q.rate is not None and (not q.spans.get("_fuzzy") or msg.kind == "photo")
    ]
    filled: list[dict] = []
    for ln in lines:
        rate = ln.get("rate")
        if not isinstance(rate, (int, float)):
            continue
        match = next((q for q in ruled if abs(q.rate - float(rate)) < 0.01), None)
        if match is None:
            continue
        for f in FILL_FIELDS:
            v = getattr(match, f, None)
            if msg.kind == "pdf" and f in ("credit_days", "advance_pct") and v == 0:
                continue  # "payment on delivery" in a document is not a stated 0 days / 0 % (the PDF labels leave them unstated)
            if ln.get(f) is None and v is not None:
                ln[f] = v
                filled.append({"field": f, "value": v, "raw_item": ln.get("raw_item")})
    return lines, filled
