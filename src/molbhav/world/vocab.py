"""How suppliers write item names: a vocabulary kept apart from the catalogue's aliases.

The catalogue (world/catalogue.json) lists the aliases the owner's system knows. Real suppliers
write differently, and a generator that reused those aliases would turn item matching on the
hold-out into a lookup. Mentions here are composed from word lists, word orders, number words,
mixed script, brand-only references and typos. Whether a mention names one SKU or several is
computed against the catalogue, so labels stay right: a mention that fits several SKUs gets
`sku: null` and must be asked about.

NOT for tuning matching: `sie` should never read this file to add aliases. Gaps found on dev
labels go to `world`, which adds only plausible trader aliases and logs each one in
world/SOURCES.md. tests/world/test_vocab.py keeps the share of mentions that equal a catalogue
alias below 30%.
"""

from __future__ import annotations

import json
import random
import re
from pathlib import Path

from molbhav.world.catalogue_data import MR_DIGITS, NUM_WORDS

ROOT = Path(__file__).resolve().parents[3]
EN_NUM = {6: "six", 8: "eight", 10: "ten", 12: "twelve", 16: "sixteen", 20: "twenty",
          25: "twenty five", 32: "thirty two"}
HING_NUM = {6: "chhe", 8: "aath", 10: "das", 12: "baara", 16: "solah", 20: "bees", 25: "pachchis",
            32: "battis"}
# trader words for a rebar / for aggregate / for sand / for wire, by script
ROD = {"latin": ["sariya", "saria", "sarya", "saariya", "rod", "rebar", "tmt", "tmt bar", "steel",
                 "lohe ka saria", "iron rod", "bar"],
       "hi": ["सरिया", "सरीया", "रॉड", "टीएमटी", "लोहे का सरिया", "बार"],
       "mr": ["सळई", "सरिया", "रॉड", "टीएमटी", "सळया", "लोखंडी सळई"]}
GRADE_WORDS = ["fe500d", "Fe-500D", "500D", "fe 500 d", "FE500 D", "500 d", "fe500 D"]
GRADE_DEVA = ["फे५००डी", "५००डी", "फे 500डी", "500D", "Fe500D"]
BRANDS = {"UltraTech": ["ultratech", "ultra tech", "ultratek", "UTCL", "ultra-tech", "utech"],
          "ACC": ["acc", "A.C.C.", "acc cement", "a c c"],
          "Ambuja": ["ambuja", "ambuza", "ambuja cement", "ambujaa"],
          "Dalmia": ["dalmia", "dalmiya", "dalmia bharat"],
          "JK Lakshmi": ["jk lakshmi", "j k laxmi", "jk laxmi", "jk lakshmi cement"]}
BRANDS_DEVA = {"UltraTech": ["अल्ट्राटेक", "अल्ट्रा टेक", "अल्ट्राटैक", "यूटीसीएल"],
               "ACC": ["एसीसी", "ए सी सी", "ए.सी.सी."],
               "Ambuja": ["अंबुजा", "अम्बुजा", "ॲम्बुजा"],
               "Dalmia": ["डालमिया", "दालमिया"],
               "JK Lakshmi": ["जे के लक्ष्मी", "जेके लक्ष्मी"]}
CEMENT_TAIL = {"PPC": ["ppc", "PPC cement", "ppc bag", "ppc 50kg", "p.p.c.", "pozzolana"],
               "OPC53": ["opc 53", "53 grade", "opc53", "53 g", "OPC-53 grade", "ordinary 53"]}
CEMENT_TAIL_DEVA = {"PPC": ["पीपीसी", "ppc", "पीपीसी बॅग", "पीपीसी 50 किलो"],
                    "OPC53": ["ओपीसी 53", "53 ग्रेड", "ओपीसी५३", "५३ ग्रेड"]}


