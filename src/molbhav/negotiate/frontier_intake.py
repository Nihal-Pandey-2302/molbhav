"""`no_sie` config: the frontier model does reading, extraction, matching and intent in one call
per supplier message. Voice/photo/PDF still need transcription; that goes through sie's `read`
(documented as the one SIE call this config keeps)."""

from __future__ import annotations

import json
import re
import threading

from molbhav.contracts import InboundMessage, Item, MatchResult, QuoteLine

SYSTEM = """Read one supplier WhatsApp message (Hindi, Marathi, Hinglish or English) for a buyer
and return ONE JSON object only:
{"intent": "quote|counter|accept|refuse|question|other",
 "lines": [{"raw_item": "...", "sku": "<catalogue sku or null if not confident>", "qty": number|null,
 "qty_unit": "kg|tonne|quintal|piece|rod|bundle|bag|brass|cft|litre"|null, "rate": number|null,
 "rate_unit": same units|null, "gst_included": true|false|null, "gst_rate": number|null,
 "freight": "included|extra_fixed|extra_actual|buyer_pickup"|null, "freight_amount": number|null,
 "loading_amount": number|null, "advance_pct": number|null, "credit_days": number|null,
 "delivery_date": "YYYY-MM-DD"|null, "valid_until": "YYYY-MM-DD"|null}]}
Use null for anything the message does not state. Never guess GST or freight. Pick sku only from
the catalogue given; null when unsure."""


SYSTEM_FIELDS = """Read one supplier WhatsApp message (Hindi, Marathi, Hinglish or English) for a buyer
and return ONE JSON object only:
{"intent": "quote|counter|accept|refuse|question|other",
 "lines": [{"raw_item": "<the item words as written>", "qty": number|null,
 "qty_unit": "kg|tonne|quintal|piece|rod|bundle|bag|brass|cft|litre"|null, "rate": number|null,
 "rate_unit": same units|null, "gst_included": true|false|null, "gst_rate": number|null,
 "freight": "included|extra_fixed|extra_actual|buyer_pickup"|null, "freight_amount": number|null,
 "loading_amount": number|null, "advance_pct": number|null, "credit_days": number|null,
 "delivery_date": "YYYY-MM-DD"|null, "valid_until": "YYYY-MM-DD"|null}]}
Use null for anything the message does not state. Never guess GST or freight. Numbers and units
must be copied from the message."""


class FrontierIntake:
    def __init__(self, backend, catalogue: dict[str, Item], read_fn=None):
        self.backend, self.catalogue, self._read, self._cache = backend, catalogue, read_fn, {}
        self.intents: dict = {}
        self.tokens_in = self.tokens_out = 0

    def read(self, m: InboundMessage) -> InboundMessage:
        if m.kind != "text" and self._read is not None:
            m = self._read(m)  # transcription only
        text = m.text or m.raw_text or ""
        cat = "\n".join(f"{i.sku}: {i.name} ({i.unit}); aliases {', '.join(i.aliases)}"
                        for i in self.catalogue.values())
        r = self.backend.complete(SYSTEM, [{"role": "user",
                                            "content": f"CATALOGUE:\n{cat}\n\nMESSAGE:\n{text}"}])
        self.tokens_in += r.tokens_in
        self.tokens_out += r.tokens_out
        mm = re.search(r"\{.*\}", r.text, re.DOTALL)
        try:
            d = json.loads(mm.group(0)) if mm else {}
        except json.JSONDecodeError:
            d = {}
        m.text = text
        m.intent, m.intent_score, m.read_by = d.get("intent", "other"), None, m.read_by or "frontier"
        self._cache[m.msg_id] = d.get("lines", [])
        return m

    def extract_text(self, m: InboundMessage, text: str,
                     images: list[str] | None = None) -> list[QuoteLine]:
        """One frontier call on already-read text (the `full` config's field extraction). No
        catalogue in the prompt: matching to the catalogue is sie's job in `full`. For a photo or
        scanned PDF the image itself is attached and read alongside the (possibly garbled) OCR."""
        if images:
            r = self.backend.complete(
                SYSTEM_FIELDS + "\nThe message is an image, attached. Read it directly; the OCR "
                "text below may be garbled.", [{"role": "user", "content": f"OCR TEXT:\n{text}"}],
                images=images)
        else:
            r = self.backend.complete(SYSTEM_FIELDS, [{"role": "user", "content": text}])
        self.tokens_in += r.tokens_in
        self.tokens_out += r.tokens_out
        mm = re.search(r"\{.*\}", r.text, re.DOTALL)
        try:
            d = json.loads(mm.group(0)) if mm else {}
        except json.JSONDecodeError:
            d = {}
        self._cache[m.msg_id] = d.get("lines", [])
        self.intents[m.msg_id] = d.get("intent")
        return self.extract(m)

    def extract(self, m: InboundMessage) -> list[QuoteLine]:
        out = []
        for k, ln in enumerate(self._cache.get(m.msg_id, []), 1):
            ql = QuoteLine(f"{m.msg_id}-q{k}", m.supplier_id, ln.get("raw_item") or "",
                           extracted_by="frontier")
            for f, v in ln.items():
                if f != "raw_item" and hasattr(ql, f) and v is not None:
                    setattr(ql, f, v)
            if ql.sku not in self.catalogue:
                ql.sku = None
            out.append(ql)
        return out

    def match(self, raw_item: str, catalogue) -> MatchResult:  # already matched in the same call
        return MatchResult(raw_item, None, None, None, reason="frontier left it unmatched")


