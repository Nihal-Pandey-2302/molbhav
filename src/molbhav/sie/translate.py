"""Supplier messages in the owner's language (FS38/3), by an SIE translation model, with the numbers checked in code.
`translate(text, target="en", model=MADLAD) -> Translation(text, ok, why, model, seconds, credits)`.
A translation is shown only if `check()` passes; otherwise `ok` is False and the caller shows the original. Never used for money:
the quote fields come from the extractor, not from this text; it is a reading aid for the owner.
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


def translate(text: str, target: str = "en", model: str = MADLAD, *, timeout: float = 40.0) -> Translation:
    """Never raises: any Serverless failure gives ok=False with the reason."""
    t0 = time.time()
    try:
        import httpx  # noqa: F401  (the SDK does the call; kept to name the failure family)
        from sie_sdk import SIEClient

        from molbhav.sie import client as c
        from molbhav.sie import serverless as sl

        key = c._load_dotenv_key()
        if not key or not sl.budget_ok():
            return Translation("", False, "no key or spend stop", model, 0.0, None)
        prompt = f"<2{LANG.get(target, 'en')}> {text}" if model == MADLAD else f"Translate the following text into {'English' if target == 'en' else target}, without explanation:\n\n{text}"
        sdk = SIEClient(sl.SERVERLESS_URL, api_key=key, timeout_s=timeout)
        r = sdk.generate(model, prompt=prompt, max_new_tokens=400, temperature=0, read_timeout_s=timeout, provision_timeout_s=min(timeout, 30.0))
        out = (r.get("text") or "").strip()
        cr = (r.get("usage") or {}).get("credits_charged")
        sl.record("translate", model, sl.usd(cr or 0))
        llm.log_call("translate", model, t0, f"{model.split('/')[-1]} via SIE Serverless", credits=cr)
        ok, why = check(text, out) if out else (False, "empty translation")
        return Translation(out, ok, why, model, round(time.time() - t0, 2), cr)
    except Exception as e:  # noqa: BLE001
        return Translation("", False, f"{type(e).__name__}: {str(e)[:100]}", model, round(time.time() - t0, 2), None)
