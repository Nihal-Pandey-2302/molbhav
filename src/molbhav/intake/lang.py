"""Cheap language detection for supplier messages: hi, mr, en, hinglish.

Devanagari script is Hindi or Marathi; the two are told apart by a score from Marathi-only and
Hindi-only words and Marathi suffixes (genitive -चा/-ची/-चे/-च्या attached to a noun, locative
-ात). Latin script is English or romanised Hindi/Marathi ("hinglish"), told apart by common
romanised words. Whisper gives no language field here and auto-detects Marathi speech as Hindi,
so the supplier's known language (suppliers.json) should be passed as a hint where available:
`detect(text, hint=supplier.lang)` returns the hint when the text is Devanagari and the score
is not clearly the other language.
"""

from __future__ import annotations

import re

_DEVA = re.compile(r"[ऀ-ॿ]")
_DEVA_TOKEN = re.compile(r"[ऀ-ॿ]+")
_LATIN_WORD = re.compile(r"[a-z]+")
_MR = {
    "आहे", "आहेत", "नाही", "नाहीत", "मला", "तुम्ही", "तुमचा", "तुमची", "वेगळा", "वेगळी", "वेगळे",
    "वेगळं", "मोफत", "सळई", "सळया", "दिवसात", "दिवस", "पाहिजे", "द्या", "करा", "आणि", "होईल",
    "आम्ही", "साहेब", "लागेल", "लागतील", "पोहोच", "उधार", "देऊ", "देतो", "आता", "वाढला",
    "माफ", "चा", "ची", "चे", "च्या", "ला", "त्याचा", "तेच", "सर्व", "तसं", "जसं", "गाडी", "भाडं",
    "धरून", "प्रती", "सोळा", "बारा", "वीस", "पंधरा", "दहा", "अठरा", "एकवीस", "बावीस", "तीस",
    "चारशे", "पाचशे", "हजार", "रुपये", "बॅग", "बॅगचा", "मेटल", "सिमेंट", "सिमेंटचा", "वायर",
}  # fmt: skip
_HI = {
    "है", "हैं", "नहीं", "मुझे", "आप", "अलग", "रेट", "सरिया", "दिन", "चाहिए", "दीजिए", "कीजिए",
    "और", "होगा", "हम", "आपका", "का", "की", "के", "में", "को", "से", "पर", "भाई", "भैया",
    "नमस्ते", "बाकी", "बढ़", "गया", "वही", "सब", "लगेगा", "देंगे", "उधार", "तक", "साइट", "सहित",
    "बारह", "सोलह", "बीस", "पंद्रह", "अठारह", "सौ", "प्रति", "बैग",
}  # fmt: skip
_MR_SUFFIX = re.compile(r"[ऀ-ॿ]+(?:चा|ची|चे|च्या|ात|ाला|ांना)$")
_ROMAN = {
    "hai", "haan", "nahi", "bhai", "bhaiya", "bhav", "bhaav", "aap", "mujhe", "chahiye", "dedo",
    "karo", "saria", "sariya", "paisa", "rupaye", "kal", "aaj", "hoga", "acha", "theek", "ji",
    "tumhi", "aahe", "pahije", "dya", "kara", "kiti", "ka", "ki", "ko", "pe", "se", "ke", "mein",
    "kitna", "bolo", "baaki", "sab", "maaf", "karna", "ab", "badh", "gaya", "tak", "wala",
    "alag", "denge", "lagega", "sutta", "namaste", "bhejna", "abhi", "chal", "raha", "mandi",
}  # fmt: skip


def detect(text: str, hint: str | None = None) -> str:
    if not text.strip():
        return "other"
    deva = len(_DEVA.findall(text))
    letters = sum(c.isalpha() for c in text) or 1
    if deva / letters > 0.3:
        toks = _DEVA_TOKEN.findall(text)
        mr = sum(t in _MR for t in toks) + 2 * sum(bool(_MR_SUFFIX.match(t)) for t in toks)
        hi = sum(t in _HI for t in toks)
        if hint in ("hi", "mr") and abs(mr - hi) <= 1:
            return hint
        return "mr" if mr > hi else "hi"
    words = _LATIN_WORD.findall(text.lower())
    if sum(w in _ROMAN for w in words) >= 2:
        return "hinglish"
    return "en"