_PATCH = threading.Lock()


class CascadeFrontier:
    """F3: sie's SIE-first reader in front of the frontier model. Gemma on SIE reads the fields of a text or PDF
    message and the frontier model answers only when the cascade doubts it (`trust_reasons`) or Serverless fails.
    Photos and voice go straight to the frontier path, as before. `last[msg_id]` = {answered_by, reasons} and each
    line's `extracted_by` says who read it, for the inspector."""

    cascade = True

    def __init__(self, frontier: FrontierIntake):
        self.f = frontier
        self.last: dict[str, dict] = {}
        self._cur: dict = {}
        self._reader = None
        self.combined = False  # FS23: Gemma's one call answers intent and fields together (setting combined_read)
        self._intent: dict[str, str] = {}
        self._events: dict[str, threading.Event] = {}
        self._neg: dict[str, bool] = {}
        self._text_msg: dict[str, str] = {}
        self._orig_extract = None
        self.errors: list[dict] = []  # every cascade fallback, never silent: persisted as audit `cascade_error`

    def note_turn(self, msg_id: str, negotiating: bool) -> None:
        self._neg[msg_id] = bool(negotiating)

    def _event(self, msg_id: str) -> threading.Event:
        return self._events.setdefault(msg_id, threading.Event())

    def wait_intent(self, msg_id: str, timeout: float = 25.0) -> str | None:
        """The intent the combined call returned for this message, or None (the separate intent call then runs)."""
        self._event(msg_id).wait(timeout)
        return self._intent.get(msg_id)

    def _gemma_extract(self, text: str, **kw):
        """Stands in for gemma_extract.extract_text inside the cascade reader: with `combined`, one call gives
        the intent too; a failure raises ChatUnavailable like the separate call (the cascade then asks the frontier)."""
        if not self.combined:
            return self._orig_extract(text, **kw)
        from molbhav.intake.turn_combined import read_combined

        mid = self._text_msg.get(text)
        intent, lines, dropped = read_combined(text, bool(self._neg.get(mid, False)))
        from molbhav.intake.gemma_extract import fix_years

        fix_years(lines, text, kw.get("ref"))  # a date without a year takes the message's year (sie's rule), as the separate read does
        if mid:
            self._intent[mid] = intent
            self._event(mid).set()
        return lines, dropped

    def _make_reader(self):
        """sie's make_cascade_reader binds gemma_extract.extract_text once, at construction: it is bound to ours here
        (briefly, under a lock) so the combined call can answer inside the cascade without changing sie's code."""
        from molbhav.intake import cascade
        from molbhav.intake import gemma_extract as ge

        with _PATCH:
            self._orig_extract = ge.extract_text
            ge.extract_text = self._gemma_extract
            try:
                return cascade.make_cascade_reader(self._frontier_reader, catalogue=list(self.f.catalogue.values()))
            finally:
                ge.extract_text = self._orig_extract

    tokens_in = property(lambda self: self.f.tokens_in)
    tokens_out = property(lambda self: self.f.tokens_out)
    intents = property(lambda self: self.f.intents)
    catalogue = property(lambda self: self.f.catalogue)
    backend = property(lambda self: self.f.backend)

    def _frontier_reader(self, msg):
        imgs = self._cur.get("images")  # a photo falls back to the frontier with the picture, not only its OCR text
        if imgs:
            self.f.extract_text(msg, self._cur["text"], imgs)
        else:
            self.f.extract_text(msg, self._cur["text"])
        return list(self.f._cache.get(msg.msg_id, []))

    def extract_text(self, m, text: str, images: list[str] | None = None):
        # FA39: photos go through the cascade (Gemma first, frontier on doubt); voice stays on the frontier
        if m.kind == "voice" or (images and m.kind != "photo") or m.kind not in ("text", "pdf", "photo"):
            self.last[m.msg_id] = {"answered_by": "frontier", "reasons": [f"path:{m.kind}"]}
            lines = self.f.extract_text(m, text, images) if images else self.f.extract_text(m, text)
            return lines
        try:
            if self._reader is None:
                self._reader = self._make_reader()
            self._cur = {"text": text, "images": images}
            self._text_msg[m.text or m.raw_text or text] = m.msg_id
            out = self._reader(m)
            info = dict(getattr(self._reader, "last", {}) or {})
            self.last[m.msg_id] = {"answered_by": info.get("answered_by"), "reasons": info.get("reasons", []),
                                   # FA39b: names only, never values or text; what the cascade grounded against
                                   "gemma_dropped": sorted({str(d.get("field")) for d in info.get("dropped") or []}),
                                   "text_chars": len(text or "")}
            if info.get("answered_by") == "gemma":
                self.f._cache[m.msg_id] = out
                self.f.intents.pop(m.msg_id, None)
            lines = self.f.extract(m)
        except Exception as exc:  # noqa: BLE001  # the cascade failing never blocks a turn: the frontier path answers
            self.last[m.msg_id] = {"answered_by": "frontier", "reasons": [f"cascade_error:{type(exc).__name__}"[:60]]}
            self.errors.append({"msg_id": m.msg_id, "exception": type(exc).__name__, "message": str(exc)[:200]})
            return self.f.extract_text(m, text, images) if images else self.f.extract_text(m, text)
        done = self._event(m.msg_id)
        done.set()  # whoever waits for the combined intent is released even when the call failed
        for ln in lines:
            ln.extracted_by = "gemma_cascade" if self.last[m.msg_id]["answered_by"] == "gemma" else "frontier"  # type: ignore[assignment]
        return lines

    def extract(self, m):
        return self.f.extract(m)

    def match(self, raw_item, catalogue):
        return self.f.match(raw_item, catalogue)


