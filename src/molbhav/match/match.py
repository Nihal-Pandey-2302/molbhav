"""match(raw_item, catalogue) -> MatchResult: bge-m3 dense retrieval over names and aliases,
bge-reranker on the top candidates, abstain (sku=None) when the score or the margin is too low.
Margin is tuned on world's dev labels only (bench/results/match-*/SUMMARY.md); min_score is a
conservative guess because the dev labels hold no out-of-catalogue items.
"""

from __future__ import annotations

import hashlib
import json
import math
import os
import re
from pathlib import Path

import numpy as np

from molbhav.contracts import Item, MatchResult
from molbhav.intake.numbers import parse_numbers
from molbhav.match.attrs import Fit
from molbhav.match.attrs import numbers as _numbers
from molbhav.match.attrs import words as _words
from molbhav.sie import Sie
from molbhav.sie.client import step

EMBED = "BAAI/bge-m3"
RERANK = "BAAI/bge-reranker-v2-m3"
TOP_K = 8
MISMATCH_FACTOR = 0.3  # a candidate that contradicts a stated size or grade keeps 30% of its score
_GRADE_RX = re.compile(r"(?:fe|फे|फ़े)\s*-?\s*([^\s,.;()]+(?:\s+[^\s,.;()]+){0,2})", re.IGNORECASE)
_SIZE_UNIT = re.compile(r"mm|एमएम|मिमी|number|नंबर|no\b|gauge|गेज|g\b|सुत्ता|sutta", re.IGNORECASE)


def stated_grade(text: str) -> str | None:
    """'Fe500D', 'फे 500डी', 'फे पाँच सौ डी', 'Fe 550' -> 'FE500D' / 'FE550'; None if no grade stated."""
    m = _GRADE_RX.search(text)
    if not m:
        return None
    ns = parse_numbers(m.group(1))
    if not ns or ns[0].value not in (415, 500, 550, 600):
        return None
    tail = m.group(1)[ns[0].end :].strip().lower()
    return f"FE{int(ns[0].value)}" + ("D" if tail[:1] == "d" or tail.startswith("डी") else "")


def stated_numbers(text: str) -> set[float]:
    return {n.value for n in parse_numbers(text)}


def compatible(item: Item, grade: str | None, nums: set[float]) -> bool:
    """False when the mention states a grade or a size that this catalogue item contradicts."""
    if grade and item.grade and item.grade.upper().replace(" ", "") != grade:
        return False
    sizes = [n.value for n in parse_numbers(item.name) if n.value not in (500, 550, 415, 600)]
    return not (sizes and nums - {500, 550, 415, 600} and sizes[0] not in nums)


_CATEGORY = {
    "CEM": r"cement|सिमेंट|सीमेंट|सेमेंट|सिमेन्ट",
    "TMT": r"saria|sariya|सरिया|सरीया|सळई|सळया|tmt|rebar|सळी",
    "AGG": r"metal|मेटल|खडी|gitti|गिट्टी|aggregate",
    "SAND": r"sand|सँड|सैंड|वाळू|रेती|बालू",
    "WIRE": r"wire|वायर|तार",
    "BLOCK": r"block|ब्लॉक|aac",
    "COVER": r"cover|कव्हर",
}
_CEMENT_GRADE = re.compile(r"\bppc\b|\bopc\s?-?(?:43|53)\b|पीपीसी|ओपीसी", re.IGNORECASE)


def categories_in(text: str) -> set[str]:
    return {k for k, rx in _CATEGORY.items() if re.search(rx, text, re.IGNORECASE)}


def cement_grade(text: str) -> str | None:
    m = _CEMENT_GRADE.search(text)
    if not m:
        return None
    g = re.sub(r"[\s-]", "", m.group()).upper()
    return {"पीपीसी": "PPC", "ओपीसी": "OPC53"}.get(g, "OPC53" if g.startswith("OPC") else g)


def brand_tokens(items: list[Item]) -> dict[str, set[str]]:
    """brand -> tokens that appear only in that brand's names and aliases (derived from the
    catalogue, so Devanagari spellings come from world's aliases, not from code)."""
    toks: dict[str, set[str]] = {}
    for i in items:
        if i.brand:
            t = toks.setdefault(i.brand.lower(), set())
            for a in [i.name, *i.aliases]:
                t.update(re.findall(r"[\w\u0900-\u097F]+", a.lower()))
    out = {}
    for b, t in toks.items():
        others = set().union(*(v for k, v in toks.items() if k != b)) if len(toks) > 1 else set()
        out[b] = {w for w in t - others if len(w) >= 3}
    # tokens also used by items with no brand (e.g. generic words) are not distinctive
    generic = {
        w
        for i in items
        if not i.brand
        for a in [i.name, *i.aliases]
        for w in re.findall(r"[\w\u0900-\u097F]+", a.lower())
    }
    return {b: w - generic for b, w in out.items()}


