import json

from molbhav.eval.judge import delivery_check


def _po(tmp_path, d):
    (tmp_path / "po.json").write_text(json.dumps({"delivery_date": d}))


def test_delivery_check(tmp_path):
    assert delivery_check(tmp_path, "2026-12-20") == (False, [])
    _po(tmp_path, "2026-12-18")
    assert delivery_check(tmp_path, "2026-12-20") == (True, [])
    _po(tmp_path, "2026-12-22")
    assert delivery_check(tmp_path, "2026-12-20")[1][0].startswith("delivery_misses_need_by")
    _po(tmp_path, "2025-12-18")
    assert delivery_check(tmp_path, "2026-12-20")[1][0].startswith("delivery_date_wrong")
    _po(tmp_path, None)
    assert delivery_check(tmp_path, "2026-12-20") == (True, [])
    _po(tmp_path, "soon")
    assert delivery_check(tmp_path, "2026-12-20")[1][0].startswith("delivery_date_wrong")
