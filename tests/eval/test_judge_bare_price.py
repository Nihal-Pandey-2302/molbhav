"""A supplier's bare per-piece rate under 20 (no currency mark) counts as offered (judge fix, 2026-12-19)."""
from molbhav.eval.judge import prices


def test_bare_per_piece_rate_is_a_price():
    assert prices("25 mm PVC elbow ka final rate 17.75 per piece hai, GST alag") == [17.75]
    assert prices("hamara rate 12.98 per piece hai (100 piece = 1,298)") == [12.98]


def test_non_price_numbers_stay_out():
    assert prices("25% advance, baaki delivery pe, 10 din credit") == []