def _typo(rnd: random.Random, s: str, p: float = 0.2) -> str:
    words = s.split()
    if rnd.random() >= p:
        return s
    idx = [i for i, w in enumerate(words) if len(w) > 4 and w.isascii() and w.isalpha()]
    if not idx:
        return s
    i = rnd.choice(idx)
    w = words[i]
    k = rnd.randrange(1, len(w) - 1)
    op = rnd.choice(["drop", "swap", "double"])
    if op == "drop":
        w = w[:k] + w[k + 1:]
    elif op == "swap":
        w = w[:k] + w[k + 1] + w[k] + w[k + 2:] if k + 2 <= len(w) else w
    else:
        w = w[:k] + w[k] + w[k:]
    words[i] = w
    return " ".join(words)


def _num(rnd: random.Random, d: int, lang: str) -> str:
    """A diameter or size as digits, number words or mixed forms."""
    r = rnd.random()
    if lang == "hi":
        return rnd.choice([NUM_WORDS[d][0], str(d), str(d)]) if d in NUM_WORDS else str(d)
    if lang == "mr":
        if d in NUM_WORDS and r < 0.45:
            return NUM_WORDS[d][1]
        return str(d).translate(MR_DIGITS) if r < 0.7 else str(d)
    if r < 0.18 and d in EN_NUM:
        return EN_NUM[d] if lang == "en" else HING_NUM.get(d, str(d))
    return str(d)


def _mm(rnd: random.Random, lang: str) -> str:
    return rnd.choice({"latin": ["mm", " mm", "mm.", " m.m.", ""],
                       "hi": [" एमएम", " mm", " मिमी", " एम एम", "mm"],
                       "mr": [" एमएम", " mm", " मिमी", "mm", " एम.एम."]}[
        "latin" if lang in ("en", "hinglish") else lang])


def _attrs(item: dict) -> dict:
    sku = item["sku"]
    parts = sku.split("-")
    fam = parts[0]
    a: dict = {"family": fam}
    if fam == "TMT":
        a.update(d=int(parts[1]), grade=item.get("grade"))
    elif fam == "CEM":
        a.update(brand=item.get("brand"), cgrade=item.get("grade"))
    elif fam == "AGG":
        a.update(d=int(parts[1].removesuffix("MM")))
    elif fam == "SAND":
        a.update(kind=parts[1])
    elif fam == "WIRE":
        a.update(gauge=int(parts[2].removesuffix("G")))
    elif fam == "BLOCK":
        a.update(mm=int(parts[2]))
    return a


def _catalogue() -> list[dict]:
    return json.loads((ROOT / "world/catalogue.json").read_text())


def candidates(mention_attrs: dict) -> list[str]:
    """All catalogue SKUs consistent with what the mention actually says."""
    return [i["sku"] for i in _catalogue()
            if all(_attrs(i).get(k) == v for k, v in mention_attrs.items())]