def cascade_events(intake, msg_id: str) -> list[tuple[str, dict, str, str]]:
    """What to write to the audit log for one text/PDF turn read through the cascade: a `cascade` line saying who answered
    and why, and a `cascade_error` line (exception type, msg_id) when the cascade itself failed and the frontier model
    answered instead. Empty when the intake has no cascade. (tool, args, digest, policy) tuples."""
    fr = getattr(intake, "frontier", None)
    last = (getattr(fr, "last", None) or {}).get(msg_id)
    if not getattr(fr, "cascade", False) or not last:
        return []
    out = [("cascade", {"msg_id": msg_id, "answered_by": last.get("answered_by"), "reasons": last.get("reasons", []),
                        "gemma_dropped": last.get("gemma_dropped", []), "text_chars": last.get("text_chars")},
            f"read by {last.get('answered_by')}", "allow")]
    err = next((e for e in getattr(fr, "errors", []) if e["msg_id"] == msg_id), None)
    if err:
        out.append(("cascade_error", {"msg_id": msg_id, "exception": err["exception"], "message": err["message"]},
                    f"cascade failed ({err['exception']}); the frontier model read it instead", "deny"))
    return out


def cascade_counts(audit_rows) -> dict:
    """From audit events (dicts with tool/args): text/PDF turns read through the cascade, how many Gemma answered,
    how many cascade errors. Written to run.json / summary.json so a silent fallback shows."""
    turns = [r for r in audit_rows if r.get("tool") == "cascade"]
    return {"cascade_turns": len(turns),
            "cascade_gemma": sum(1 for r in turns if (r.get("args") or {}).get("answered_by") == "gemma"),
            "cascade_error": sum(1 for r in audit_rows if r.get("tool") == "cascade_error")}
