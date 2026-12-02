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


def test_stated_grade_forms():
    from molbhav.match.match import stated_grade

    assert stated_grade("12 sutta saria (Fe500D)") == "FE500D"
    assert stated_grade("12 एमएम सरिया फे 500डी") == "FE500D"
    assert stated_grade("बारह एमएम सरिया फे पाँच सौ डी") == "FE500D"
    assert stated_grade("TMT 12mm Fe 550") == "FE550"
    assert stated_grade("12 mm TMT bar") is None


def test_compatible_filters_grade_and_size():
    from molbhav.match.match import compatible

    a = Item("TMT-12-FE500D", "TMT bar 12 mm Fe500D", "tonne", 0.18, grade="Fe500D")
    b = Item("TMT-12-FE550D", "TMT bar 12 mm Fe550D", "tonne", 0.18, grade="Fe550D")
    assert compatible(a, "FE500D", {12.0}) and not compatible(b, "FE500D", {12.0})
    assert compatible(b, None, {12.0}) and not compatible(b, None, {16.0})


def test_category_brand_and_cement_grade():
    from molbhav.match.match import brand_tokens, cement_grade, spec_compatible

    ut = Item(
        "CEM-UT-PPC",
        "UltraTech PPC cement",
        "bag",
        0.28,
        ["ultratech ppc", "अल्ट्राटेक सिमेंट"],
        brand="UltraTech",
        grade="PPC",
    )
    am = Item(
        "CEM-AM-OPC53",
        "Ambuja OPC53 cement",
        "bag",
        0.28,
        ["ambuja opc", "अंबुजा सिमेंट"],
        brand="Ambuja",
        grade="OPC53",
    )
    tmt = Item("TMT-12", "TMT bar 12 mm", "tonne", 0.18, ["12 mm saria"])
    b = brand_tokens([ut, am, tmt])
    assert spec_compatible(ut, "ultratech ppc bag", b) and not spec_compatible(
        am, "ultratech ppc bag", b
    )
    assert spec_compatible(am, "अंबुजा सिमेंट", b) and not spec_compatible(ut, "अंबुजा सिमेंट", b)
    assert not spec_compatible(tmt, "ultratech ppc cement", b)
    assert cement_grade("ultratech opc 53 bag") == "OPC53" and cement_grade("पीपीसी") == "PPC"


def test_catalogue_embeddings_are_cached_by_content(tmp_path, monkeypatch):
    monkeypatch.setenv("MOLBHAV_EMBED_CACHE", str(tmp_path / "emb"))

    class Counting(Fake):
        calls = 0

        def encode(self, model, texts, **kw):
            if not isinstance(texts, str):
                Counting.calls += 1
            return super().encode(model, texts, **kw)

    Matcher(CAT, Counting())
    Matcher(CAT, Counting())
    assert Counting.calls == 1  # second Matcher read the file
    edited = [*CAT[:-1], Item("CEM-X", "Cement X", "bag", 0.28, ["x cement"])]
    Matcher(edited, Counting())
    assert Counting.calls == 2  # a changed catalogue is re-embedded
