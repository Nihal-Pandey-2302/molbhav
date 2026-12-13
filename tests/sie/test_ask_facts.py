import json
from datetime import date

from molbhav.sie import ask_facts as a


def world(tmp_path):
    (tmp_path / "catalogue.json").write_text(json.dumps([
        {"sku": "CEM-ACC-PPC", "name": "ACC PPC cement 50 kg bag", "unit": "bag", "aliases": ["सीमेंट", "सिमेंट"]},
        {"sku": "TMT-12-FE500D", "name": "TMT bar 12 mm Fe500D", "unit": "tonne", "aliases": ["steel bar", "steel"]}]))  # fmt: skip
    (tmp_path / "suppliers.json").write_text(json.dumps([
        {"supplier_id": "S1", "name": "Patil Cement Agency"}, {"supplier_id": "S2", "name": "Shree Ganesh Steel Traders"}]))  # fmt: skip
    (tmp_path / "history.json").write_text(json.dumps([
        {"order_id": "H1", "date": "2026-10-01", "supplier_id": "S1", "total": 1000.0, "delivered_on_time": True,
         "lines": [{"sku": "CEM-ACC-PPC", "qty": 10, "unit": "bag", "rate_ex_gst": 400.0}]},
        {"order_id": "H2", "date": "2026-11-20", "supplier_id": "S1", "total": 165908.0, "delivered_on_time": False,
         "lines": [{"sku": "CEM-ACC-PPC", "qty": 400, "unit": "bag", "rate_ex_gst": 350.0}]},
        {"order_id": "H3", "date": "2026-11-25", "supplier_id": "S2", "total": 5000.0, "delivered_on_time": True,
         "lines": [{"sku": "TMT-12-FE500D", "qty": 1, "unit": "tonne", "rate_ex_gst": 55000.0}]}]))  # fmt: skip
    return tmp_path


def no_model(monkeypatch):
    def boom(*a, **k):
        raise a_llm.ChatUnavailable("off")

    monkeypatch.setattr(a.llm, "chat_text", boom)


a_llm = a.llm


def test_money_and_dates():
    assert (
        a.inr(165908) == "₹1,65,908"
        and a.inr(100000) == "₹1,00,000"
        and a.dmy("2026-10-31") == "31 Oct 2026"
    )


def test_latest_is_by_date_and_answers_first(tmp_path, monkeypatch):
    no_model(monkeypatch)
    out = a.answer_facts("When did we last buy cement?", world(tmp_path), date(2026, 12, 13))
    s = out["sentences"][0]["text"]
    assert (
        out["intent"] == "latest"
        and s.startswith("Last on 20 Nov 2026")
        and "Patil Cement Agency" in s
        and "₹1,65,908" in s
    )
    assert out["hits"][0]["rec_id"] == "po:H2"


def test_total_late_and_cheapest(tmp_path, monkeypatch):
    no_model(monkeypatch)
    w = world(tmp_path)
    assert (
        "₹1,66,908"
        in a.answer_facts("how much cement in total", w, date(2026, 12, 13))["sentences"][0]["text"]
    )
    late = a.answer_facts("who was late?", w, date(2026, 12, 13))["sentences"][0]["text"]
    assert "H2" in late and "20 Nov 2026" in late
    assert (
        "Patil"
        in a.answer_facts("which cement supplier is cheapest", w, date(2026, 12, 13))["sentences"][
            0
        ]["text"]
    )


def test_hindi_template_and_free_form_declines(tmp_path, monkeypatch):
    no_model(monkeypatch)
    w = world(tmp_path)
    assert (
        "20 Nov 2026"
        in a.answer_facts("आखिरी बार सीमेंट कब खरीदा?", w, date(2026, 12, 13))["sentences"][0]["text"]
    )
    assert a.answer_facts("tell me a joke", w, date(2026, 12, 13)) is None


def test_model_sentence_with_an_invented_number_is_dropped(tmp_path, monkeypatch):
    monkeypatch.setattr(
        a.llm,
        "chat_text",
        lambda *x, **k: (
            "Last bought on 3 Nov 2026 from Patil [1]."
            if k.get("tag") == "ask-word"
            else '{"intent":"latest","lang":"en","period":"all"}'
        ),
    )
    out = a.answer_facts("When did we last buy cement?", world(tmp_path), date(2026, 12, 13))
    assert out["dropped"] and out["sentences"][0]["text"].startswith("Last on 20 Nov 2026")


