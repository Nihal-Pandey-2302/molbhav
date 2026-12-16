"""Indian number forms to numbers. Pure Python, no models.

`parse_numbers(text)` finds every number in text with its span:
  digits in Latin or Devanagari ("58", "५८"), Indian grouping ("1,23,456"), decimals,
  "5.5k", "58k", "2 lakh", "1.5 lakh", "३ करोड़", "Rs. 58/-", "₹58,500", "58 rs",
  number words in Hindi (full 1-99), Marathi (1-40, tens, and the common compounds) and
  romanised Hindi/Marathi (1-20, tens, and the compounds listed in ROMAN_COMPOUNDS),
  with multipliers sau/hazaar/lakh/crore and the fractions saade, sawa, paune, dedh, dhai.
Known limit: romanised compounds above 20 (e.g. "atthavan") work only if listed; the rest
come through as digits or are left out. Nothing here guesses: unparseable text yields no number.
"""

from __future__ import annotations

import contextlib
import contextvars
import functools
import re
import unicodedata
from dataclasses import dataclass

_DEV_DIGITS = str.maketrans("०१२३४५६७८९", "0123456789")


@dataclass
class Number:
    value: float
    start: int
    end: int
    text: str
    via: str  # "digits" | "suffix" | "words"
    money_marked: bool = False  # preceded/followed by ₹, Rs, रुपये, /-
    fuzzy: bool = False  # read through tolerant matching of a misspelt number word: low confidence


