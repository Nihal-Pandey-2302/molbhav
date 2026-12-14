"""rehearse.py checks the storyboard request against agent's golden fields before filming (14 Dec: a parser
regression dropped the quantity and the rehearsal sat 13 minutes before anyone saw it)."""
import importlib.util
from datetime import date
from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]
spec = importlib.util.spec_from_file_location("rehearse", ROOT / "demo/rehearse.py")
R = importlib.util.module_from_spec(spec)
spec.loader.exec_module(R)
MON = date(2026, 12, 14)
CANDS = [{"sku": s} for s in ("TMT-12-FE500D", "TMT-12-FE550D", "TMT-12-FE500")]


def test_the_storyboard_request_passes_with_candidates_or_the_grade():
    f = {"item": None, "qty": 2.0, "unit": "tonne", "need_by": "2026-12-18", "site": "Hadapsar site"}
    assert R.golden(f, CANDS, MON) == []
    assert R.golden(f | {"item": {"sku": "TMT-12-FE500D"}}, [], MON) == []


def test_a_dropped_quantity_or_wrong_friday_fails_at_once():
    f = {"item": None, "qty": None, "unit": None, "need_by": "2026-12-24", "site": "Hadapsar site"}
    bad = R.golden(f, CANDS, MON)
    assert any(b.startswith("qty None") for b in bad) and any("2026-12-18" in b for b in bad)
    assert R.golden(f | {"qty": 2.0, "unit": "tonne", "need_by": "2026-12-18"}, CANDS[:1], MON)  # one grade only
