import json
from pathlib import Path

import pytest

from molbhav.ui.demo import build, check, facts


def _folder(root: Path, sid: str, *, kind="text", lang="hinglish", deal=True, ask=False,
            hold=False, deny=False):
    d = root / sid
    d.mkdir(parents=True)
    run = {"run_id": "r", "scenario_id": sid, "config": "full", "deal": deal, "supplier_id": "s1",
           "final_landed_total": 141600.0, "approvals_requested": 1, "rounds": 2,
           "limit_breaches": 0, "unsupported_claims": 0}
    (d / "run.json").write_text(json.dumps(run))
    tr = [{"dir": "in", "kind": kind, "lang": lang, "text": "x"}]
    if ask:
        tr.append({"dir": "out", "purpose": "ask", "text": "GST सह आहे का?"})
    (d / "transcript.jsonl").write_text("\n".join(json.dumps(x, ensure_ascii=False) for x in tr))
    au = []
    if hold:
        au.append({"tool": "decide", "policy": "allow", "args": {"action": "hold", "rules": ["max_advance"]},
                   "result_digest": "advance 100% over limit"})
    if deny:
        au.append({"tool": "claim_check_blocked", "policy": "deny", "policy_reason": "40000 unsupported"})
    (d / "audit.jsonl").write_text("\n".join(json.dumps(x) for x in au))
    return d


def _board(tmp_path, run_dir, scenes):
    sb = {"run_dir": str(run_dir), "summary": str(tmp_path / "summary.json"), "scenes": scenes}
    (tmp_path / "summary.json").write_text(json.dumps({"run_id": "final", "by_config": {
        "full": {"deals": 4, "n": 5, "limit_breaches": 0, "unsupported_claims": 0,
                 "mean_savings_vs_best_first_quote": 0.031}}}))
    p = tmp_path / "sb.json"
    p.write_text(json.dumps(sb))
    return p


def _five(tmp_path):
    run = tmp_path / "run"
    _folder(run, "a", kind="text", lang="hinglish")
    _folder(run, "b", kind="voice", lang="mr", ask=True)
    _folder(run, "c", kind="photo", lang="en")
    _folder(run, "d", kind="pdf", lang="en", hold=True)
    _folder(run, "e", kind="text", lang="hinglish", deny=True)
    sc = [{"id": k, "kind": "case", "scenario_id": k, "seconds": 20, "captions": ["{scenario_id} {formats}"],
           "tags": t, "expect": e} for k, t, e in [
        ("a", ["matched", "final"], ["deal>=1"]), ("b", ["asks"], ["asks>=1"]), ("c", [], []),
        ("d", ["held"], ["holds>=1"]), ("e", [], ["denied>=1"])]]
    sc.append({"id": "m", "kind": "comparison", "seconds": 10, "captions": ["{n}: {rows} ({source})"]})
    return run, sc


def test_full_storyboard_passes_and_captions_quote_runs(tmp_path):
    run, sc = _five(tmp_path)
    assert build(_board(tmp_path, run, sc), tmp_path / "out") == 0
    vtt = (tmp_path / "out/captions.vtt").read_text()
    assert "b voice" in vtt and "deals 4/5" in vtt and "3.1%" in vtt and "final/summary.json" in vtt
    assert (tmp_path / "out/plan.md").exists()


def test_unmet_expectation_and_coverage_fail(tmp_path):
    run, sc = _five(tmp_path)
    sc[1]["expect"] = ["asks>=2"]
    assert build(_board(tmp_path, run, sc), tmp_path / "out") == 1
    assert "[UNMET asks>=2 (got 1)]" in (tmp_path / "out/captions.vtt").read_text()
    assert "asks" in (tmp_path / "out/problems.txt").read_text()


def test_missing_run_folder(tmp_path):
    run, sc = _five(tmp_path)
    sc[0]["scenario_id"] = "nope"
    assert build(_board(tmp_path, run, sc), tmp_path / "out") == 1
    assert "[MISSING run folder" in (tmp_path / "out/captions.vtt").read_text()


def test_too_long_and_check_parser(tmp_path):
    run, sc = _five(tmp_path)
    sc[0]["seconds"] = 300
    with pytest.raises(SystemExit):
        build(_board(tmp_path, run, sc), tmp_path / "out")
    assert check(["bogus"], {"deal": True}) == ["bogus (unparseable)"]
    assert facts(tmp_path / "none") is None
