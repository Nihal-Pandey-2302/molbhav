import json

from molbhav.eval import numbers_card as C


def test_card_lists_present_and_missing(tmp_path):
    d = tmp_path / "deck.json"
    d.write_text(json.dumps({"scale_order_inr": 3540.0, "scale_n": 29, "intent_acc": "59 of 60"}))
    t = C.build(d, dev=True)
    assert "DEV DATA" in t and "**₹3,540**" in t and "29 closed hold-out orders" in t
    assert "**59 of 60**" in t
    assert "`holdout_deals`" in t.split("Not available")[1]  # absent key listed as not to be said


def test_card_never_invents_a_value(tmp_path):
    d = tmp_path / "deck.json"
    d.write_text("{}")
    t = C.build(d)
    rows = [x for x in t.splitlines() if x.startswith("| **")]
    assert all("WhatsApp" in r for r in rows)  # only the probe line, which is read from its own summary
