"""Terms the document is silent on stay "not stated" (FS22, from eval's PDF failure kinds): Gemma fills freight or GST where the text
never mentions them, and carries a per-tonne unit onto a rate the text writes per kg. Plain-code checks on the text:
- no freight/delivery word anywhere -> freight and freight_amount are null;
- no GST/tax word anywhere -> gst_rate and gst_included are null;
- the rate unit the text writes next to "per/प्रति/rate" is kg (or tonne) and nothing contradicts it -> rate_unit follows the text.
Returns the lines and a list of what was cleared, so a caller can show it."""

from __future__ import annotations

import re

_FREIGHT = re.compile(
    r"lagega|lagenga|लगेगा|लागेल|\btak\b|तक|पर्यंत|पहुँच|freight|fr[ie]+ght|deliver|delivary|dilihari|bh[aA]+d[aeAE]|bhade|ga+di|gadi|transport|lorry|truck|tempo|carriage|cartage|ex[- ]?(?:works|godown|factory|mill)|pick[- ]?up|site|godown|"
    r"भाड|फ्रेट|डिलीवर|डिलिव्हर|वाहतूक|ढुलाई|ढुलाइ|पोहोच|पहुँच|पहुंच|ट्रान्सपोर्ट|ट्रांसपोर्ट|ट्रक|गाडी|गाड़ी|उठाव|उचल|साइट|साईट",
    re.IGNORECASE,
)
_GST = re.compile(r"(?:\b(?:5|12|18|28)\s*%)|एसटी|सटी|सहित|वेगळ|gst|g\.s\.t|\btax|igst|cgst|sgst|जीएसटी|जी\.एस\.टी|जी एस टी|टॅक्स|टैक्स|कर\b|इनक्लू|एक्सक्लू|inclusive|exclusive|\bincl|\bexcl", re.IGNORECASE)
_PER_KG = re.compile(r"(?:per|/|प्रति|प्र\.?|ka|का|चा)\s*(?:kg|kilo|किलो|किग्रा|कि\.ग्रा)", re.IGNORECASE)
_PER_T = re.compile(r"(?:per|/|प्रति|प्र\.?|ka|का|चा)\s*(?:tonne|ton|mt|टन|मे\.?\s?टन|मेट्रिक)", re.IGNORECASE)


def apply(lines: list[dict], text: str) -> tuple[list[dict], list[dict]]:
    cleared: list[dict] = []

    def clear(ln, *fields, why):
        for f in fields:
            if ln.get(f) is not None:
                cleared.append({"field": f, "value": ln[f], "why": why, "raw_item": ln.get("raw_item")})
                ln[f] = None

    silent_freight = not _FREIGHT.search(text)
    silent_gst = not _GST.search(text)
    kg, ton = bool(_PER_KG.search(text)), bool(_PER_T.search(text))
    for ln in lines:
        if silent_freight:
            clear(ln, "freight", "freight_amount", why="document does not mention freight or delivery")
        if silent_gst:
            clear(ln, "gst_rate", "gst_included", why="document does not mention GST")
        if kg != ton and ln.get("rate") is not None:  # the text writes the rate in exactly one of the two units
            want = "kg" if kg else "tonne"
            if ln.get("rate_unit") in ("kg", "tonne") and ln["rate_unit"] != want:
                cleared.append({"field": "rate_unit", "value": ln["rate_unit"], "why": f"text writes the rate per {want}", "raw_item": ln.get("raw_item")})
                ln["rate_unit"] = want
    return lines, cleared
