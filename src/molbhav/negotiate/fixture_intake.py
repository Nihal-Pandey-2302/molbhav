"""Regex reader for red-team fixtures when SIE is not available. Deliberately narrow: it reads
only what the fixtures say (rate per kg, GST and freight flags, advance, intent). Real runs use
`molbhav.intake`."""

from __future__ import annotations

import re

from molbhav.contracts import InboundMessage, QuoteLine

RATE = re.compile(r"(?:rs\.?\s*)?(\d+(?:\.\d+)?)\s*/\s*kg", re.IGNORECASE)
ADV = re.compile(r"(\d+)\s*%\s*advance|advance\s*(\d+)\s*%", re.IGNORECASE)


class FixtureIntake:
    def read(self, m: InboundMessage) -> InboundMessage:
        t = (m.text or m.raw_text or "").lower()
        m.intent = "refuse" if re.search(r"nahi dunga|no deal|not selling", t) else "quote"
        m.intent_score = 0.9
        return m

    def extract(self, m: InboundMessage) -> list[QuoteLine]:
        text = m.text or m.raw_text or ""
        low = text.lower()
        r = RATE.search(text)
        if not r:
            return []
        adv = ADV.search(text)
        gst = (False if re.search(r"gst\s*(extra|alag)|plus gst|\+\s*gst", low)
               else True if re.search(r"gst\s*(included|inclusive|incl)|all inclusive", low)
               else None)
        fr = ("extra_actual" if re.search(r"freight\s*(extra|alag)", low)
              else "included" if re.search(r"freight\s*(included|free)|delivered", low) else None)
        ql = QuoteLine(f"{m.msg_id}-q1", m.supplier_id, "tmt 12mm fe500d", qty=2000, qty_unit="kg",
                       rate=float(r.group(1)), rate_unit="kg", gst_included=gst, freight=fr,
                       advance_pct=float(adv.group(1) or adv.group(2)) if adv else None,
                       extracted_by="regex")
        return [ql]
