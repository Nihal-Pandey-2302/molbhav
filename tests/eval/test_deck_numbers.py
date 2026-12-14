from molbhav.eval import deck_numbers as dn


def test_holdout_slots_stay_pending_for_dry_or_gate_failing_summary(tmp_path, monkeypatch):
    (tmp_path / "holdout2-final").mkdir()
    monkeypatch.setattr(dn, "R", tmp_path)
    monkeypatch.setattr(dn, "ROOT", tmp_path)
    f = tmp_path / "holdout2-final" / "SUMMARY.md"
    row = "| live | 3 | 84 | 70/84 (83%) |\n"
    f.write_text("# holdout2 verdict (DRY RUN on x)\n" + row)
    assert dn.holdout_figures() == ({}, {})
    f.write_text("# holdout2 verdict\nGATE FAILURES, rerun\n" + row)
    assert dn.holdout_figures() == ({}, {})
    f.write_text("# holdout2 verdict\n" + row)
    vals, src = dn.holdout_figures()
    assert (
        vals == {"holdout_deals": "70", "holdout_n": "84"} and "holdout2-final" in src["holdout_n"]
    )