def mention(rnd: random.Random, item: dict, lang: str, drop_prob: float = 0.2) -> tuple[str, list[str]]:
    """(text as a supplier might write it, SKUs it could mean). One SKU = unambiguous."""
    a = _attrs(item)
    fam = a["family"]
    deva = lang in ("hi", "mr")
    script = "latin" if not deva else lang
    said: dict = {"family": fam}
    drop = rnd.random() < drop_prob
    if fam == "TMT":
        d = a["d"]
        said["d"] = d
        n = _num(rnd, d, lang)
        w = rnd.choice(ROD[script])
        mm = _mm(rnd, lang)
        g = None
        if not drop:
            if a["grade"] == "Fe500":  # plain Fe500 steel: never say the D
                g = rnd.choice(["fe500", "Fe-500", "fe 500", "500 grade"] if not deva
                               else ["फे५००", "फे 500", "५०० ग्रेड"])
            else:
                g = rnd.choice(GRADE_DEVA if deva else GRADE_WORDS)
                if a["grade"] == "Fe550D":
                    g = g.replace("500", "550").replace("५००", "५५०")
            said["grade"] = a["grade"]
        form = rnd.randrange(6)
        core = [f"{n}{mm} {w}", f"{w} {n}{mm}", f"{n} no. {w}", f"{n} {'नंबर' if deva else 'number'} {w}",
                f"{n}{mm}{w}".replace(" ", ""), f"{w} {n}"][form]
        text = f"{core} {g}" if g and rnd.random() < 0.7 else (f"{g} {core}" if g else core)
    elif fam == "CEM":
        b = rnd.choice((BRANDS_DEVA if deva else BRANDS)[a["brand"]])
        said["brand"] = a["brand"]
        tail = ""
        if not drop:
            tail = rnd.choice((CEMENT_TAIL_DEVA if deva else CEMENT_TAIL)[a["cgrade"]])
            said["cgrade"] = a["cgrade"]
        text = f"{b} {tail}".strip() if rnd.random() < 0.8 else f"{tail} {b}".strip()
        if rnd.random() < 0.3:
            text += rnd.choice([" bag", " cement", " 50 kg"] if not deva else [" बॅग", " सिमेंट", " 50 किलो"])
    elif fam == "AGG":
        said["d"] = a["d"]
        n = _num(rnd, a["d"], lang)
        w = rnd.choice(["gitti", "khadi", "metal", "crush", "aggregate", "bajri", "kapchi", "stone chips"]
                       if not deva else ["गिट्टी", "खडी", "मेटल", "क्रश", "कपची"])
        mm = _mm(rnd, lang)
        text = rnd.choice([f"{n}{mm} {w}", f"{w} {n}{mm}", f"{n} no {w}"])
    elif fam == "SAND":
        if a["kind"] == "MSAND":
            said["kind"] = "MSAND"
            text = rnd.choice(["msand", "M-sand", "manufactured sand", "robo sand", "crush sand", "m sand"]
                              if not deva else ["एम सँड", "रोबो सँड", "क्रश सँड", "मशीन सँड", "एमसँड"])
        else:
            said["kind"] = "RIVER"
            text = rnd.choice(["river sand", "nadi ki ret", "nadi ret", "natural sand", "ret (river)"]
                              if not deva else ["नदी की रेत", "नदीची रेती", "रिवर सँड", "नदीची वाळू", "नैसर्गिक वाळू"])
    elif fam == "WIRE":
        g = a["gauge"]
        w = rnd.choice(["binding wire", "bandhan tar", "binding tar", "tar", "kali tar", "wire"]
                       if not deva else ["बाइंडिंग वायर", "बांधकाम तार", "बाईंडिंग तार", "तार", "काळी तार"])
        if drop:
            text = w
        else:
            said["gauge"] = g
            text = rnd.choice([f"{g} gauge {w}", f"{w} {g}g", f"{g}g {w}", f"{w} {g} no"]
                              if not deva else [f"{g} गेज {w}", f"{w} {g}g", f"{g}g {w}"])
        said["family"] = "WIRE"
    elif fam == "BLOCK":
        said["mm"] = a["mm"]
        text = rnd.choice([f"aac {a['mm']}mm", f"siporex {a['mm']}", f"{a['mm']} mm aac block", f"aac blk {a['mm']}"]
                          if not deva else [f"aac {a['mm']} मिमी", f"सिपोरेक्स {a['mm']}", f"एएसी ब्लॉक {a['mm']}"])
    else:
        text = rnd.choice(["cover block", "cover blk 25", "spacer"] if not deva else ["कवर ब्लॉक", "स्पेसर"])
        said = {"family": fam}
    text = _typo(rnd, text) if not deva else text
    return text.strip(), candidates(said)


def norm(s: str) -> str:
    return re.sub(r"[\W_]+", "", s.lower())


def catalogue_alias_norms() -> set[str]:
    return {norm(a) for i in _catalogue() for a in i["aliases"]}