_HI = [
    "एक",
    "दो",
    "तीन",
    "चार",
    "पाँच,पांच",
    "छह,छः,छे",
    "सात",
    "आठ",
    "नौ",
    "दस",
    "ग्यारह",
    "बारह",
    "तेरह",
    "चौदह",
    "पंद्रह,पन्द्रह",
    "सोलह",
    "सत्रह",
    "अठारह",
    "उन्नीस",
    "बीस",
    "इक्कीस",
    "बाईस,बाइस",
    "तेईस,तेइस",
    "चौबीस",
    "पच्चीस",
    "छब्बीस",
    "सत्ताईस",
    "अट्ठाईस,अठाईस",
    "उनतीस",
    "तीस",
    "इकतीस",
    "बत्तीस",
    "तैंतीस,तेंतीस",
    "चौंतीस,चौतीस",
    "पैंतीस,पेंतीस",
    "छत्तीस",
    "सैंतीस,सैतीस",
    "अड़तीस",
    "उनतालीस,उन्तालीस",
    "चालीस",
    "इकतालीस",
    "बयालीस",
    "तैंतालीस,तिरतालीस",
    "चौवालीस,चवालीस",
    "पैंतालीस",
    "छियालीस",
    "सैंतालीस",
    "अड़तालीस",
    "उनचास,उंचास",
    "पचास",
    "इक्यावन",
    "बावन",
    "तिरपन,तिरेपन",
    "चौवन",
    "पचपन",
    "छप्पन",
    "सत्तावन",
    "अट्ठावन,अठावन",
    "उनसठ",
    "साठ",
    "इकसठ",
    "बासठ",
    "तिरसठ",
    "चौंसठ,चौसठ",
    "पैंसठ",
    "छियासठ",
    "सड़सठ",
    "अड़सठ",
    "उनहत्तर",
    "सत्तर",
    "इकहत्तर",
    "बहत्तर",
    "तिहत्तर",
    "चौहत्तर",
    "पचहत्तर",
    "छिहत्तर",
    "सतहत्तर",
    "अठहत्तर",
    "उन्यासी,उनासी",
    "अस्सी",
    "इक्यासी",
    "बयासी",
    "तिरासी",
    "चौरासी",
    "पचासी",
    "छियासी",
    "सत्तासी",
    "अट्ठासी,अठासी",
    "नवासी",
    "नब्बे",
    "इक्यानवे",
    "बानवे",
    "तिरानवे",
    "चौरानवे",
    "पंचानवे",
    "छियानवे",
    "सत्तानवे",
    "अट्ठानवे,अठानवे",
    "निन्यानवे",
]
_MR = [
    "एक",
    "दोन",
    "तीन",
    "चार",
    "पाच",
    "सहा",
    "सात",
    "आठ",
    "नऊ",
    "दहा",
    "अकरा",
    "बारा",
    "तेरा",
    "चौदा",
    "पंधरा",
    "सोळा",
    "सतरा",
    "अठरा",
    "एकोणीस",
    "वीस",
    "एकवीस",
    "बावीस",
    "तेवीस",
    "चोवीस",
    "पंचवीस",
    "सव्वीस",
    "सत्तावीस",
    "अठ्ठावीस,अठ्ठावीस",
    "एकोणतीस",
    "तीस",
    "एकतीस",
    "बत्तीस",
    "तेहतीस",
    "चौतीस",
    "पस्तीस",
    "छत्तीस",
    "सदतीस",
    "अडतीस",
    "एकोणचाळीस",
    "चाळीस",
]
_MR_TENS = {
    "पन्नास": 50,
    "साठ": 60,
    "सत्तर": 70,
    "ऐंशी": 80,
    "नव्वद": 90,
    "अठ्ठावन": 58,
    "अठ्ठावन्न": 58,
    "पंचावन्न": 55,
    "पंचेचाळीस": 45,
    "पंचेचाळीस ": 45,
    "पन्नास ": 50,
}
# romanised: variants separated by commas
_ROMAN = [
    "ek",
    "do,dho",
    "teen,tin",
    "char",
    "paanch,panch,paach,pach",
    "chhe,chhah,chhe,che,cheh,chah",
    "saat,sat",
    "aath,aat,ath",
    "nau,nav",
    "das,dus,daha",
    "gyarah,gyaarah,gyara",
    "barah,baarah,bara",
    "terah,tera",
    "chaudah,chauda",
    "pandrah,pandra,pandhra",
    "solah,sola",
    "satrah,satra",
    "atharah,athara",
    "unnis,unis",
    "bees,bis",
]
ROMAN_COMPOUNDS = {
    "pachees": 25,
    "pachchis": 25,
    "pachis": 25,
    "tees": 30,
    "tis": 30,
    "chalis": 40,
    "chaalis": 40,
    "pachaas": 50,
    "pachas": 50,
    "pannas": 50,
    "saath": 60,
    "sath": 60,
    "sattar": 70,
    "assi": 80,
    "nabbe": 90,
    "nabbay": 90,
    "pachpan": 55,
    "atthavan": 58,
    "athavan": 58,
    "atthawan": 58,
    "sattavan": 57,
    "chhappan": 56,
    "pachhattar": 75,
    "chalees": 40,
    "tees ": 30,
    "bais": 22,
    "bavis": 22,
    "pandhra": 15,
    "shambhar": 100,
    "shambar": 100,
}
WORDS: dict[str, float] = {}
for lst in (_HI, _MR, _ROMAN):
    for i, group in enumerate(lst, 1):
        for w in group.split(","):
            if lst is _ROMAN or i <= 99:
                WORDS.setdefault(w.strip(), float(i))
# the Hindi list has exactly 99 entries; Marathi 40
assert len(_HI) == 99, len(_HI)
assert len(_MR) == 40, len(_MR)
for w, v in {**_MR_TENS, **ROMAN_COMPOUNDS}.items():
    WORDS[w.strip()] = float(v)
