import numpy as np
import pytest

from molbhav.sie.memory import MemoryIndex, MemoryRecord, quote_text

WORDS = ["cement", "tmt", "sand", "freight", "advance", "credit"]


class Fake:
    """Embeds by keyword counts; reranks by shared words."""

    def __init__(self):
        self.encodes = 0

    def _v(self, t):
        t = t.lower()
        return np.array([t.count(w) + 0.01 for w in WORDS], dtype=np.float32)

    def encode(self, model, texts, **kw):
        if isinstance(texts, str):
            return {"dense": self._v(texts)}
        self.encodes += 1
        return [{"dense": self._v(t)} for t in texts]

    def score(self, model, query, texts, **kw):
        q = set(query.lower().split())
        return {
            "scores": [
                {"item_id": str(i), "score": float(len(q & set(t.lower().split())))}
                for i, t in enumerate(texts)
            ]
        }


def recs():
    return [
        MemoryRecord("quote:1", "quote_line", "Quote from S01, TMT bar 12 mm, 55800 per tonne, 15 days credit", "S01", "TMT-12", "2026-12-01", {"rate": 55800}),
        MemoryRecord("quote:2", "quote_line", "Quote from S02, ACC cement, 395 per bag, freight extra", "S02", "CEM-ACC", "2026-12-02", {"rate": 395}),
        MemoryRecord("po:1", "purchase_order", "PO to S01 for tmt bar, 2 tonne, advance 20%", "S01", "TMT-12", "2026-12-03", {"total": 111600}),
    ]  # fmt: skip


def test_add_search_and_filters(tmp_path):
    idx = MemoryIndex(tmp_path / "m", Fake())
    assert idx.add(recs()) == 3 and len(idx) == 3
    top = idx.search("cement price", k=1)
    assert top[0].record.rec_id == "quote:2" and top[0].rerank is not None and top[0].dense > 0
    assert [h.record.rec_id for h in idx.search("tmt", kind="purchase_order")] == ["po:1"]
    assert {h.record.rec_id for h in idx.search("tmt", supplier_id="S01", k=5)} == {
        "quote:1",
        "po:1",
    }
    assert idx.search("anything", sku="NOPE") == []


def test_persists_and_does_not_re_embed_unchanged_records(tmp_path):
    f = Fake()
    MemoryIndex(tmp_path / "m", f).add(recs())
    idx2 = MemoryIndex(tmp_path / "m", f)  # reloaded from disk
    assert len(idx2) == 3 and f.encodes == 1
    assert idx2.add(recs()) == 0 and f.encodes == 1  # same text: no embedding call
    changed = recs()
    changed[1].text = "Quote from S02, ACC cement, 390 per bag, freight included"
    assert idx2.add(changed) == 1 and len(idx2) == 3 and f.encodes == 2
    assert idx2.search("cement 390", k=1)[0].record.rec_id == "quote:2"


def test_unknown_kind_is_refused(tmp_path):
    with pytest.raises(ValueError):
        MemoryIndex(tmp_path / "m", Fake()).add([MemoryRecord("x", "weather", "t")])


def test_quote_text_is_one_readable_line():
    t = quote_text(
        {
            "rate": 55800,
            "rate_unit": "tonne",
            "gst_included": False,
            "freight": "included",
            "credit_days": 15,
        },
        "Shree Ganesh",
        "TMT 12 mm",
        "2026-12-02",
    )
    assert (
        t
        == "Quote from Shree Ganesh, TMT 12 mm, 55800 per tonne, GST extra, freight included, 15 days credit, 2026-12-02"
    )
