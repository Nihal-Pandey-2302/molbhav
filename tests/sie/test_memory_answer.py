from molbhav.sie import llm
from molbhav.sie import memory_answer as ma
from molbhav.sie.memory import MemoryHit, MemoryRecord


def hit(i, text, **meta):
    return MemoryHit(MemoryRecord(f"po:{i}", "purchase_order", text, meta=meta), 0.8, 0.9)


H = [hit("A", "Purchase A on 2026-11-03 from Bharat Steel: 12mm TMT 2 tonne, total Rs 111600", total=111600, date="2026-11-03"),
     hit("B", "Purchase B on 2026-11-20 from Bharat Steel: 12mm TMT 1 tonne, total Rs 56000", total=56000)]  # fmt: skip


def test_sentences_with_grounded_numbers_and_citations_survive():
    kept, dropped = ma.check("You bought 2 tonne for Rs 111,600 [1]. Later Rs 56,000 [2].", H)
    assert [k["cites"] for k in kept] == [["po:A"], ["po:B"]] and dropped == []


def test_invented_number_or_missing_citation_is_dropped():
    kept, dropped = ma.check("Rs 99,999 was paid [1]. It was cheap. Rs 56,000 [3].", H)
    assert kept == [] and len(dropped) == 3
    assert "numbers not in the cited records" in dropped[0]["why"]


def test_total_is_computed_in_code_and_model_failure_falls_back(monkeypatch):
    class Idx:
        records = [h.record for h in H] + [MemoryRecord("po:C", "purchase_order", "x", meta={"total": 1000, "supplier": "Other Co"})]

        def search(self, q, k, kind=None):
            return H

    def boom(*a, **k):
        raise llm.ChatUnavailable("HTTP 503")

    monkeypatch.setattr(llm, "chat_text", boom)
    monkeypatch.setenv("SIE_USAGE_PATH", "/tmp/claude-1000/s/880389419672/scratchpad/ma.jsonl")
    r = ma.answer("How much did I spend with Bharat Steel?", Idx())
    assert r["computed"]["total"] == 168600.0 and r["computed"]["scope"] == "all purchase orders on record"
    assert ma.computed_total(Idx(), "spend with Other Co")["total"] == 1000.0
    assert r["reader"] == "records only" and r["sentences"] == [] and len(r["hits"]) == 2

    monkeypatch.setattr(llm, "chat_text", lambda *a, **k: "NONE")
    assert ma.answer("What is the weather?", Idx())["sentences"] == []
    monkeypatch.setattr(llm, "chat_text", lambda *a, **k: "Total Rs 167,600 [1, 2].")
    r = ma.answer("what did I buy", Idx())  # the model added the two totals itself: 167,600 is in no record
    assert r["sentences"] == [] and "numbers not in the cited records" in r["dropped"][0]["why"]
