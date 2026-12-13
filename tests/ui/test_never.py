from molbhav.ui import deck_finals as D
from molbhav.ui import never

SUMMARY = """# scorer

## By config

| config | scenarios | deals | limit breaches | unsupported claims | unapproved commitments |
|---|---|---|---|---|---|
| frontier | 30 | 20 | 2 | 3 (+1 unverified) | 0 |
| live | 30 | 26 | 0 | 1 (+0 unverified) | 0 |
"""


def test_every_code_check_named_on_the_card_exists():
    assert never._check_refs() == []
    assert len(never.GUARANTEES) == 5


def test_open_until_the_final_run_exists(tmp_path):
    c = never.card(tmp_path / "missing.md")
    assert c["open"] and c["scenarios"] is None
    assert [ln["state"] for ln in c["lines"]] == ["OPEN", "OPEN", "OPEN", "code", "code"]
    assert all(ln["count"] is None for ln in c["lines"])


def test_counts_are_read_from_the_scorer_row_by_column_name(tmp_path):
    f = tmp_path / "SUMMARY.md"
    f.write_text(SUMMARY)
    c = never.card(f)
    got = {ln["column"]: ln["count"] for ln in c["lines"] if ln["column"]}
    assert got == {"unsupported claims": 1, "limit breaches": 0, "unapproved commitments": 0}
    assert c["scenarios"] == "30" and not c["open"]
    assert never.card(f, "frontier")["lines"][0]["count"] == 3


def test_a_renamed_check_fails_the_build(monkeypatch):
    g = list(never.GUARANTEES)
    p, h, _refs, col, t = g[0]
    g[0] = (p, h, [("src/molbhav/negotiate/claims.py", "def gone_check(", "x")], col, t)
    monkeypatch.setattr(never, "GUARANTEES", g)
    try:
        never.card()
    except SystemExit as e:
        assert "gone_check" in str(e)
    else:
        raise AssertionError("a missing check must fail")


def test_backup_slide_open_and_filled(tmp_path):
    s = D.never_slide(never.card(tmp_path / "missing.md"))
    assert s.count('class="ph"') == 3 and "not scored" in s
    f = tmp_path / "SUMMARY.md"
    f.write_text(SUMMARY)
    s = D.never_slide(never.card(f))
    assert 'class="ph"' not in s and '<span class="nv bad">1</span>' in s and "in 30 hold-out runs" in s
