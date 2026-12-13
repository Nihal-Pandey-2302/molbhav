"""Supplier messages in the owner's language (FS38/3), by an SIE translation model, with the numbers checked in code.
`translate(text, target="en", model=MADLAD) -> Translation(text, ok, why, model, seconds, credits)`.
A translation is shown only if `check()` passes; otherwise `ok` is False and the caller shows the original. Never used for money:
the quote fields come from the extractor, not from this text; it is a reading aid for the owner.
Three layers, all in code: (1) protected terms: each item mention the matcher resolved is replaced by its catalogue name (and a supplier
name by the directory name) before translating, and those names must come through unchanged; (2) numbers and GST polarity (below);
(3) terms checked against what our reader extracted from the same message: GST included/extra, freight included/extra/at actual/pickup,
the weekday of a delivery date; any mismatch shows the original only.
check(): every number in the source (digits, Devanagari digits, comma forms) appears in the translation, no number is added, and
the polarity of the GST and freight words ("alag/extra/वेगळा" vs "included/सहित") is not flipped."""

from __future__ import annotations

import re
import time
from dataclasses import dataclass

from molbhav.sie import llm

MADLAD = "google/madlad400-3b-mt"
HY = "tencent/Hy-MT2-1.8B"
_DEV = str.maketrans("०१२३४५६७८९", "0123456789")
_NUM = re.compile(r"\d[\d,]*(?:\.\d+)?")
EXTRA = re.compile(r"अलग|वेगळ|alag|extra|plus|\+\s*gst|excl|separate|additional|on top", re.IGNORECASE)
INCL = re.compile(r"सहित|मध्ये|included|incl\b|inclusive|including|inclusive of|free|फ्री|मोफत", re.IGNORECASE)
LANG = {"en": "en", "hi": "hi", "mr": "mr"}


@dataclass
class Translation:
    text: str
    ok: bool
    why: str
    model: str
    seconds: float
    credits: int | None


def numbers(s: str) -> list[str]:
    return sorted(n.replace(",", "").rstrip(".") for n in _NUM.findall(s.translate(_DEV)))


def check(src: str, out: str) -> tuple[bool, str]:
    a, b = numbers(src), numbers(out)
    if a != b:
        return False, f"numbers differ: source {a} vs translation {b}"
    gst_src = re.search(r"gst|जीएसटी|जी\.एस\.टी|वीएसटी", src, re.IGNORECASE)
    if gst_src:
        window = src[max(0, gst_src.start() - 20): gst_src.end() + 25]
        out_l = out.lower()
        if EXTRA.search(window) and not INCL.search(window) and re.search(r"gst[^.,;]{0,25}(included|inclusive|incl)\b|(included|inclusive|incl)[^.,;]{0,25}gst", out_l):
            return False, "GST 'extra' in the source reads as 'included' in the translation"
        if INCL.search(window) and not EXTRA.search(window) and re.search(r"gst[^.,;]{0,25}(extra|excluded|excl|additional|separate)|(extra|excluded|additional)[^.,;]{0,25}gst", out_l):
            return False, "GST 'included' in the source reads as 'extra' in the translation"
    return True, "numbers and GST polarity match"


WEEKDAYS = {"सोमवार": "monday", "मंगळवार": "tuesday", "मंगलवार": "tuesday", "बुधवार": "wednesday", "गुरुवार": "thursday", "गुरूवार": "thursday", "बृहस्पतिवार": "thursday", "शुक्रवार": "friday", "शनिवार": "saturday", "रविवार": "sunday", "रविवारी": "sunday"}
_GST_X = r"gst[^.,;]{0,25}(?:extra|excluded|excl|additional|separate|on top)|(?:extra|excluded|additional|separate)[^.,;]{0,25}gst"
_GST_I = r"gst[^.,;]{0,25}(?:included|inclusive|incl)\b|(?:included|inclusive|incl)[^.,;]{0,25}gst"
_FR_I = r"(?:freight|delivery|transport)[^.,;]{0,25}(?:included|free|inclusive|no charge)|(?:free|included)[^.,;]{0,25}(?:freight|delivery|transport)"
_FR_X = r"(?:freight|delivery|transport)[^.,;]{0,25}(?:extra|additional|separate|at actuals?|as per actual|charged|on top|fixed)|(?:extra|additional|separate)[^.,;]{0,25}(?:freight|delivery|transport)"


