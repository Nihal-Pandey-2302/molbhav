"""Owner request set (FW21): 60 requests as an owner would type or say them, each with the expected parse.

Run: uv run python -m molbhav.world.build_owner_requests   -> world/scenarios/owner-requests-dev/

hi, mr, hinglish, en (15 each): vague dates, site nicknames, "same as last time", two items, missing quantity,
price limits. 15 are also Piper voice notes (marathi 5, english 4, hindi 4 and hinglish 2: the Hindi voice is CC BY-NC-SA,
DEV ONLY). TODAY for date resolution is 2026-12-14 (a Monday). Expected parse is built from the same variables that write the
text, so it is right by construction:
  items [{item_text, sku, qty, unit}], need_by (ISO or null), site (words as said, or null), site_nickname (bool),
  walk_away (per unit, or null), needs_history (bool), clarify (fields the parser must ask about), flags.
For the Understand parser (agent FA6) and sie's owner-speech check (FS12). Development data.
"""

from __future__ import annotations

import json
import random
from pathlib import Path

from molbhav.world import render, vocab
from molbhav.world.build_more import spoken_en
from molbhav.world.numwords import spoken

ROOT = Path(__file__).resolve().parents[3]
OUT = ROOT / "world/scenarios/owner-requests-dev"
TODAY = "2026-12-14"
LANGS = ("en", "hinglish", "hi", "mr")
UNIT = {"tonne": {"en": "tonnes", "hinglish": "ton", "hi": "टन", "mr": "टन"},
        "bag": {"en": "bags", "hinglish": "bag", "hi": "बैग", "mr": "बॅग"},
        "brass": {"en": "brass", "hinglish": "brass", "hi": "ब्रास", "mr": "ब्रास"},
        "kg": {"en": "kg", "hinglish": "kilo", "hi": "किलो", "mr": "किलो"},
        "piece": {"en": "pieces", "hinglish": "piece", "hi": "पीस", "mr": "नग"}}
SKUS = [  # sku, unit, qty choices
    ("TMT-12-FE500D", "tonne", [1, 2, 3, 5]), ("TMT-16-FE500D", "tonne", [2, 3, 4]), ("TMT-10-FE500D", "tonne", [1, 2, 3]),
    ("TMT-20-FE500D", "tonne", [2, 4]), ("CEM-ULTRATECH-PPC", "bag", [100, 200, 300, 500]), ("CEM-ACC-PPC", "bag", [100, 200, 400]),
    ("CEM-AMBUJA-PPC", "bag", [150, 300]), ("AGG-20MM", "brass", [2, 3, 4]), ("SAND-MSAND", "brass", [2, 3, 5]),
    ("WIRE-BIND-18G", "kg", [50, 100, 200]), ("TMT-8-FE500D", "tonne", [1, 2]), ("AGG-10MM", "brass", [2, 3]),
    ("CEM-ULTRATECH-OPC53", "bag", [100, 200])]  # families vocab.py knows; wide items are in the basket fixtures
