"""Language tags for the Devanagari aliases of the wide catalogue (FW18).

    uv run python -m molbhav.world.alias_langs        -> world/wide/alias_langs.json

Each Devanagari alias gets "hi", "mr" or "both". A Marathi supplier must not be given a Hindi-only word
(and the reverse), so eval's generator and sie's matcher can draw by language:

    from molbhav.world.alias_langs import aliases_for
    aliases_for(sku, "mr")     # Devanagari aliases a Marathi supplier may use (mr and both)

Rule: an alias is tagged by the words it contains. A word in HI_ONLY (सीमेंट, ईंट, पाइप, दीवार, का, की ...) or
MR_ONLY (सळई, सिमेंट, वीट, पाईप, भिंतीची, चा, वीस ...) decides; words in neither list (एमएम, ब्लॉक, वायर, digits,
brand loanwords) are shared. An alias with words from both lists is code-mixed: it is listed under `mixed` in the
output file and tagged by an explicit entry in OVERRIDES (every such alias must have one). Latin-script aliases are
not tagged. Reviewed by eye against Hindi and Marathi spelling and vocabulary; a native speaker's check is still
advisable before a measured claim.
"""

from __future__ import annotations

import json
import re
from pathlib import Path

ROOT = Path(__file__).resolve().parents[3]
OUT = ROOT / "world/wide/alias_langs.json"
DEVA = re.compile(r"[ऀ-ॿ]")

HI_ONLY = set(["सीमेंट", "ईंट", "पाइप", "टाइल", "बाइंडिंग", "का", "की", "छह", "दस", "बारह", "सोलह", "पच्चीस", "पचास", "चालीस", "बीस", "छानी", "हुई", "रेत", "नदी", "गिट्टी", "दीवार", "बाहरी", "गरम", "पानी", "चिपकाने", "गोंद", "फ्लाई", "ऐश", "सैंड", "चैनल", "एंगल", "कील", "विट्रिफाइड", "बिरला", "स्क्वायर"])
MR_ONLY = set(["सळई", "सिमेंट", "वीट", "पाईप", "पीव्हीसी", "टाईल", "स्क्वेअर", "वीस", "सोळा", "पंचवीस", "चाळीस", "सहा", "दहा", "बारा", "पन्नास", "खडी", "वाळू", "रेती", "पोकळ", "काँक्रीट", "भिंतीची", "भिंतीचा", "नदीची", "मातीची", "भट्टीची", "प्लायवूड", "सँड", "सॅंड", "एमसँड", "प्लास्टरची", "खिळे", "पत्रा", "अँगल", "फ्लॅट", "चॅनल", "बॉलवॉल्व्ह", "सॉल्व्हेंट", "सांडपाणी", "आतील", "बाहेरील", "कोपरा", "सीपीव्हीसी", "एनॅमल", "अॅडेसिव्ह", "व्हिट्रिफाईड", "बाईंडिंग", "बॅग", "बांधकाम", "फ्लायअॅश", "ॲम्बुजा", "बिर्ला", "फ्लाय", "ऍश", "चा", "ची", "लिटर", "लोखंडी", "ट्रॅक्टर", "माती"])
# code-mixed aliases (words from both lists) and any other call that needs a decision: alias -> tag
OVERRIDES: dict[str, str] = {}


def tag_alias(alias: str) -> tuple[str, list[str], list[str]]:
    toks = re.findall(r"[ऀ-ॿ]+", alias)
    hi = [t for t in toks if t in HI_ONLY]
    mr = [t for t in toks if t in MR_ONLY]
    if alias in OVERRIDES:
        return OVERRIDES[alias], hi, mr
    if hi and mr:
        return "mixed", hi, mr
    return ("hi" if hi else "mr" if mr else "both"), hi, mr


def build() -> dict:
    cat = json.loads((ROOT / "world/wide/catalogue.json").read_text())
    out: dict = {}
    mixed, counts = [], {"hi": 0, "mr": 0, "both": 0}
    for it in cat:
        tags = {}
        for a in it["aliases"]:
            if not DEVA.search(a):
                continue
            t, hi, mr = tag_alias(a)
            if t == "mixed":
                mixed.append({"sku": it["sku"], "alias": a, "hi_words": hi, "mr_words": mr})
                continue
            tags[a] = t
            counts[t] += 1
        if tags:
            out[it["sku"]] = tags
    return {"tags": out, "counts": counts, "mixed": mixed,
            "note": "hi = Hindi only, mr = Marathi only, both = shared; see molbhav.world.alias_langs"}


def aliases_for(sku: str, lang: str) -> list[str]:
    """Devanagari aliases a supplier writing in `lang` ('hi' or 'mr') may use for `sku`."""
    tags = json.loads(OUT.read_text())["tags"].get(sku, {})
    return [a for a, t in tags.items() if t in (lang, "both")]


if __name__ == "__main__":
    r = build()
    OUT.write_text(json.dumps(r, indent=2, ensure_ascii=False) + "\n")
    print(r["counts"], "mixed:", len(r["mixed"]))
    for m in r["mixed"]:
        print(m)