def test_an_order_placed_in_the_app_is_the_latest(tmp_path, monkeypatch):
    from molbhav.sie.memory import MemoryRecord

    no_model(monkeypatch)
    w = world(tmp_path)
    rec = MemoryRecord("po:PO-9", "purchase_order", "Purchase PO-9", supplier_id="S2", ts="2026-12-12",
                       meta={"order_id": "PO-9", "date": "2026-12-12", "supplier": "Shree Ganesh Steel Traders",
                             "lines": ["2 tonne TMT-12-FE500D"], "total": 120000.0})  # fmt: skip
    out = a.answer_facts(
        "when did we last buy steel", w, date(2026, 12, 13), extra_orders=a.live_rows([rec], w)
    )
    assert (
        out["sentences"][0]["text"].startswith("Last on 12 Dec 2026")
        and out["hits"][0]["rec_id"] == "po:PO-9"
    )


def test_unknown_item_is_declined_not_widened(tmp_path, monkeypatch):
    no_model(monkeypatch)
    monkeypatch.setattr(
        a,
        "classify",
        lambda q, t: {
            "intent": "total",
            "lang": "en",
            "period": "all",
            "item": "plywood",
            "reader": "test",
        },
    )
    out = a.answer_facts("how much plywood in total", world(tmp_path), date(2026, 12, 13))
    assert (
        out["facts"]["declined"] == "unknown"
        and "plywood" in out["sentences"][0]["text"]
        and out["computed"] is None
    )
    assert "₹" not in out["sentences"][0]["text"]


def test_scope_is_stated_and_never_the_whole_history_when_an_item_is_named(tmp_path, monkeypatch):
    no_model(monkeypatch)
    w = world(tmp_path)
    one = a.answer_facts("how much cement in total", w, date(2026, 12, 13))
    assert "Scope" in one["sentences"][-1]["text"] and "2 orders" in one["sentences"][-1]["text"]
    allq = a.answer_facts("how much did we spend in total", w, date(2026, 12, 13))
    assert "all 3 orders" in allq["sentences"][-1]["text"]


def test_new_intents_max_terms_items():
    from molbhav.sie import ask_facts as af

    rows = [
        {"order_id": "A", "rec_id": "po:A", "date": "2026-01-01", "supplier": "X", "supplier_id": "S1", "sku": "P-1", "item": "Pipe 1", "qty": 2, "unit": "piece", "rate": 100.0, "order_total": 500.0, "on_time": True, "terms": "30% advance, balance on delivery", "order_lines": 1, "gst": 0.18},
        {"order_id": "B", "rec_id": "po:B", "date": "2026-02-01", "supplier": "X", "supplier_id": "S1", "sku": "P-2", "item": "Pipe 2", "qty": 1, "unit": "piece", "rate": 900.0, "order_total": 1200.0, "on_time": False, "terms": "15 days credit", "order_lines": 1, "gst": 0.18},
    ]
    assert af.compute("max", rows, "s")["value"] == "₹1,200"
    t = af.template(af.compute("terms", rows, "s"), "en")
    assert "advance: 30% advance" in t and "credit: 15 days credit" in t
    items = af.compute("compare_items", rows, "s")
    assert [i["item"] for i in items["items"]] == ["Pipe 1", "Pipe 2"]
    assert af.compute("compare", rows, "s")["ranking"][0]["on_time"] == "1 of 2 on time"


def test_guard_months_devanagari_supplier_future_and_unresolved_time():
    from datetime import date

    from molbhav.sie import ask_guard as g

    t = date(2026, 12, 13)
    assert g.parse_period("how much did we spend in November?", t)[0] == ("2026-11-01", "2026-11-30")
    assert g.parse_period("अक्टूबर में कुल कितना", t)[0] == ("2026-10-01", "2026-10-31")
    assert g.parse_period("Q3 total", t) == (None, "q3")
    assert g.future_cue("what will the price be next month?") and not g.future_cue("what did we pay last time?")
    orders = [{"supplier_id": "S3", "supplier": "Patil Cement Agency"}, {"supplier_id": "S11", "supplier": "Sai Brick & Block Works"}]
    assert g.supplier_by_skeleton("पाटील से कुल कितना", orders) == "S3"
    assert g.supplier_by_skeleton("Sai Brick ka total", orders) == "S11"
    assert "brick" not in g.strip_supplier_words("Sai Brick ka total", orders, "S11").lower()
