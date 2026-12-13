"""Attribute fit for near-sibling items (sizes, dimensions, grades, product nouns), computed from the catalogue's own
names and aliases, so a wide catalogue needs no per-family rules.

`Fit(items)` precomputes for each item the words and the numbers of its name and aliases (sizes in mm and inch forms,
"40x40x5" split, "3/4" and "½" as 0.75 and 0.5). For a mention:
  - `lexical`: the share of the mention's catalogue words (words some item uses; units and filler excluded) that the
    item also uses. "pvc pipe 20" is 1.0 for the PVC pipe and 0.5 for the CPVC pipe, the elbow and the ball valve.
  - `numeric`: the share of the mention's numbers (not quantities like "5 piece" or "3 m") that the item's text has.
  - `factor` = (0.25 + 0.75 lexical) x (0.3 + 0.7 numeric): multiplies the reranker's score, which saturates between
    siblings. When nothing separates the siblings the factor is equal and the matcher abstains as before, now with
    `missing`: the attribute (size, grade, thickness, ...) that differs among the top candidates.
"""

from __future__ import annotations

import re

FRACTIONS = {"½": 0.5, "¼": 0.25, "¾": 0.75, "⅓": 0.33, "⅔": 0.67}
WORDS = {"aadha": 0.5, "adha": 0.5, "aadhe": 0.5, "आधा": 0.5, "dedh": 1.5, "डेढ़": 1.5, "dhai": 2.5, "ढाई": 2.5}
UNITS = {"mm", "cm", "m", "ft", "inch", "inches", "in", "kg", "bag", "bags", "per", "sq", "sqmm", "ltr", "litre", "liter", "ml", "no",
         "number", "nos", "gauge", "pcs", "piece", "pieces", "length", "the", "and", "for", "with", "ka", "ki", "ke", "chahiye", "kitne",
         "एमएम", "मिमी", "इंच", "फुट", "नंबर", "गेज", "का", "की", "के", "चाहिए", "पाहिजे", "पाहिजेत"}  # fmt: skip
QTY = re.compile(r"^\s*(?:pcs|piece|pieces|nos|no\b|bags?|kg|m\b|meter|metre|mtr|length|rod|bundle|coil|tonne|ton|ltr|litre)", re.IGNORECASE)
_NUM = re.compile(r"(\d+)\s*/\s*(\d+)|(\d+(?:\.\d+)?)|([½¼¾⅓⅔])")
_WORD = re.compile(r"[a-z]{2,}|[ऀ-ॿ]+")


def stem(w: str) -> str:
    return w[:-1] if len(w) > 4 and w.endswith("s") and not w.endswith("ss") else w


def words(text: str) -> set[str]:
    return {stem(w) for w in _WORD.findall(text.lower())}


def numbers(text: str, drop_qty: bool = False) -> set[float]:
    t = text.lower().replace("×", "x")
    out: set[float] = set()
    for m in _NUM.finditer(t):
        if drop_qty and QTY.match(t[m.end() : m.end() + 12]) and not t[m.end() : m.end() + 12].lstrip().startswith(("kg bag", "kg b")):
            continue
        if m.group(1):
            out.add(round(int(m.group(1)) / int(m.group(2)), 2) if int(m.group(2)) else 0)
        elif m.group(3):
            out.add(float(m.group(3)))
        elif m.group(4):
            out.add(FRACTIONS[m.group(4)])
    out |= {v for w, v in WORDS.items() if re.search(rf"\b{re.escape(w)}\b", t)}
    return out


class Fit:
    def __init__(self, items):
        self.doc_words: dict[str, set[str]] = {}
        self.doc_nums: dict[str, set[float]] = {}
        for it in items:
            text = " ".join([it.name, *it.aliases])
            self.doc_words[it.sku] = words(text)
            self.doc_nums[it.sku] = numbers(text)
        self.vocab = set().union(*self.doc_words.values()) - UNITS if self.doc_words else set()

    def lexical(self, mention: str, sku: str) -> float:
        known = (words(mention) & self.vocab) - UNITS
        return 1.0 if not known else len(known & self.doc_words[sku]) / len(known)

    def numeric(self, mention: str, sku: str) -> float:
        nums = numbers(mention, drop_qty=True)
        return 1.0 if not nums else len(nums & self.doc_nums[sku]) / len(nums)

    def factor(self, mention: str, sku: str) -> float:
        return (0.25 + 0.75 * self.lexical(mention, sku)) * (0.3 + 0.7 * self.numeric(mention, sku))

    def missing(self, skus: list[str], mention: str) -> str | None:
        """What differs among the candidates and the mention does not say: a size/dimension (numbers), else a word."""
        nums = [self.doc_nums[s] for s in skus]
        if len(nums) > 1 and any(n != nums[0] for n in nums) and not numbers(mention, drop_qty=True) & set.union(*nums):
            return "size"
        ws = [self.doc_words[s] - UNITS for s in skus]
        diff = set.union(*ws) - set.intersection(*ws) if len(ws) > 1 else set()
        return "type" if diff else None