DATES = {  # key -> (iso or None, phrase per lang)
    "friday": ("2026-12-18", {"en": " by Friday", "hinglish": " Friday tak", "hi": " शुक्रवार तक", "mr": " शुक्रवारपर्यंत"}),
    "tomorrow": ("2026-12-15", {"en": " by tomorrow", "hinglish": " kal tak", "hi": " कल तक", "mr": " उद्यापर्यंत"}),
    "next_monday": ("2026-12-21", {"en": " by next Monday", "hinglish": " agle Monday tak", "hi": " अगले सोमवार तक",
                                   "mr": " पुढच्या सोमवारपर्यंत"}),
    "dec20": ("2026-12-20", {"en": " by 20 December", "hinglish": " 20 December tak", "hi": " 20 दिसंबर तक", "mr": " २० डिसेंबरपर्यंत"}),
    "vague": (None, {"en": " as soon as possible", "hinglish": " jaldi se jaldi", "hi": " जल्दी से जल्दी", "mr": " लवकरात लवकर"}),
    "none": (None, {"en": "", "hinglish": "", "hi": "", "mr": ""}),
}
SITES = {  # key -> (site words as said, nickname, phrase per lang)
    "hadapsar": ("Hadapsar site", False, {"en": " at the Hadapsar site", "hinglish": " Hadapsar site pe", "hi": " हडपसर साइट पर", "mr": " हडपसर साईटवर"}),
    "wakad": ("Wakad project", True, {"en": " at the Wakad project", "hinglish": " Wakad wale project pe", "hi": " वाकड वाले प्रोजेक्ट पर", "mr": " वाकडच्या प्रोजेक्टवर"}),
    "godown": ("godown", True, {"en": " to the godown", "hinglish": " godown pe", "hi": " गोदाम पर", "mr": " गोडाउनला"}),
    "none": (None, False, {"en": "", "hinglish": "", "hi": "", "mr": ""}),
}
HIST = {"en": "Same as last time, please get me the rates again.", "hinglish": "Pichhli baar jaisa hi chahiye, rate mangwa do.",
        "hi": "पिछली बार जैसा ही चाहिए, रेट मंगवा दो।", "mr": "मागच्या वेळेसारखंच हवं, रेट मागवा."}
OPEN = {"en": "I need {q}{u}{i}{d}{s}{p}.", "hinglish": "{q}{u}{i} chahiye{d}{s}{p}.",
        "hi": "मुझे {q}{u}{i} चाहिए{d}{s}{p}।", "mr": "मला {q}{u}{i} हवे{d}{s}{p}."}
OPEN_NOQ = {"en": "I need {i}{d}{s}{p}.", "hinglish": "{i} chahiye{d}{s}{p}.", "hi": "मुझे {i} चाहिए{d}{s}{p}।", "mr": "मला {i} हवे{d}{s}{p}."}
AND = {"en": " and ", "hinglish": " aur ", "hi": " और ", "mr": " आणि "}
PRICE = {"en": " under Rs {n} per {u}", "hinglish": " {n} per {u} se zyada nahi", "hi": " {n} प्रति {u} से ज़्यादा नहीं",
         "mr": " {n} प्रति {u} पेक्षा जास्त नाही"}


def _mention(rnd, sku, lang):
    from molbhav.world.build_more import CAT

    for _ in range(8):
        text, cands = vocab.mention(rnd, CAT[sku] if sku in CAT else _wide(sku), lang, drop_prob=0)
        if len(cands) == 1:
            return text
    return text


def _wide(sku):
    return next(i for i in json.loads((ROOT / "world/wide/catalogue.json").read_text()) if i["sku"] == sku)


