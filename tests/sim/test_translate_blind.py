import json

import pytest

from molbhav.world import translate_blind as tb

ITEMS = [
    {"id": "L07", "source": "x", "translations": {"A": "Rate Rs 57,600 per tonne, GST extra", "B": "Rs 57,600 a ton, GST included", "C": None}},
    {"id": "M03", "source": "y", "translations": {"A": "a", "B": "b", "C": "c"}},
]


def fake_ask(system, user):
    assert "C" not in user.split("CANDIDATES:")[1] or "[C]" in user  # null candidates are not shown
    return json.dumps({"grades": {k: {"meaning": 5 if k == "A" else 2, "item_error": False, "terms_error": k == "B", "note": ""}
                                  for k in "ABC" if f"[{k}]" in user}})


def test_grade_skips_nulls_and_summarises_per_label():
    g = tb.grade(ITEMS, fake_ask)
    assert set(g[0]["grades"]) == {"A", "B"} and g[0]["grades"]["B"]["terms_error"] is True
    s = tb.summary(ITEMS, g)
    assert "| C | 1 | 1 |" in s and "| A | 2 | 0 | 5.00 |" in s


def test_unusable_answer_gives_none_not_a_guess():
    g = tb.grade(ITEMS[:1], lambda s, u: "no json here")
    assert g[0]["grades"]["A"]["meaning"] is None


def test_refuses_the_key_file(tmp_path, monkeypatch):
    p = tmp_path / "results.json"
    p.write_text("[]")
    monkeypatch.setattr("sys.argv", ["x", "--in", str(p), "--out", str(tmp_path / "o")])
    with pytest.raises(SystemExit):
        tb.main()
