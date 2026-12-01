"""match(raw_item, catalogue) -> MatchResult: bge-m3 dense retrieval over names and aliases,
bge-reranker on the top candidates, abstain (sku=None) when the score or the margin is too low.
Thresholds are tuned on world's dev labels only (see bench/results). Defaults are placeholders.
"""

from __future__ import annotations

import math

import numpy as np

from molbhav.contracts import Item, MatchResult
from molbhav.sie import Sie

EMBED = "BAAI/bge-m3"
RERANK = "BAAI/bge-reranker-v2-m3"
TOP_K = 5
MIN_SCORE = 0.5  # placeholder until tuned
MIN_MARGIN = 0.15  # placeholder until tuned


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
        self.min_score, self.min_margin = min_score, min_margin
        self.docs: list[tuple[str, str]] = [
            (i.sku, t) for i in catalogue for t in [i.name, *i.aliases]
        ]
        res = self.s.encode(EMBED, [d for _, d in self.docs], output_types=["dense"])
        m = np.array([r["dense"] for r in res], dtype=np.float32)
        self.vecs = m / np.linalg.norm(m, axis=1, keepdims=True)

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
        sc = self.s.score(RERANK, raw_item, texts)["scores"]
        probs = {skus[int(e["item_id"])]: _sig(e["score"]) for e in sc}
        ranked = sorted(probs.items(), key=lambda kv: -kv[1])
        alts = [{"sku": k, "score": round(v, 4)} for k, v in ranked]
        top, top_s = ranked[0]
        margin = top_s - (ranked[1][1] if len(ranked) > 1 else 0.0)
        if top_s < self.min_score:
            return MatchResult(raw_item, None, top_s, margin, alts, "below score threshold")
        if margin < self.min_margin:
            return MatchResult(raw_item, None, top_s, margin, alts, "margin to runner-up too small")
        return MatchResult(raw_item, top, top_s, margin, alts, "matched")


def match(
    raw_item: str, catalogue: list[Item] | dict[str, Item], client: Sie | None = None
) -> MatchResult:
    return Matcher(catalogue, client).match(raw_item)