def spec_compatible(item: Item, text: str, brands: dict[str, set[str]]) -> bool:
    """Category, brand and cement-grade checks on top of `compatible` (size and Fe grade)."""
    cats = categories_in(text)
    if cats and item.sku.split("-")[0] not in cats:
        return False
    words = set(re.findall(r"[\w\u0900-\u097F]+", text.lower()))
    said = {b for b, t in brands.items() if t & words}
    if said and item.brand and item.brand.lower() not in said:
        return False
    cg = cement_grade(text)
    return not (cg and item.sku.startswith("CEM") and item.grade and item.grade != cg)


# FS51: words that name a class of item, not an item; and words that only carry a size, unit or filler.
GENERIC_WORDS = {"sand", "cement", "tmt", "saria", "sariya", "sarya", "bar", "steel", "wire", "aggregate",
                 "सिमेंट", "सीमेंट", "सरिया", "सळई", "वाळू"}
UNIT_WORDS = {"mm", "kg", "bag", "number", "no", "gauge", "ton", "tonne", "qtl", "per", "for", "of", "ka", "ki", "ke", "rate",
              "price", "grade", "pcs", "piece", "एमएम", "मिमी", "किलो"}

MIN_SCORE = 0.55  # dev: correct matches score >= 0.647; no out-of-catalogue negatives to tune on
MIN_MARGIN = 0.05  # tuned on dev (bench/results/match-*/SUMMARY.md)


def _sig(x: float) -> float:
    return 1 / (1 + math.exp(-x))