WORDS.update(
    {
        "zero": 0,
        "शून्य": 0,
        "शुन्य": 0,
        "ten": 10,
        "dus": 10,
        "nau": 9,
        "daha": 10,
        "pandra": 15,
        "वीस": 20,
        "bees": 20,
        "tees": 30,
    }
)
MULT: dict[str, float] = {
    "sau": 100,
    "सौ": 100,
    "शे": 100,
    "शंभर": 100,
    "shambhar": 100,
    "सो": 100,
    "hazaar": 1e3,
    "hazar": 1e3,
    "hajar": 1e3,
    "hajaar": 1e3,
    "हज़ार": 1e3,
    "हजार": 1e3,
    "हजारों": 1e3,
    "lakh": 1e5,
    "lac": 1e5,
    "lakhs": 1e5,
    "लाख": 1e5,
    "लाख़": 1e5,
    "crore": 1e7,
    "karod": 1e7,
    "karor": 1e7,
    "करोड़": 1e7,
    "करोड": 1e7,
    "कोटी": 1e7,
}
FRACTION_PLUS_HALF = {"saade", "sade", "saadhe", "sadhe", "साढ़े", "साडे", "साढे", "साड़े"}
FRACTION_SAWA = {"sawa", "sava", "सवा", "सव्वा"}
FRACTION_PAUNE = {"paune", "पौने", "पावणे", "paavne", "pavne"}

for _i, _w in enumerate(
    [
        "one",
        "two",
        "three",
        "four",
        "five",
        "six",
        "seven",
        "eight",
        "nine",
        "ten",
        "eleven",
        "twelve",
        "thirteen",
        "fourteen",
        "fifteen",
        "sixteen",
        "seventeen",
        "eighteen",
        "nineteen",
        "twenty",
    ],
    1,
):
    WORDS[_w] = float(_i)
for _w, _v in {
    "thirty": 30,
    "forty": 40,
    "fifty": 50,
    "sixty": 60,
    "seventy": 70,
    "eighty": 80,
    "ninety": 90,
}.items():
    WORDS[_w] = float(_v)
MULT.update({"hundred": 100, "thousand": 1e3})
# Marathi fused hundreds: चारशे = 400, चौदाशे = 1400, दीडशे = 150, अडीचशे = 250
MR_HUNDREDS = {
    "दोनशे": 200,
    "तीनशे": 300,
    "चारशे": 400,
    "पाचशे": 500,
    "सहाशे": 600,
    "सातशे": 700,
    "आठशे": 800,
    "नऊशे": 900,
    "दीडशे": 150,
    "अडीचशे": 250,
    "सव्वाशे": 125,
    "एकशे": 100,
    "अकराशे": 1100,
    "बाराशे": 1200,
    "तेराशे": 1300,
    "चौदाशे": 1400,
    "पंधराशे": 1500,
    "सोळाशे": 1600,
    "सतराशे": 1700,
    "अठराशे": 1800,
    "एकोणीसशे": 1900,
    "एकवीसशे": 2100,
    "बावीसशे": 2200,
    "पंचवीसशे": 2500,
}
WORDS.update({w: float(v) for w, v in MR_HUNDREDS.items()})
MR_COMPOUNDS = {
    "एकेचाळीस": 41, "बेचाळीस": 42, "त्रेचाळीस": 43, "चव्वेचाळीस": 44, "पंचेचाळीस": 45,
    "सेहेचाळीस": 46, "सत्तेचाळीस": 47, "अठ्ठेचाळीस": 48, "एकोणपन्नास": 49, "एक्कावन्न": 51,
    "बावन्न": 52, "त्रेपन्न": 53, "चौपन्न": 54, "पंचावन्न": 55, "छप्पन्न": 56, "सत्तावन्न": 57,
    "अठ्ठावन्न": 58, "एकोणसाठ": 59, "एकसष्ट": 61, "बासष्ट": 62, "त्रेसष्ट": 63, "चौसष्ट": 64,
    "पासष्ट": 65, "सहासष्ट": 66, "सदुसष्ट": 67, "अडुसष्ट": 68, "एकोणसत्तर": 69,
}  # fmt: skip
WORDS.update({w: float(v) for w, v in MR_COMPOUNDS.items()})
# Marathi 41-99 that the list above lacked (a missing word let "छपन्न हजार" read as 1000: see tests/intake/test_number_forms.py).
# Several spellings per number, with and without the half-ZWJ some keyboards insert in "र्‍या".
_MR_MORE = {
    41: "एक्केचाळीस,एकेचाळीस", 46: "शेहेचाळीस,सेहेचाळीस,शेहचाळीस", 54: "चोपन्न,चौपन्न", 56: "छपन्न,छप्पन्न,छप्पन",
    57: "सत्तावन", 58: "अठ्ठावन", 61: "एकसष्ठ,एकसष्ट", 62: "बासष्ठ,बासष्ट", 63: "त्रेसष्ठ,त्रेसष्ट", 64: "चौसष्ठ,चौसष्ट",
    65: "पासष्ठ,पासष्ट", 66: "सहासष्ठ,सहासष्ट", 67: "सदुसष्ठ,सदुसष्ट", 68: "अडुसष्ठ,अडुसष्ट", 71: "एक्काहत्तर", 72: "बाहत्तर",
    73: "त्र्याहत्तर", 74: "चौर्\u200dयाहत्तर,चौऱ्याहत्तर,चौर्याहत्तर", 75: "पंच्याहत्तर", 76: "शहात्तर,शहाहत्तर",
    77: "सत्याहत्तर", 78: "अठ्ठ्याहत्तर,अठ्याहत्तर", 79: "एकोणऐंशी", 81: "एक्क्याऐंशी", 82: "ब्याऐंशी", 83: "त्र्याऐंशी",
    84: "चौर्\u200dयाऐंशी,चौऱ्याऐंशी,चौर्याऐंशी", 85: "पंच्याऐंशी", 86: "शहाऐंशी", 87: "सत्त्याऐंशी,सत्याऐंशी",
    88: "अठ्ठ्याऐंशी,अठ्याऐंशी", 89: "एकोणनव्वद", 91: "एक्क्याण्णव,एक्याण्णव", 92: "ब्याण्णव", 93: "त्र्याण्णव",
    94: "चौर्\u200dयाण्णव,चौऱ्याण्णव,चौर्याण्णव", 95: "पंच्याण्णव", 96: "शहाण्णव", 97: "सत्याण्णव,सत्त्याण्णव",
    98: "अठ्ठ्याण्णव,अठ्याण्णव", 99: "नव्व्याण्णव,नव्याण्णव",
}
for _v, _ws in _MR_MORE.items():
    for _w in _ws.split(","):
        WORDS[_w] = float(_v)
