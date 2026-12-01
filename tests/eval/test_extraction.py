import json
from types import SimpleNamespace

from molbhav.eval import extraction as ex


def _world(tmp_path):
    sc = tmp_path / "scenarios" / "S1"
    (sc / "inputs").mkdir(parents=True)
    (sc / "inputs" / "a.txt").write_text("12mm 58/kg gst extra")
    (sc / "inputs" / "b.txt").write_text("cement 380 bag")
    (sc / "labels.json").write_text(
        json.dumps(
            {
                "a.txt": {
                    "kind": "text",
                    "lang": "hinglish",
                    "supplier_id": "S1",
                    "tags": ["gst"],
                    "lines": [
                        {
                            "raw_item": "12mm",
                            "sku": "TMT-12",
                            "rate": 58.0,
                            "rate_unit": "kg",
                            "gst_included": False,
                            "freight": None,
                        }
                    ],
                },
                "b.txt": {
                    "kind": "text",
                    "lang": "en",
                    "supplier_id": "S2",
                    "tags": ["gst_unstated"],
                    "lines": [
                        {
                            "raw_item": "cement",
                            "sku": "CEM-1",
                            "rate": 380,
                            "rate_unit": "bag",
                            "gst_included": None,
                        }
                    ],
                },
            }
        )
    )
    return tmp_path / "scenarios"


def test_field_verdicts():
    assert ex.field_verdict("rate", 58.004, 58.0) == "right"
    assert ex.field_verdict("rate", 59, 58) == "wrong"
    assert ex.field_verdict("gst_included", True, None) == "guess"
    assert ex.field_verdict("gst_included", None, None) == "right"
    assert ex.field_verdict("rate", None, 58) == "missed"
    assert ex.field_verdict("qty_unit", "KG", "kg") == "right"


def test_pairing_prefers_sku_then_rate():
    labs = [{"sku": "A", "rate": 1.0}, {"sku": "B", "rate": 2.0}]
    preds = [{"sku": "B", "rate": 2.0}, {"sku": "A", "rate": 9}]
    p = ex.pair_lines(preds, labs)
    assert p[0][0] is preds[1] and p[1][0] is preds[0]


def test_run_summary_resume_and_guess(tmp_path):
    items = ex.load_labels(_world(tmp_path))
    assert [i.input_id for i in items] == ["S1/a.txt", "S1/b.txt"]
    calls = []

    def reader(msg):
        calls.append(msg.msg_id)
        if msg.msg_id.endswith("a.txt"):
            return [
                {
                    "raw_item": "12mm",
                    "sku": "TMT-12",
                    "rate": 58.0,
                    "rate_unit": "kg",
                    "gst_included": False,
                }
            ]
        return [
            {
                "raw_item": "cement",
                "sku": "CEM-1",
                "rate": 380,
                "rate_unit": "bag",
                "gst_included": True,
            }
        ]  # guesses GST where the message is silent

    out = ex.run(items, reader, tmp_path / "out")
    s = json.loads((out / "summary.json").read_text())
    assert s["by_kind"]["text"]["guesses"] == 1 and s["by_tag"]["gst_unstated"]["guesses"] == 1
    assert s["by_lang"]["hinglish"]["field_acc"] == 1.0
    ex.run(items, reader, tmp_path / "out")
    assert calls == ["S1/a.txt", "S1/b.txt"]  # resumed, nothing re-read
    assert "by tag" in (out / "SUMMARY.md").read_text()


def test_reader_exception_is_a_result(tmp_path):
    items = ex.load_labels(_world(tmp_path))

    def boom(msg):
        raise RuntimeError("sie down")

    out = ex.run(items, boom, tmp_path / "o")
    s = json.loads((out / "summary.json").read_text())
    assert s["overall"]["errors"] == 2 and s["overall"]["field_acc"] < 1


def test_frontier_reader_parses_and_meters(tmp_path, monkeypatch):
    from molbhav.eval import spend

    monkeypatch.setattr(spend, "LEDGER", tmp_path / "s.jsonl")

    class Client:
        class messages:
            @staticmethod
            def create(**kw):
                assert kw["messages"][0]["content"][0]["type"] == "text"
                return SimpleNamespace(
                    content=[SimpleNamespace(type="text", text='ok [{"rate": 58, "sku": "T"}]')],
                    usage=SimpleNamespace(
                        input_tokens=1000,
                        output_tokens=50,
                        cache_read_input_tokens=0,
                        cache_creation_input_tokens=0,
                    ),
                )

    r = ex.frontier_reader_factory("r1", client=Client())
    out = r(ex.to_message(ex.load_labels(_world(tmp_path))[0]))
    assert out == [{"rate": 58, "sku": "T"}]
    assert spend.total(tmp_path / "s.jsonl") > 0
