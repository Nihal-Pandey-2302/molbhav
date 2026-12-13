"""FS18: an outgoing message must be in the thread's language (or the one the supplier last wrote in).

`language_check(text, lang, also=())` -> (ok, detected, how).
  1. `molbhav.intake.lang.detect` (script, Marathi/Hindi marker words, romanised-Hindi words) says what the text is.
  2. Same language as the thread (or in `also`): ok.
  3. A script mismatch (Devanagari text on an English or Hinglish thread, Latin text on a Hindi or Marathi thread):
     blocked on the rules alone.
  4. A same-script mismatch (Hindi vs Marathi, English vs Hinglish) is easy to get wrong on short text, so Gemma
     (3 s) decides once; if it is unavailable the message passes (a wrong-but-readable language is not worth
     stopping a deal for) and the reason says so.
Text with no letters ("Rs 55,200") and very short text pass. Names, numbers and units do not count.
"""

from __future__ import annotations

import re

from molbhav.intake.lang import detect
from molbhav.sie import llm

LANGS = {"en", "hinglish", "hi", "mr"}
_DEVA = re.compile(r"[ऀ-ॿ]")


def _script(text: str) -> str | None:
    letters = [c for c in text if c.isalpha()]
    if len(letters) < 6:
        return None
    return "deva" if sum(bool(_DEVA.match(c)) for c in letters) / len(letters) > 0.3 else "latin"


def _thread_script(lang: str) -> str:
    return "deva" if lang in ("hi", "mr") else "latin"


def _gemma(text: str) -> str | None:
    out = llm.chat_text(
        "Which language is this WhatsApp message written in? Answer with exactly one word: "
        "english, hinglish (Hindi written in Latin letters), hindi (Devanagari) or marathi (Devanagari).\n"
        f"Message: {text}", max_tokens=6, deadline_s=3, tag="lang-check", call="lang-check")
    w = out.strip().lower()
    return {"english": "en", "hinglish": "hinglish", "hindi": "hi", "marathi": "mr"}.get(re.sub(r"[^a-z]", "", w))


def language_check(text: str, lang: str, also: tuple[str, ...] = ()) -> tuple[bool, str, str]:
    ok_langs = {lang, *also} & LANGS
    if lang not in LANGS or not ok_langs:
        return True, "?", "thread language unknown"
    sc = _script(text)
    if sc is None:
        return True, lang, "too short to tell"
    got = detect(text)
    if got in ok_langs:
        return True, got, "rules"
    # the rules alone say another language (the hint-biased detector may disagree on a tie: do not trust it)
    if all(sc != _thread_script(x) for x in ok_langs):
        return False, got, "script mismatch"
    try:
        g = _gemma(text)
    except llm.ChatUnavailable:
        return True, got, "same script, Gemma unavailable: passed"
    if g is None or g in ok_langs:
        return True, g or got, "Gemma agrees with the thread language" if g else "Gemma unclear: passed"
    return False, g, "Gemma: " + g