SINGLE = {
    "dedh": 1.5,
    "डेढ़": 1.5,
    "डेढ": 1.5,
    "दीड": 1.5,
    "deed": 1.5,
    "dhai": 2.5,
    "dhaai": 2.5,
    "ढाई": 2.5,
    "अडीच": 2.5,
    "adhai": 2.5,
    "आधा": 0.5,
    "aadha": 0.5,
    "adha": 0.5,
    "अर्धा": 0.5,
}

_DIGITS = r"[0-9०-९]+(?:,[0-9०-९]{2,3})*(?:\.[0-9०-९]+)?|\.[0-9०-९]+"
_SUFFIX = {"k": 1e3, "K": 1e3, "L": 1e5, "l": 1e5, "cr": 1e7, "Cr": 1e7, "m": 1e6, "M": 1e6}
_MONEY_BEFORE = re.compile(r"(?:₹|rs\.?|inr|रु\.?|रुपये|rupees?)\s*$", re.IGNORECASE)
_MONEY_AFTER = re.compile(
    r"^\s*(?:/-|-/|₹|rs\b\.?|inr\b|रु\.?|रुपये|रुपया|rupees?\b|rupaye\b)", re.IGNORECASE
)
_TOKEN = re.compile(
    rf"(?P<num>(?:{_DIGITS}))(?P<suf>(?:cr|Cr|k|K|L|l|m|M)(?![A-Za-z]))?"
    r"|(?P<word>[A-Za-zऀ-ॿ‌‍]+)"
)


def _to_float(s: str) -> float:
    return float(s.translate(_DEV_DIGITS).replace(",", ""))


