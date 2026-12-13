"""Realistic-media development fixtures (FW16): messy voice notes, crumpled slip photos, forwarded scans.

Run: uv run python -m molbhav.world.build_media   -> world/scenarios/media-dev/

48 fixtures with true QuoteLine labels (same shape as s00-labelled), in hi, mr, hinglish and en:
- voice (20): Hindi 6, Marathi 6, Hinglish 4 (the Hindi voice reading Devanagari-written Hinglish), English 4;
  profiles clear, phone (8 or 16 kHz Opus) and noisy (SNR 4 to 9 dB, engine rumble, clanks); two Hindi voices.
- photo (16): slips crumpled with creases, keystone warp, blotchy shade and a thumb; some forwarded (shrunk and
  recompressed), some faint-ink "hard" ones.
- pdf (12): image-only scans: greyscale, skewed, low resolution, JPEG-recompressed, a fold line.
Hindi voice (both Piper Hindi models, CC BY-NC-SA 4.0) is DEV ONLY: these fixtures are for tuning, not for
shipping. Development data: `eval` writes its own for the hold-out. Licence records: labels `tts`.
"""

from __future__ import annotations

import json
import random
from pathlib import Path

from molbhav.world import render
from molbhav.world.build_more import PROFILES, build_one, spoken_en
from molbhav.world.numwords import spoken

ROOT = Path(__file__).resolve().parents[3]
OUT = ROOT / "world/scenarios/media-dev"
LANGS = ("hi", "mr", "hinglish", "en")
SUP = {"hi": "S04", "mr": "S02", "hinglish": "S01", "en": "S06"}
HDR = {
    "hi": (["क्र.", "विवरण", "HSN", "मात्रा", "एकक", "दर (रु.)", "GST"], "कोटेशन", "शर्तें", "अधिकृत हस्ताक्षर"),
    "mr": (["अ.क्र.", "तपशील", "HSN", "प्रमाण", "एकक", "दर (रु.)", "GST"], "कोटेशन", "अटी व शर्ती", "अधिकृत स्वाक्षरी"),
    "hinglish": (["Sr", "Description", "HSN", "Qty", "Unit", "Rate (Rs)", "GST %"], "QUOTATION", "Terms", "Signature"),
    "en": (["Sr", "Description", "HSN", "Qty", "Unit", "Rate (Rs)", "GST %"], "QUOTATION", "Terms", "Authorised Signatory"),
}
VOICE_PLAN = {"hi": 6, "mr": 6, "hinglish": 4, "en": 4}
VPROF = ["clear", "phone", "noisy", "noisy", "phone", "noisy"]
HI_MODELS = ["hi_IN-pratham-medium", "hi_IN-priyamvada-medium"]
PHOTO_FX = [{"crumple": True}, {"crumple": True, "forwarded": True}, {"hard": True},
            {"crumple": True, "hard": True, "forwarded": True}]
NAME = {"hi": "Sharma Building Materials", "mr": "Jagdamba Iron & Steel", "hinglish": "Shree Ganesh Steel Traders",
        "en": "Bharat Steel Corporation"}


