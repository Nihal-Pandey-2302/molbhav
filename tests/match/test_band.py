import json
from pathlib import Path

import pytest

from molbhav.contracts import Item, QuoteLine, from_json
from molbhav.match.band import ask, build_band, check_quote

W = Path("world/wide")
CAT = {i["sku"]: from_json(Item, json.dumps(i)) for i in json.loads((W / "catalogue.json").read_text())}
HIST = json.loads((W / "history.json").read_text())
TMT = CAT["TMT-12-FE550D"]  # 4 history rows in the wide world


def line(rate, unit, gst_included=False, **kw):
    return QuoteLine("q1", "S1", "12 mm", sku=TMT.sku, rate=rate, rate_unit=unit, gst_included=gst_included, **kw)


@pytest.fixture(scope="module")
def band():
    return build_band(TMT, HIST)


def test_band_from_history_has_points_and_basis(band):
    assert band and band.n >= 3 and band.lo < band.median < band.hi and band.basis[0].startswith("H")


def test_normal_quotes_and_negotiation_range_are_not_anomalies(band):
    assert check_quote(line(band.median, "tonne"), TMT, band) is None
    assert check_quote(line(round(band.median * 1.12), "tonne"), TMT, band) is None
    assert check_quote(line(round(band.median / 1000, 1), "kg"), TMT, band) is None  # per-kg quote of the same price
    assert check_quote(line(band.median * 1.18, "tonne", gst_included=True), TMT, band) is None  # GST-inclusive


def test_per_kg_read_as_per_tonne_asks_which_unit(band):
    per_kg = round(band.median / 1000)
    an = check_quote(line(per_kg, "tonne"), TMT, band)
    assert an.kind == "unit_mismatch" and an.suggested_unit == "kg" and an.suggested_text == f"{per_kg} per kg"
    assert f"{per_kg} per kg" in ask(an, line(per_kg, "tonne"), TMT.name, "en")
    assert "Rs " + f"{per_kg} per kg" in ask(an, line(per_kg, "tonne"), TMT.name, "mr")


def test_five_six_swap_is_found_in_devanagari_and_latin(band):
    good = 55800  # the handwritten 55,800 read as 66,800 (rehearsal fixture), against a tight band of 5s and 6s
    tight = build_band(TMT, [], current=[("q1", 55500), ("q2", 56200), ("q3", 55800), ("q4", 57000)])
    wrong = 66800.0
    band = tight
    an = check_quote(line(wrong, "tonne"), TMT, band, written=f"{wrong:,.0f}")
    assert an.kind == "digit_swap" and an.suggested == pytest.approx(good)
    dev = f"{wrong:,.0f}".translate(str.maketrans("0123456789", "०१२३४५६७८९"))
    assert check_quote(line(wrong, "tonne"), TMT, band, written=dev).kind == "digit_swap"


def test_unexplained_outlier_asks_plainly_and_too_little_history_is_no_band(band):
    an = check_quote(line(band.median * 3, "tonne"), TMT, band)
    assert an.kind == "out_of_band" and an.suggested is None
    assert "usually pay" in ask(an, line(band.median * 3, "tonne"), TMT.name, "en")
    assert build_band(TMT, HIST[:0]) is None and check_quote(line(1, "tonne"), TMT, None) is None


def test_thin_history_uses_the_other_quotes_of_the_same_request():
    thin = CAT["TMT-12-FE500D"]
    assert build_band(thin, HIST) is None
    b = build_band(thin, HIST, current=[("quote:S1", 57000), ("quote:S2", 56500), ("quote:S3", 58200)])
    assert b.n == 3 and b.basis == ["quote:S1", "quote:S2", "quote:S3"]


def test_unit_missing_suggests_the_unit_that_fits_the_band(band):
    an = check_quote(line(band.median, None), TMT, band)
    assert an and an.kind == "unit_missing" and an.suggested_unit == TMT.unit
    txt = ask(an, line(band.median, None), TMT.name, "hinglish")
    assert f"{band.median:g}" in txt and TMT.unit in txt and "None" not in txt


def test_unit_missing_with_no_fitting_unit_asks_which(band):
    an = check_quote(line(7, None), TMT, band)
    assert an and an.kind == "unit_missing" and an.suggested_unit is None
    assert "None" not in ask(an, line(7, None), TMT.name, "en")


def _wide():
    # market-like spread (world/market/dispersion-2026-12.json: TMT 54,950-64,000 around 60,500): a band ~40% wide
    return build_band(TMT, [], current=[("a", 54950), ("b", 58000), ("c", 60500), ("d", 62000), ("e", 64000), ("f", 52000), ("g", 69000)])


def test_swap_inside_a_wide_band_still_asks_when_the_swapped_price_is_near_the_median():
    b = _wide()
    assert b.lo < 51000 and b.hi > 69000  # the written price is inside the band
    an = check_quote(line(51000, "tonne"), TMT, b, written="51,000")  # 61,000 written with 6 read as 5
    assert an.kind == "digit_swap" and an.suggested == pytest.approx(61000)


def test_true_high_and_low_quotes_in_a_wide_band_do_not_ask_a_swap():
    b = _wide()
    for rate in (52000, 53000, 54000, 57000, 66000, 67000, 68500):  # real spread; 5/6 swap would land inside the band
        an = check_quote(line(rate, "tonne"), TMT, b, written=f"{rate:,}")
        assert an is None or an.kind != "digit_swap", rate