def build() -> dict:
    (OUT / "inputs").mkdir(parents=True, exist_ok=True)
    rows = []
    kinds = ["plain"] * 4 + ["vague_date"] * 2 + ["nickname"] * 2 + ["history"] * 2 + ["two_items"] * 2 + ["missing_qty"] * 2 + ["price"]
    for li, lang in enumerate(LANGS):
        for k in range(15):
            n = len(rows) + 1
            rnd = random.Random(f"owner:{n}")
            kind = kinds[k % len(kinds)] if k < 15 else "plain"
            sku, unit, qtys = rnd.choice(SKUS)
            qty = rnd.choice(qtys)
            date_key = rnd.choice(["friday", "tomorrow", "next_monday", "dec20", "none"])
            site_key = rnd.choice(["hadapsar", "hadapsar", "none"])
            if kind == "vague_date":
                date_key = "vague"
            if kind == "nickname":
                site_key = rnd.choice(["wakad", "godown"])
            d_iso, d_ph = DATES[date_key]
            s_words, nick, s_ph = SITES[site_key]
            exp = {"items": [], "need_by": d_iso, "site": s_words, "site_nickname": nick, "walk_away": None,
                   "needs_history": False, "clarify": [], "flags": [kind]}
            phrase_p = ""
            if kind == "price":
                mid = {"tonne": 56000, "bag": 420, "brass": 6000, "kg": 65, "piece": 220}[unit]
                phrase_p = PRICE[lang].format(n=f"{mid:,}", u=UNIT[unit][lang] if lang != "en" else unit.replace("tonne", "tonne"))
                exp["walk_away"] = float(mid)
            if kind == "history":
                text = HIST[lang]
                exp.update(needs_history=True, items=[], clarify=[], need_by=None, site=None, site_nickname=False)
            elif kind == "two_items":
                sku2, unit2, qtys2 = rnd.choice([x for x in SKUS if x[0] != sku])
                qty2 = rnd.choice(qtys2)
                a = f"{qty} {UNIT[unit][lang]} {_mention(rnd, sku, lang)}"
                b = f"{qty2} {UNIT[unit2][lang]} {_mention(rnd, sku2, lang)}"
                body = OPEN[lang].format(q="", u="", i=a + AND[lang] + b, d=d_ph[lang], s=s_ph[lang], p="").replace("  ", " ")
                text = body
                exp["items"] = [{"item_text": _mention(random.Random(f"owner:{n}"), sku, lang), "sku": sku, "qty": qty, "unit": unit},
                                {"item_text": b.split(" ", 2)[2], "sku": sku2, "qty": qty2, "unit": unit2}]
                exp["items"][0]["item_text"] = a.split(" ", 2)[2]
            elif kind == "missing_qty":
                it = _mention(rnd, sku, lang)
                text = OPEN_NOQ[lang].format(i=it, d=d_ph[lang], s=s_ph[lang], p=phrase_p)
                exp["items"] = [{"item_text": it, "sku": sku, "qty": None, "unit": None}]
                exp["clarify"] = ["qty"]
            else:
                it = _mention(rnd, sku, lang)
                text = OPEN[lang].format(q=f"{qty} ", u=f"{UNIT[unit][lang]} ", i=it, d=d_ph[lang], s=s_ph[lang], p=phrase_p)
                exp["items"] = [{"item_text": it, "sku": sku, "qty": qty, "unit": unit}]
            text = " ".join(text.split()).replace(" .", ".").replace(" ।", "।")
            world = "base"
            rows.append({"msg_id": f"O{n:02d}", "lang": lang, "text": text, "kind": "text", "today": TODAY, "expected": exp,
                         "world": world, "synthetic": True, "dev_only": True})
    # voice: 15 of the rows also as a Piper voice note (text becomes the transcript)
    plan = [("mr", 5), ("en", 4), ("hi", 4), ("hinglish", 2)]
    nv = 0
    for lang, cnt in plan:
        picks = [r for r in rows if r["lang"] == lang and r["expected"]["flags"][0] in ("plain", "nickname", "vague_date", "price")][:cnt]
        for r in picks:
            nv += 1
            say = spoken_en(r["text"]) if lang == "en" else spoken(r["text"], "mr" if lang == "mr" else "hi")
            vlang = {"mr": "mr", "en": "en", "hi": "hi", "hinglish": "hi"}[lang]
            fname = f"{r['msg_id']}.ogg"
            info = render.render_voice(OUT / "inputs" / fname, say, vlang, 30000 + nv, profile="clear")
            r.update(voice_file=fname, spoken=say, tts=info, file=fname,
                     dev_only_licence_note=("Hindi Piper voice CC BY-NC-SA: dev only" if vlang == "hi" else ""))
    (OUT / "labels.json").write_text(json.dumps(rows, indent=2, ensure_ascii=False) + "\n")
    (OUT / "scenario.json").write_text(json.dumps({
        "scenario_id": "owner-requests-dev", "kind": "owner_requests", "dev_only": True, "today": TODAY,
        "description": "60 owner requests with expected parses; 15 also as voice notes.", "labels": "labels.json"}, indent=2) + "\n")
    return {"requests": len(rows), "voice": nv}


if __name__ == "__main__":
    print(build())