def build() -> dict:
    (OUT / "inputs").mkdir(parents=True, exist_ok=True)
    labels, n = [], 0

    def common(kind: str, lang: str, idx: int):
        nonlocal n
        n += 1
        mid = f"X{n:03d}"
        rnd = random.Random(f"media:{mid}")
        prof = dict(PROFILES[(n - 1) % len(PROFILES)])
        b = build_one(n, kind, lang, rnd, prof, False)
        return mid, b

    def row(mid: str, lang: str, b: dict, extra: dict, cond: dict, kind: str, fname: str) -> None:
        line = dict(b["line"])
        line["quote_line_id"], line["supplier_id"] = f"{mid}-1", SUP[lang]
        labels.append({"msg_id": mid, "kind": kind, "supplier_id": SUP[lang], "lang": lang, "file": fname,
                       "synthetic": True, "dev_only": True, "condition": cond,
                       "tags": b["tags"] + [kind] + [k for k, v in cond.items() if v is True],
                       "lines": [line], "must_ask": b["must_ask"], "supersedes": None,
                       "candidates": b["cands"], "evidence": b["ev"], **extra})

    for lang in LANGS:  # ---- voice
        for i in range(VOICE_PLAN[lang]):
            mid, b = common("voice", lang, i)
            text = " ".join(x for x in b["parts"] if x)
            say = spoken_en(text) if lang == "en" else spoken(text.replace("Fe500D", "फे पाँच सौ डी"), "mr" if lang == "mr" else "hi")
            vlang = {"hi": "hi", "mr": "mr", "hinglish": "hi", "en": "en"}[lang]
            prof = VPROF[i % len(VPROF)]
            model = HI_MODELS[i % 2] if vlang == "hi" else None
            fname = f"{mid}.ogg"
            info = render.render_voice(OUT / "inputs" / fname, say, vlang, 20000 + n, profile=prof, model=model)
            (ROOT / "world/voice_scripts").mkdir(exist_ok=True)
            row(mid, lang, b, {"transcript": say, "tts": info}, {"noise": prof, "voice_model": info.get("model")},
                "voice", fname)
    for lang in LANGS:  # ---- photo
        for i, fx in enumerate(PHOTO_FX):
            mid, b = common("photo", lang, i)
            lines = [NAME[lang]] + [x for x in b["parts"] if x]
            fname = f"{mid}.jpg"
            render.render_slip(OUT / "inputs" / fname, lines, seed=21000 + n, ink=("blue", "black", "dark")[n % 3], **fx)
            row(mid, lang, b, {"slip_text": lines, "rendered_with": "PIL Kalam slip + " + "+".join(fx)},
                {k: True for k in fx}, "photo", fname)
    for lang in LANGS:  # ---- pdf (forwarded scans)
        for i in range(3):
            mid, b = common("pdf", lang, i)
            cols, title, tt, sign = HDR[lang]
            qty = 2
            b["line"]["qty"], b["line"]["qty_unit"] = qty, b["qunit"] if b["rate_unit"] != "kg" else "tonne"
            gcell = {"incl": "incl.", "extra": f"{b['gp']} extra", "none": "-"}[b["gst_mode"]]
            rowv = ["1", b["raw"], b["item"].get("hsn") or "-", str(qty), b["rate_unit"], b["rs"], gcell]
            fname = f"{mid}.pdf"
            render.render_pdf_image(OUT / "inputs" / fname, {
                "company": NAME[lang], "address": "Pune", "gstin": render.FICTIONAL_GSTIN, "phone": render.FICTIONAL_PHONE,
                "title": title, "quote_no": f"Q/{mid}", "date": "02-12-2026", "to": "Kulkarni Constructions, Pune",
                "columns": cols, "rows": [rowv], "terms": [x for x in b["parts"][1:] if x], "terms_title": tt,
                "signoff": sign}, seed=22000 + n, scan=True)
            row(mid, lang, b, {"rendered_with": "PIL image-only PDF, scan effect (skew, low res, JPEG, fold)"},
                {"scan": True, "forwarded": True}, "pdf", fname)
    (OUT / "labels.json").write_text(json.dumps(labels, indent=2, ensure_ascii=False) + "\n")
    (OUT / "scenario.json").write_text(json.dumps({
        "scenario_id": "media-dev", "kind": "media_fixtures", "dev_only": True,
        "description": "Messy voice notes (clear, phone, noisy; hi, mr, hinglish, en), crumpled or faint slip photos and "
                       "forwarded image-only PDF scans, with true QuoteLine labels. Hindi voice is dev-only licence.",
        "labels": "labels.json"}, indent=2) + "\n")
    import collections

    return {"fixtures": len(labels), "by_kind": dict(collections.Counter(x["kind"] for x in labels)),
            "by_lang": dict(collections.Counter(x["lang"] for x in labels))}


if __name__ == "__main__":
    print(build())
