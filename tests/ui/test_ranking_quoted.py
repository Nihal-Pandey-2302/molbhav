"""The ranking's quoted rate and its "Lowest complete quote" badge (was "Lowest quoted rate") (coord 2026-12-16): the quoted rate before GST comes
from the ledger (or the band for an unpriced line), and the badge uses eval's headline pick over priced lines only."""

from pathlib import Path

from molbhav.contracts import QuoteLine
from molbhav.store import Store
from molbhav.ui import data, fixture

ROOT = Path(__file__).resolve().parents[2]


def _view(tmp_path, extra=()):
    db = tmp_path / "f.db"
    run = fixture.build(db)
    s = Store(db, run)
    for q, t in extra:
        s.add_quote_line(q, t)
    s.close()
    c = data.connect(db)
    try:
        v = data.view(c, run, fixture.BUYER, fixture.CATALOGUE)
    finally:
        c.close()
    return {r["supplier_id"]: r for r in v["table"]}


def _line(qid, sup, **kw):
    base = {"sku": "TMT-12-FE500D", "match_score": 0.9, "match_margin": 0.3, "qty": 2, "qty_unit": "tonne",
            "rate_unit": "tonne"}
    return QuoteLine(qid, sup, "12mm TMT", **(base | kw))


def test_quoted_rate_is_the_ledgers_base(tmp_path):
    rows = _view(tmp_path)
    assert rows["s1"]["quoted_ex_gst"] == rows["s1"]["landed"]["base"] == 62000.0  # GST extra: the rate as quoted
    assert rows["s3"]["quoted_ex_gst"] == rows["s3"]["landed"]["base"]  # GST included: the ledger's base, not 61,500
    assert rows["s3"]["quoted_ex_gst"] < 61500
    assert rows["s1"]["quoted_unit"] == "tonne"


def test_badge_marks_the_lowest_quote_that_lands_dearer(tmp_path):
    # s4 quotes below everyone before GST, but its freight makes it the dearest landed
    s4 = _line("q4", "s4", rate=51900, gst_included=False, gst_rate=0.18, freight="extra_fixed", freight_amount=30000)
    rows = _view(tmp_path, [(s4, "t4")])
    assert rows["s4"].get("lowest_quoted") is True
    assert rows["s4"]["landed"]["total"] > min(r["landed"]["total"] for r in rows.values()
                                               if r["landed"] and r["landed"]["complete"])
    assert not any(r.get("lowest_quoted") for k, r in rows.items() if k != "s4")


def test_unpriced_lines_never_get_the_badge(tmp_path):
    # s5's rate is the lowest of all, but GST is unknown, so it has no landed price and does not compete
    s5 = _line("q5", "s5", rate=40000, gst_included=None)
    rows = _view(tmp_path, [(s5, "t5")])
    assert not rows["s5"]["landed"]["complete"]
    assert not rows["s5"].get("lowest_quoted")
    assert rows["s3"].get("lowest_quoted") is True  # the lowest among priced lines (it also lands cheapest)


def test_badge_uses_evals_definition_and_the_page_does_no_arithmetic():
    src = (ROOT / "src/molbhav/ui/data.py").read_text()
    assert "from molbhav.eval.judge import headline_pick" in src
    page = (ROOT / "src/molbhav/ui/static/console.html").read_text()
    cmp = page[page.index("const cmpBars="):page.index("const none=el(")]
    assert "Lowest complete quote" in cmp and "before GST" in cmp
    assert "r.lowest_quoted&&r!==first" in cmp  # shown only when that offer isn't first by landed cost
    for op in ("quoted_ex_gst*", "quoted_ex_gst/", "quoted_ex_gst-", "quoted_ex_gst+"):
        assert op not in cmp.replace(" ", "")
