from molbhav.sie.advisor_panel import build


def test_panel_rows_have_status_and_evidence_that_exists():
    from pathlib import Path

    d = build()
    assert d["rows"] and {r["status"] for r in d["rows"]} <= {"adopted_setting", "adopted_default_live", "not_adopted", "kept_ours", "matches_sie", "not_tested"}
    for r in d["rows"]:
        assert r["ours"] and r["measured"]
        assert all(Path(e).exists() for e in r["evidence"])