# ---- tolerant matching of misspelt Hindi/Marathi number words (whisper output) -------------------
TOLERANT = contextvars.ContextVar("tolerant_numbers", default=False)


@contextlib.contextmanager
def tolerant_numbers(on: bool = True):
    """Within this block `parse_numbers` also reads number words spelt the way whisper garbles them
    ("चार्शे" for चारशे, "चाशे" for चारशे, "अठाविस" for अठ्ठावीस). Such numbers carry `fuzzy=True`."""
    tok = TOLERANT.set(on)
    try:
        yield
    finally:
        TOLERANT.reset(tok)


_STRIP = re.compile(
    "[\u0900-\u0903\u093a-\u094f\u0951-\u0957\u200c\u200d]"
)  # signs, halant, nukta etc.
_FOLD = str.maketrans({"श": "स", "ष": "स", "ण": "न", "ळ": "ल", "ङ": "न", "ञ": "न", "ऩ": "न", "ऱ": "र",
                       "आ": "अ", "इ": "अ", "ई": "अ", "उ": "अ", "ऊ": "अ", "ए": "अ", "ऐ": "अ", "ओ": "अ", "औ": "अ", "ऋ": "अ"})  # fmt: skip


def skeleton(w: str) -> str:
    """Consonant skeleton: vowel signs, halant, anusvara and nukta dropped, sibilants and nasals
    folded, doubled consonants collapsed. 'चार्शे', 'चारशे' and 'चारसे' all give 'चरस'."""
    w = unicodedata.normalize("NFD", w)
    w = _STRIP.sub("", w).translate(_FOLD)
    return re.sub(r"(.)\1+", r"\1", w)


def _lev(a: str, b: str) -> int:
    prev = list(range(len(b) + 1))
    for i, x in enumerate(a, 1):
        cur = [i]
        for j, y in enumerate(b, 1):
            cur.append(min(prev[j] + 1, cur[j - 1] + 1, prev[j - 1] + (x != y)))
        prev = cur
    return prev[-1]


@functools.lru_cache(maxsize=1)
def _skeleton_index() -> list[tuple[str, str, tuple]]:
    """(skeleton, word, value key) for every Devanagari number word and multiplier."""
    out = [(skeleton(w), w, ("n", v)) for w, v in WORDS.items() if not w.isascii()]
    out += [(skeleton(w), w, ("m", m)) for w, m in MULT.items() if not w.isascii()]
    return out


@functools.lru_cache(maxsize=4096)
def fuzzy_word(w: str) -> str | None:
    """The canonical number word a misspelt Devanagari token most plausibly is, or None. Distance
    is measured on consonant skeletons (at most 1 edit, 0 for skeletons shorter than 3), then on
    the raw spelling; a tie between different values is ambiguous and gives None."""
    if w.isascii() or not _STRIP.sub("", unicodedata.normalize("NFD", w)):
        return None
    for stem in ("हजार", "लाख"):  # case endings on a multiplier: हजारापेक्षा, हजारान, हजारांचा, हजारों
        if w.startswith(stem) and 1 <= len(w) - len(stem) <= 6:
            return stem
    s = skeleton(w)
    if len(s) < 2:
        return None
    best: list[tuple[int, int, str, tuple]] = []
    limit = 0 if len(s) < 3 else 1
    for sk, word, key in _skeleton_index():
        raw = _lev(w, word) if abs(len(w) - len(word)) <= 1 else 9
        d = _lev(s, sk) if abs(len(sk) - len(s)) <= 1 else 9
        if d == 0:
            ok = len(s) >= 3 or raw <= 1  # a two-consonant skeleton alone is too loose
        else:
            ok = (d <= limit or raw <= 1) and sk[:1] == s[:1] and sk[-1:] == s[-1:]
        if ok:  # same skeleton, or one edit inside it (first and last consonant must agree)
            best.append((d, raw, word, key))
    if not best:
        return None
    best.sort()
    top = [b for b in best if b[:2] == best[0][:2]]
    if len({b[3] for b in top}) > 1:
        # a tie between values: prefer plain hundreds and small numbers over thousands ("चाशे" is
        # चारशे 400 rather than चौदाशे 1400); the parse stays fuzzy, so grounding can still ask
        small = [
            b for b in top if b[3][0] == "n" and b[3][1] < 1000 or b[3][0] == "m" and b[3][1] <= 100
        ]
        if len({b[3] for b in small}) != 1:
            return None
        return small[0][2]
    return best[0][2]


