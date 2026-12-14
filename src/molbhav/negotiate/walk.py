"""FA26: a supplier who walks away, or says the rate is final. Deterministic, in en, Hinglish, Hindi and Marathi.

`walk_signal(text, has_price)`:
- "walked": they end the thread (not interested, cannot do it at that, no further talk). Only when the message
  carries no price of its own: a closing line with a price in it is a final quote, not a walk.
- "final": they name a price as final ("rate final hai", "last price", "आख़िरी भाव", "शेवटचा रेट").
- None: neither."""

from __future__ import annotations

import re

_FINAL = re.compile(
    r"\b(final|last\s+(?:price|rate|offer)|take it or leave it|no\s+(?:less|lower)|aakhri|akhri|aakhir|antim)\b|"
    r"फाइनल|फ़ाइनल|आख़िरी|आखिरी|आखरी|अंतिम|शेवटचा|शेवटची|फायनल|शेवटचं",
    re.IGNORECASE,
)
_WALK = re.compile(
    r"not\s+interested|cannot\s+do\s+it|can'?t\s+do\s+it|no\s+(?:more|further)\s+(?:talk|discussion|negotiation)|"
    r"(?:go|talk)\s+further|won'?t\s+(?:work|do)|"
    r"nahi\s+ho\s+(?:paega|payega|sakta|sakega)|aage\s+baat\s+nahi|baat\s+nahi\s+kar\s+sakte|interested\s+nahi|"
    r"नहीं\s+हो\s+पाएगा|नहीं\s+हो\s+सकता|आगे\s+बात\s+नहीं|बात\s+नहीं\s+कर\s+सकते|रुचि\s+नहीं|"
    r"जमणार\s+नाही|शक्य\s+नाही|पुढे\s+बोल\w*\s+\w*\s*नाही|आवड\s+नाही|नको",
    re.IGNORECASE,
)


def walk_signal(text: str, has_price: bool) -> str | None:
    if not text:
        return None
    walk, final = bool(_WALK.search(text)), bool(_FINAL.search(text))
    if walk and not has_price:
        return "walked"
    if final:
        return "final"
    return None


LINE = {  # one line for the owner, in their language
    "en": "{name} walked away ({why}). Nothing more is sent to them unless you reopen the thread.",
    "hinglish": "{name} ne baat band kar di ({why}). Aap reopen na karein tab tak unhe kuch nahi bhejenge.",
    "hi": "{name} ने बात बंद कर दी ({why})। आप दोबारा न खोलें तो उन्हें कुछ नहीं भेजा जाएगा।",
    "mr": "{name} यांनी बोलणं थांबवलं ({why}). तुम्ही पुन्हा सुरू केलं नाही तर त्यांना काही पाठवलं जाणार नाही.",
}
WHY = {"walked": {"en": "said the rate is final and ended the talk", "hinglish": "rate final bola aur baat khatam ki",
                  "hi": "भाव आख़िरी बताकर बात खत्म की", "mr": "रेट शेवटचा सांगून बोलणं संपवलं"},
       "refuse": {"en": "refused", "hinglish": "mana kar diya", "hi": "मना कर दिया", "mr": "नकार दिला"}}


def owner_line(name: str, kind: str, lang: str) -> str:
    lang = lang if lang in LINE else "en"
    return LINE[lang].format(name=name, why=WHY.get(kind, WHY["walked"])[lang])


_ACCEPT = re.compile(
    r"\b(accept(?:ed)?|agree[ds]?|agreed|done|deal|confirmed?|manzoor|manjoor|sweekar|swikar|theek\s+hai|thik\s+hai|ok(?:ay)?)\b|"
    r"स्वीकार|मंज़ूर|मंजूर|मान्य|ठीक\s+है|मंजुर|मान्य\s+आहे|चालेल|ठीक\s+आहे|हो\s+जाएगा|होईल",
    re.IGNORECASE,
)
_NUM = re.compile(r"[0-9][0-9,]*(?:\.[0-9]+)?")


def accepts_offer(text: str, offer_rate: float) -> bool:
    """They accept OUR standing offer: an acceptance word and our own number in the same message ("aapka offer 427 per
    bag ... sweekar hai"). Used when the intent classifier did not say `accept`; a price of theirs that differs is not
    an acceptance."""
    if not text or not _ACCEPT.search(text):
        return False
    nums = []
    for t in _NUM.findall(text):
        try:
            nums.append(float(t.replace(",", "")))
        except ValueError:
            continue
    return any(abs(n - offer_rate) <= max(0.5, offer_rate * 0.0005) for n in nums)
