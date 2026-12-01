"""Matcher logic against a fake SIE client (recorded-shape responses); live check is the smoke."""

import numpy as np

from molbhav.contracts import Item
from molbhav.match import Matcher

CAT = [
    Item("TMT-12", "TMT bar 12 mm Fe500D", "tonne", 0.18, ["12 mm sariya", "बारा एमएम सळई"]),
    Item("TMT-8", "TMT bar 8 mm", "tonne", 0.18, ["8 mm sariya"]),
    Item("CEM-OPC53", "OPC cement 53 grade", "bag", 0.28, ["ultratech 53"]),
]


class Fake:
    """Embeds by keyword; reranker scores a doc by keyword overlap (logit)."""

    def _vec(self, t):
        t = t.lower()
        return np.array(
            [("12" in t) * 1.0, ("8 mm" in t) * 1.0, ("cement" in t or "53" in t) * 1.0, 0.01]
        )

    def encode(self, model, texts, **kw):
        if isinstance(texts, str):
            return {"dense": self._vec(texts)}
        return [{"dense": self._vec(t)} for t in texts]

    def score(self, model, query, texts, **kw):
        out = [
            {
                "item_id": str(i),
                "score": 4.0
                if self._vec(query)[:3].argmax() == self._vec(t)[:3].argmax()
                and self._vec(query)[:3].max() > 0
                else -4.0,
            }
            for i, t in enumerate(texts)
        ]
        return {"scores": out}


def test_confident_match():
    r = Matcher(CAT, Fake()).match("12 mm sariya")
    assert r.sku == "TMT-12" and r.alternatives


def test_abstains_on_unknown():
    r = Matcher(CAT, Fake()).match("plumbing pipe")
    assert r.sku is None


def test_accepts_dict_catalogue():
    assert Matcher({i.sku: i for i in CAT}, Fake()).match("12 mm sariya").sku == "TMT-12"
