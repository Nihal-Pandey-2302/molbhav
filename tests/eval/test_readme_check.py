import json

from molbhav.eval import readme_check as rc


def mk(tmp_path):
    res = tmp_path / "results"
    (res / "g3-compare").mkdir(parents=True)
    (res / "g3-compare" / "SUMMARY.md").write_text("| full | amended | 29/30 | 0.1% (29) | 1 |")
    (res / "g1r-full").mkdir()
    (res / "g1r-full" / "summary.json").write_text(
        json.dumps({"by_config": {"full": {"deals": 12, "n": 12, "mean_floor_captured": 0.452}}})
    )
    (res / "g1-pin-full").mkdir()
    (res / "g1-pin-full" / "summary.json").write_text(json.dumps({"x": "3.0% 11/12"}))
    return res


def test_matches_traces_and_flags_the_rest(tmp_path):
    res = mk(tmp_path)
    rd = tmp_path / "README.md"
    rd.write_text(
        "full closed 29/30 hold-out scenarios and 12/12 on dev, floor capture 45.2%.\n"
        "It saved 7.7% (typed by hand). On 2026-12-03 at commit abc1234 with `99%` inline.\n"
        "```\nnot counted 88%\n```\n"
        "<!-- gen:t -->\n| 1,234 | 55.5% |\n<!-- /gen:t -->\n"
        "Old: g1-pin-full had 3.0%.\n"
    )
    r = rc.check(rd, res)
    toks = {t for _, t, _ in r["unmatched"]}
    assert "7.7%" in toks and "29/30" not in toks and "12/12" not in toks and "45.2%" not in toks
    assert "88%" not in toks and "99%" not in toks and "2026" not in " ".join(toks)
    assert r["in_generated_blocks"] == 2
    assert "3.0%" in toks  # the superseded run is not a valid source
    assert len(r["superseded_refs"]) == 1


def test_check_all_traces_the_docs_and_lists_an_absent_one(tmp_path):
    res = mk(tmp_path)
    (tmp_path / "docs").mkdir()
    (tmp_path / "README.md").write_text("closed 29/30 here.\n")
    (tmp_path / "docs" / "RESULTS.md").write_text("closed 29/30 and 8.8% (typed by hand).\n")
    r = rc.check_all(tmp_path, res)
    assert r["files"]["docs/REPRODUCE.md"] is None and r["files"]["README.md"]["matched"] == 1
    assert [(f, t) for f, t, _ in r["unmatched"]] == [("docs/RESULTS.md:1", "8.8%")]
    assert "documents checked" in rc.render(r, "x", 1) and "docs/RESULTS.md:1" in rc.render(r, "x", 1)


def test_check_talk_flags_unknown_f4_key(tmp_path):
    (tmp_path / "docs").mkdir()
    (tmp_path / "docs" / "pitch-draft.md").write_text("Saves `⟨F4: scale_order_inr⟩` and ⟨F4: no_such_key⟩ at :8443.\n")
    res = rc.check_talk(tmp_path, tmp_path / "r", ("docs/pitch-draft.md",))
    assert res["unknown_keys"] == [("docs/pitch-draft.md:1", "no_such_key")]
    assert not res["unmatched"]