_CTX_AFTER = re.compile(
    r"^\s*(?:रुपये|रुपए|रुपई|रुपे|रूपे|उपे|वुपे|उपये|रुपय|रू\b|रु\b|टन|तन|किलो|केजी|बॅग|बैग|बाग|दिन|दिवस|प्रतिशत|टक्के|%|एमएम|मिमी|mm)"
)
_COMPARE = {"पेक्षा", "पिक्षा", "पिक्शा", "पेक्शा", "कमी", "कम"}  # "less than": never a number word, even misheard
_CTX_LIMIT = re.compile(r"^\s*(?:पेक्षा|पिक्षा|से\s*कम|च्या\s*आत|के\s*अंदर|कमी|कम\b|under|below|less)")
_CTX_BEFORE = re.compile(r"(?<![\u0900-\u097F])(?:सरेट|रेट|भाव|दर)\s*$")


def _context_ok(text: str, start: int, end: int, value: float) -> bool:
    """A fuzzy parse is only trusted when it sits next to a price, unit or day word; otherwise
    ordinary words ("साहेब" is close to सहा) would turn into numbers."""
    return (
        bool(_CTX_AFTER.match(text[end : end + 14]))
        or bool(_CTX_BEFORE.search(text[max(0, start - 8) : start]))
        or (value >= 1000 and bool(_CTX_LIMIT.match(text[end : end + 14])))  # "55 हजारांपेक्षा कमी": a budget
    )


def parse_numbers(text: str, tolerant: bool | None = None) -> list[Number]:
    tolerant = TOLERANT.get() if tolerant is None else tolerant
    toks = [m for m in _TOKEN.finditer(text)]
    out: list[Number] = []
    i = 0
    while i < len(toks):
        m = toks[i]
        if m.group("num"):
            v = _to_float(m.group("num"))
            via, end = "digits", m.end("num")
            if m.group("suf"):
                v *= _SUFFIX[m.group("suf")]
                via, end = "suffix", m.end()
            j = i + 1
            # "2 lakh", "1.5 crore", "3 hazaar", "2 sau": digits followed by a multiplier word
            if (
                not m.group("suf")
                and j < len(toks)
                and toks[j].group("word")
                and toks[j].group("word").lower() in MULT
                and _gap_ok(text, m.end(), toks[j].start())
            ):
                v *= MULT[toks[j].group("word").lower()]
                via, end = "words", toks[j].end()
                j += 1
                if (
                    j < len(toks)
                    and toks[j].group("num")
                    and v >= 1000
                    and _gap_ok(text, end, toks[j].start())
                ):  # "1 hazaar 450" = 1450
                    tail = _to_float(toks[j].group("num"))
                    if tail < 1000:
                        v += tail
                        end = toks[j].end("num")
                        j += 1
            out.append(_mk(text, m.start(), end, v, via))
            i = j
            continue
        w = m.group("word").lower() if m.group("word").isascii() else m.group("word")
        if _is_numword(w) or (tolerant and fuzzy_word(w)):
            j, v, end, fz = _words(toks, i, text, tolerant)
            if fz and not _context_ok(text, m.start(), end, v):
                j, v, end, fz = _words(toks, i, text, False)  # not trusted: exact words only
            if j > i:
                num = _mk(text, m.start(), end, v, "words")
                num.fuzzy = fz or _bare_after_unknown_word(toks, i, text, w)
                out.append(num)
                i = j
                continue
        i += 1
    return out


