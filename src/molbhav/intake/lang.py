"""Cheap language detection for supplier messages: hi, mr, en, hinglish.

Devanagari script is Hindi or Marathi; the two are told apart by marker words. Latin script is
English or romanised Hindi/Marathi ("hinglish"), told apart by a short list of common words.
Whisper's own language guess, when it gives one, takes priority (see intake.read).
"""

from __future__ import annotations

import re

_DEVA = re.compile(r"[ऀ-ॿ]")
_LATIN_WORD = re.compile(r"[a-z]+")
# words that are Marathi and not Hindi (and the reverse), in Devanagari
_MR = {
    "आहे",
    "आहेत",
    "नाही",
    "मला",
    "तुम्ही",
    "वेगळा",
    "वेगळे",
    "मोफत",
    "भाव",
    "सळई",
    "दिवसात",
    "पाहिजे",
    "द्या",
    "करा",
    "आणि",
    "होईल",
    "आम्ही",
    "तुमचा",
    "त्याचा",
    "रुपये",
}
_HI = {
    "है",
    "हैं",
    "नहीं",
    "मुझे",
    "आप",
    "अलग",
    "फ्री",
    "रेट",
    "सरिया",
    "दिन",
    "चाहिए",
    "दीजिए",
    "और",
    "होगा",
    "हम",
    "आपका",
    "रुपये",
    "का",
    "की",
    "में",
}
_ROMAN = {
    "hai",
    "haan",
    "nahi",
    "bhai",
    "bhav",
    "bhaav",
    "aap",
    "mujhe",
    "chahiye",
    "dedo",
    "karo",
    "saria",
    "sariya",
    "paisa",
    "rupaye",
    "kal",
    "aaj",
    "hoga",
    "acha",
    "theek",
    "ji",
    "tumhi",
    "aahe",
    "pahije",
    "dya",
    "kara",
    "kiti",
}


def detect(text: str) -> str:
    if not text.strip():
        return "other"
    deva = len(_DEVA.findall(text))
    letters = sum(c.isalpha() for c in text) or 1
    if deva / letters > 0.3:
        toks = set(re.findall(r"[ऀ-ॿ]+", text))
        return "mr" if len(toks & _MR) > len(toks & _HI) else "hi"
    words = _LATIN_WORD.findall(text.lower())
    if sum(w in _ROMAN for w in words) >= 2:
        return "hinglish"
    return "en"