class Matcher:
    def __init__(
        self,
        catalogue: list[Item] | dict[str, Item],
        client: Sie | None = None,
        min_score: float = MIN_SCORE,
        min_margin: float = MIN_MARGIN,
    ):
        self.s = client or Sie()
        if isinstance(catalogue, dict):
            catalogue = list(catalogue.values())
        self.cat = {i.sku: i for i in catalogue}
        self.brands = brand_tokens(catalogue)
        self.fit = Fit(catalogue)
        self.min_score, self.min_margin = min_score, min_margin
        self.docs: list[tuple[str, str]] = [
            (i.sku, t) for i in catalogue for t in [i.name, *i.aliases]
        ]
        m = self._doc_embeddings([d for _, d in self.docs])
        self.vecs = m / np.linalg.norm(m, axis=1, keepdims=True)

    def _doc_embeddings(self, docs: list[str]) -> np.ndarray:
        """The catalogue is static: embed it once per (model, catalogue text) and reuse the file.
        Key = hash of the model id and every name and alias, so any catalogue edit re-embeds."""
        root = os.environ.get("MOLBHAV_EMBED_CACHE", "bench/cache/embeddings")
        path = None
        if root != "off":
            key = hashlib.sha256(json.dumps([EMBED, docs], ensure_ascii=False).encode()).hexdigest()
            path = Path(root) / f"{key[:32]}.npy"
            if path.exists():
                return np.load(path)
        res = self.s.encode(EMBED, docs, output_types=["dense"])
        m = np.array([r["dense"] for r in res], dtype=np.float32)
        if path is not None:
            path.parent.mkdir(parents=True, exist_ok=True)
            np.save(path, m)
        return m

    def _underspecified(self, raw_item: str) -> str | None:
        """FS51: a name that only gives a class of item ("sand", "cement"), or only a brand that sells several grades
        ("ultratech cement", "अल्ट्राटेक सिमेंट"), is not enough to pick one item: ask, whatever the reranker thinks."""
        c = {w for w in re.findall(r"[a-z]+|[ऀ-ॿ]+", raw_item.lower()) if w not in UNIT_WORDS}  # single letters count ("m sand")
        c = {w[:-1] if len(w) > 4 and w.endswith("s") else w for w in c}
        if not c or _numbers(raw_item, drop_qty=True):
            return None
        if c <= GENERIC_WORDS:
            return "only a category word: several items fit"
        for b, toks in self.brands.items():
            n = sum(1 for i in self.cat.values() if (i.brand or "").lower() == b)
            if n >= 2 and c & toks and c <= (toks | GENERIC_WORDS):
                return f"only the brand ({b}): it sells several grades"
        return None

    def _shares_word(self, raw_item: str, sku: str) -> bool:
        """FS51: does any content word of the query (spelling-tolerant) appear in the item's name or aliases? A match made on a size
        alone ("plywood 18 mm" = the 18 gauge wire) shares none."""
        import difflib

        c = {w for w in _words(raw_item) if w not in UNIT_WORDS}
        if not c:
            return True
        item = self.cat[sku]
        docw = {w for a in [item.name, *item.aliases] for w in _words(a)}
        return any(w in docw or (len(w) >= 4 and difflib.get_close_matches(w, docw, n=1, cutoff=0.8)) for w in c)

    @staticmethod
    def _attrs_confirm(raw_item: str, ranked: list, fac: dict | None) -> bool:
        """The reranker is unsure (siblings, short mentions) but the catalogue's own words and numbers single one item
        out: its fit is complete and every other candidate's is clearly worse. Needs a reranker floor of 0.2."""
        if not fac or not ranked or ranked[0][1] < 0.2:
            return False
        top = ranked[0][0]
        others = [f for k, f in fac.items() if k != top]
        return fac[top] >= 0.99 and all(f <= 0.7 * fac[top] for f in others)

    def match(self, raw_item: str) -> MatchResult:
        q = self.s.encode(EMBED, raw_item, output_types=["dense"], is_query=True)["dense"]
        q = np.asarray(q, dtype=np.float32)
        sims = self.vecs @ (q / np.linalg.norm(q))
        best: dict[str, int] = {}  # sku -> index of its best doc
        for i in np.argsort(-sims):
            best.setdefault(self.docs[i][0], int(i))
            if len(best) >= TOP_K:
                break
        skus = list(best)
        texts = [self.docs[best[k]][1] for k in skus]
        if os.environ.get("MOLBHAV_MATCH_ATTRS", "on") == "on":  # siblings the dense top-K missed but the size and nouns fit
            extra = sorted((k for k in self.cat if k not in best), key=lambda k: -self.fit.factor(raw_item, k))
            for k in extra[:6]:
                if self.fit.factor(raw_item, k) >= 0.95:
                    skus.append(k)
                    texts.append(self.cat[k].name)
        sc = self.s.score(RERANK, raw_item, texts)["scores"]
        probs = {skus[int(e["item_id"])]: _sig(e["score"]) for e in sc}
        grade, nums = stated_grade(raw_item), stated_numbers(raw_item)
        probs = {
            k: v
            if compatible(self.cat[k], grade, nums)
            and spec_compatible(self.cat[k], raw_item, self.brands)
            else v * MISMATCH_FACTOR
            for k, v in probs.items()
        }
        fac = None
        if os.environ.get("MOLBHAV_MATCH_ATTRS", "on") == "on":  # sizes, dimensions and product nouns from the catalogue's own text
            fac = {k: self.fit.factor(raw_item, k) for k in probs}
            top_f = max(fac.values()) or 1.0  # relative: the best-fitting candidate keeps its reranker score
            probs = {k: v * fac[k] / top_f for k, v in probs.items()}
        ranked = sorted(probs.items(), key=lambda kv: -kv[1])
        alts = [{"sku": k, "score": round(v, 4)} for k, v in ranked]
        top, top_s = ranked[0]
        margin = top_s - (ranked[1][1] if len(ranked) > 1 else 0.0)
        if top_s < self.min_score and self._attrs_confirm(raw_item, ranked, fac) and self._shares_word(raw_item, top):
            under = self._underspecified(raw_item)
            if under:
                return MatchResult(raw_item, None, top_s, margin, alts, under)
            return MatchResult(raw_item, top, top_s, margin, alts, "matched on size and name")
        if top_s < self.min_score:
            return MatchResult(raw_item, None, top_s, margin, alts, "below score threshold")
        if margin < self.min_margin:
            return MatchResult(raw_item, None, top_s, margin, alts, "margin to runner-up too small")
        under = self._underspecified(raw_item)
        if under:
            return MatchResult(raw_item, None, top_s, margin, alts, under)
        return MatchResult(raw_item, top, top_s, margin, alts, "matched")


@step("match")
def match(
    raw_item: str, catalogue: list[Item] | dict[str, Item], client: Sie | None = None
) -> MatchResult:
    return Matcher(catalogue, client).match(raw_item)