_FILLER = {"rs", "rs.", "rupees", "rupee", "rupaye", "rupaya", "rupay", "inr", "ka", "ki", "ke", "se", "ko", "per", "for", "of", "at",
           "is", "hai", "rate", "price", "bhav", "bhaav", "daam", "dar", "around", "about", "approx", "just", "only", "sirf", "bas", "aur",
           "and", "the", "a", "ek", "rs", "रुपये", "रुपया", "रु", "का", "की", "के", "से", "को", "है", "भाव", "रेट", "दर", "सिर्फ", "बस", "और",
           "चा", "ची", "चे", "आहे", "फक्त", "भाव", "दराने"}


def _bare_after_unknown_word(toks, i: int, text: str, first_word: str) -> bool:
    """A multiplier with no number before it ("<word> hazaar") reads as 1000, so when the word right before it is not a number word we
    know ("bavan hazaar", a spelling the lists lack) the 1000 is a guess: mark the number unclear so the agent asks."""
    if first_word not in MULT or i == 0:
        return False
    prev = toks[i - 1]
    w = prev.group("word")
    if not w or not _gap_ok(text, prev.end(), toks[i].start()):
        return False
    w = w.lower() if w.isascii() else w
    return not _is_numword(w) and w not in _FILLER


def _gap_ok(text: str, a: int, b: int) -> bool:
    return text[a:b].strip() == ""


def _is_numword(w: str) -> bool:
    return (
        w in WORDS
        or w in MULT
        or w in FRACTION_PLUS_HALF
        or w in FRACTION_SAWA
        or w in FRACTION_PAUNE
        or w in SINGLE
    )


def _words(toks, i: int, text: str, tolerant: bool = False):
    """Greedy parse of a run of number words starting at toks[i]. Returns (next_i, value, end,
    used_fuzzy)."""
    used_fuzzy = False
    total = current = 0.0
    frac = None  # "half", "sawa", "paune"
    j, end, used = i, toks[i].end(), False
    prev_end = toks[i].start()
    while j < len(toks) and toks[j].group("word") and _gap_ok(text, prev_end, toks[j].start()):
        w = toks[j].group("word")
        w = w.lower() if w.isascii() else w
        if tolerant and not _is_numword(w) and w not in _COMPARE:
            canon = fuzzy_word(w)
            if canon:
                w, used_fuzzy = canon, True
        if w in FRACTION_PLUS_HALF:
            frac = "half"
        elif w in FRACTION_SAWA:
            frac = "sawa"
        elif w in FRACTION_PAUNE:
            frac = "paune"
        elif w in SINGLE:
            current += SINGLE[w]
            used = True
        elif w in WORDS:
            v = WORDS[w]
            if frac == "half":
                v += 0.5
            elif frac == "paune":
                v -= 0.25
            elif frac == "sawa":
                v += 0.25
            frac = None
            current += v
            used = True
        elif w in MULT:
            if current == 0 and frac:  # "sawa sau" = 125, "paune sau" = 75, "saade sau" = 150
                current = {"sawa": 1.25, "paune": 0.75, "half": 1.5}[frac]
            frac = None
            m = MULT[w]
            if m == 100:
                current = (current or 1) * 100
            else:
                total += (current or 1) * m
                current = 0.0
            used = True
        else:
            break
        end = toks[j].end()
        prev_end = end
        j += 1
    if not used:
        return i, 0.0, end, False
    return j, total + current, end, used_fuzzy


def _mk(text: str, s: int, e: int, v: float, via: str) -> Number:
    after = text[e : e + 12]
    before = text[max(0, s - 8) : s]
    marked = bool(_MONEY_BEFORE.search(before) or _MONEY_AFTER.match(after))
    # include a leading currency mark / trailing "/-" in nothing: span stays on the number itself
    return Number(round(v, 6), s, e, text[s:e], via, marked)  # 0.565 lakh is 56500.0, not 56499.99999999999


def first(text: str) -> Number | None:
    ns = parse_numbers(text)
    return ns[0] if ns else None