def protect(text: str, items: list[tuple[str, str]] | None = None, suppliers: list[tuple[str, str]] | None = None) -> tuple[str, list[str]]:
    """Replace each resolved mention with its catalogue (or directory) name; returns the new text and the names that must survive."""
    names: list[str] = []
    for mention, name in [*(items or []), *(suppliers or [])]:
        if mention and mention in text and name:
            text = text.replace(mention, name)
            names.append(name)
    return text, names


def check_protected(out: str, names: list[str]) -> tuple[bool, str]:
    norm = lambda x: re.sub(r"[\s\-_]+", "", x.lower())
    low = norm(out)
    for n in names:
        if norm(n) not in low:
            return False, f"protected name changed or lost: {n}"
    return True, "protected names unchanged"


def check_terms(src: str, out: str, facts: list[dict] | None) -> tuple[bool, str]:
    """The translation must not contradict what the reader extracted from the same message."""
    low = out.lower()
    for f in facts or []:
        gi, fr = f.get("gst_included"), f.get("freight")
        if gi is True and re.search(_GST_X, low):
            return False, "reader says GST is included; the translation says extra"
        if gi is False and re.search(_GST_I, low):
            return False, "reader says GST is extra; the translation says included"
        if fr == "included" and re.search(_FR_X, low):
            return False, "reader says freight is included; the translation says extra"
        if fr in ("extra_fixed", "extra_actual") and re.search(_FR_I, low):
            return False, "reader says freight is extra; the translation says included or free"
        if fr == "extra_actual" and re.search(r"\bfixed\b", low):
            return False, "reader says freight at actuals; the translation says fixed"
    for hi, en in WEEKDAYS.items():
        if hi in src and en not in low:
            return False, f"delivery day {en} is missing from the translation"
    return True, "terms match the reader"


def translate(text: str, target: str = "en", model: str = MADLAD, *, timeout: float = 40.0, items: list[tuple[str, str]] | None = None, suppliers: list[tuple[str, str]] | None = None, facts: list[dict] | None = None) -> Translation:
    """Never raises: any Serverless failure gives ok=False with the reason. `items` = [(mention as written, catalogue name)],
    `suppliers` = [(name as written, directory name)], `facts` = the reader's lines for this message."""
    t0 = time.time()
    try:
        import httpx  # noqa: F401  (the SDK does the call; kept to name the failure family)
        from sie_sdk import SIEClient

        from molbhav.sie import client as c
        from molbhav.sie import serverless as sl

        key = c._load_dotenv_key()
        if not key or not sl.budget_ok():
            return Translation("", False, "no key or spend stop", model, 0.0, None)
        sent, names = protect(text, items, suppliers)
        prompt = f"<2{LANG.get(target, 'en')}> {sent}" if model == MADLAD else f"Translate the following text into {'English' if target == 'en' else target}, without explanation:\n\n{sent}"
        if model == llm.GEMMA:  # a chat model: the same checks, its own endpoint
            out = llm.chat_text(f"Translate this supplier message into English. Keep every number and every name exactly as written. Reply with the translation only.\n\n{sent}", model=model, max_tokens=400, timeout=timeout, tag="translate", call="translate")
            cr = None
        else:
            sdk = SIEClient(sl.SERVERLESS_URL, api_key=key, timeout_s=timeout)
            r = sdk.generate(model, prompt=prompt, max_new_tokens=400, temperature=0, read_timeout_s=timeout, provision_timeout_s=min(timeout, 30.0))
            out = (r.get("text") or "").strip()
            cr = (r.get("usage") or {}).get("credits_charged")
            sl.record("translate", model, sl.usd(cr or 0))
            llm.log_call("translate", model, t0, f"{model.split('/')[-1]} via SIE Serverless", credits=cr)
        if not out:
            ok, why = False, "empty translation"
        else:
            ok, why = check(sent, out)  # numbers are compared with what was sent (a catalogue name carries its own digits)
            for fn in (lambda: check_protected(out, names), lambda: check_terms(text, out, facts)):
                if ok:
                    ok, why = fn()
        return Translation(out, ok, why, model, round(time.time() - t0, 2), cr)
    except Exception as e:  # noqa: BLE001
        return Translation("", False, f"{type(e).__name__}: {str(e)[:100]}", model, round(time.time() - t0, 2), None)
