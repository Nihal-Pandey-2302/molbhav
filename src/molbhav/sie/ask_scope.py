"""What a purchases question is about, from the catalogue (never a hard-coded list): the items, family, brand and size the
owner named, and, when nothing in the catalogue fits, an honest "I don't see X in your purchases" instead of a wider scope.

`resolve(question, items)` -> Scope(skus, label, how) or None:
  1. an alias or name of an item found in the question (longest wins): that item;
  2. else a family word (a word most names and aliases of one SKU family share: "pipe", "plywood", "tile", "paint",
     "cement"...): the family, narrowed by a size, grade or brand named in the question when that leaves some items;
  3. else None: the caller declines or asks, it never widens to the whole history.
Families are SKU prefixes (PIPE-PVC-20 -> PIPE); their words are counted from the catalogue's own names and aliases.
"""

from __future__ import annotations

import re
from collections import Counter, defaultdict
from dataclasses import dataclass, field

GENERIC = {"mm", "kg", "bag", "per", "inch", "the", "and", "length", "ft", "pcs", "litre", "ltr", "grade", "size", "number", "no",
           "wire", "coil", "tin", "pail", "type", "for", "with", "sq", "pipe3"}  # fmt: skip
WORD = re.compile(r"[\wऀ-ॿ.']+")


# Everyday Hindi/Marathi/Hinglish words for products, as the English word the catalogue's families use (resolved in code)
TRANSLATE = {
    "सीमेंट": "cement", "सिमेंट": "cement", "सीमेन्ट": "cement", "सरिया": "tmt", "सळई": "tmt", "सळया": "tmt", "स्टील": "tmt", "लोहा": "tmt",
    "steel": "tmt", "saria": "tmt", "sariya": "tmt", "iron": "tmt", "ईंट": "brick", "ईंटें": "brick", "वीट": "brick", "विटा": "brick",
    "int": "brick", "टाइल": "tile", "टाइल्स": "tile", "फरशी": "tile", "पाइप": "pipe", "पाईप": "pipe", "रेत": "sand", "वाळू": "sand",
    "रेती": "sand", "पेंट": "paint", "रंग": "paint", "प्लाईवुड": "plywood", "प्लायवुड": "plywood", "गिट्टी": "aggregate", "खडी": "aggregate",
}  # fmt: skip


def translate(question: str) -> str:
    """The question plus the English product word for any everyday Hindi/Marathi word in it."""
    extra = [TRANSLATE[t] for t in toks(question) if t in TRANSLATE]
    return question + (" " + " ".join(extra) if extra else "")


def toks(text: str) -> list[str]:
    return [t.strip(".'").lower() for t in WORD.findall(text) if t.strip(".'")]


def stem(w: str) -> str:
    return w[:-1] if len(w) > 4 and w.endswith("s") and not w.endswith("ss") else w


@dataclass
class Scope:
    skus: list[str]
    label: str
    how: str
    family: str | None = None
    notes: list[str] = field(default_factory=list)


def family_words(items: list[dict]) -> dict[str, set[str]]:
    """family prefix -> words that most of its names and aliases contain, counted from the catalogue. A word several
    families use belongs to the one whose names use it most ("cement" is CEM's, not tile adhesive's)."""
    by: dict[str, list[set[str]]] = defaultdict(list)
    for it in items:
        by[it["sku"].split("-")[0]].append(
            {
                stem(t)
                for t in toks(" ".join([it["name"], *it.get("aliases", [])]))
                if not t.replace(".", "").isdigit()
            }
        )
    share: dict[str, dict[str, float]] = {}
    for fam, docs in by.items():
        cnt: Counter = Counter()
        for d in docs:
            cnt.update(d)
        share[fam] = {
            w: c / len(docs)
            for w, c in cnt.items()
            if c / len(docs) >= 0.5 and len(w) >= 3 and w not in GENERIC
        }
    owner: dict[str, str] = {}
    for fam, ws in share.items():
        for w, sh in ws.items():
            if w not in owner or sh > share[owner[w]][w]:
                owner[w] = fam
    return {fam: {w for w, o in owner.items() if o == fam} for fam in by}


def content(alias: str) -> set[str]:
    return {
        stem(t)
        for t in toks(alias)
        if not t.replace(".", "").isdigit()
        and t not in GENERIC
        and len(t) >= 2
        and not re.fullmatch(r"\d+\w{0,3}", t)
    }


def _numbers(text: str) -> set[str]:
    return {n for n in re.findall(r"\d+(?:\.\d+)?", text.replace("½", "0.5"))}


def resolve(question: str, items: list[dict]) -> Scope | None:
    qs = {stem(t) for t in toks(question)}
    by_sku = {i["sku"]: i for i in items}
    # 1. items whose alias says what the question says: every content word of some alias is in the question
    score: dict[str, int] = {}
    for it in items:
        for a in [it["name"], *it.get("aliases", [])]:
            c = content(a)
            if c and c <= qs and (len(c) >= 2 or len(c) == 1 and len(next(iter(c))) >= 4):
                score[it["sku"]] = max(score.get(it["sku"], 0), len(c))
    how, fam = "named item", None
    fw = family_words(items)
    if (
        score and max(score.values()) == 1
    ):  # one word alone: if it is a family's word, the question is about the family
        word_fams = [f for f, ws in fw.items() if ws & qs]
        if word_fams:
            score = {}
    if score:
        top = max(score.values())
        skus = [k for k, v in score.items() if v == top]
        fam = skus[0].split("-")[0]
    else:
        fams = [f for f, ws in fw.items() if ws & qs]
        if not fams:
            return None
        fam = max(fams, key=lambda f: len(fw[f] & qs))
        skus = [i["sku"] for i in items if i["sku"].startswith(fam + "-") or i["sku"] == fam]
        how = "family word"
    notes = []
    nums = _numbers(question)
    narrowed = [
        s
        for s in skus
        if nums
        and nums <= _numbers(by_sku[s]["name"] + " " + " ".join(by_sku[s].get("aliases", [])))
    ]
    if narrowed and len(narrowed) < len(skus):
        skus, notes = narrowed, notes + [f"size {'/'.join(sorted(nums))}"]
    brands = [
        s
        for s in skus
        if by_sku[s].get("brand") and stem(by_sku[s]["brand"].lower().split()[0]) in qs
    ]
    if brands:
        skus, notes = brands, notes + ["brand"]
    flat = " ".join(toks(question)).replace(" ", "")
    grade = [s for s in skus if by_sku[s].get("grade") and by_sku[s]["grade"].lower() in flat]
    if grade:
        skus = grade
    label = (
        by_sku[skus[0]]["name"]
        if len(skus) == 1
        else (
            sorted(qs & ({w for s in skus for w in content(by_sku[s]["name"])}), key=len)
            or [fam.lower()]
        )[-1]
        + f" ({len(skus)} items)"
    )
    return Scope(skus, label, how, fam, notes)


def families_bought(items: list[dict], skus_bought: set[str]) -> list[str]:
    """Short names of what the owner has bought, for a 'did you mean' line: one word per family, from the catalogue."""
    fw = family_words(items)
    fams = {i["sku"].split("-")[0] for i in items if i["sku"] in skus_bought}
    return [min(fw[f], key=len) if fw.get(f) else f.lower() for f in sorted(fams)]
