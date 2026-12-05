import json
from pathlib import Path

from molbhav.ui.demo import build, check, facts

VOICE = {"engine": "kokoro", "voice": "x"}


def _folder(root: Path, sid: str, *, kind="text", lang="hinglish", deal=True, ask=False, hold=False, deny=False):
    d = root / sid
    d.mkdir(parents=True)
    run = {"run_id": "r", "scenario_id": sid, "config": "full", "deal": deal, "supplier_id": "S01",
           "landed_total": 141600.0, "best_first_quote_total": 142000.0, "approvals_requested": 1, "rounds": 2,
           "limit_breaches": 0, "unsupported_claims": 0}
    (d / "run.json").write_text(json.dumps(run))
    (d / "po.json").write_text(json.dumps({"total": 141600.0, "status": "pending", "lines": [
        {"qty": 2, "unit": "tonne", "rate_unit": "tonne", "landed_per_unit": 70800.0, "supplier_rate": 60000}]}))
    tr = [{"dir": "in", "kind": kind, "lang": lang, "text": "x", "supplier_id": "S01"}]
    if ask:
        tr.append({"dir": "out", "purpose": "ask", "text": "GST सह आहे का?", "supplier_id": "S01"})
    (d / "transcript.jsonl").write_text("\n".join(json.dumps(x, ensure_ascii=False) for x in tr))
    au = []
    if hold:
        au.append({"tool": "decide", "policy": "allow", "result_digest": "advance 100% exceeds the owner's 30% maximum",
                   "args": {"action": "hold", "rules": ["max_advance"], "thread": "r-S09"}})
    if deny:
        au.append({"tool": "claim_check_blocked", "policy": "deny", "policy_reason": "40000 unsupported"})
    (d / "audit.jsonl").write_text("\n".join(json.dumps(x) for x in au))
    return d


def _board(tmp_path, run_dir, scenes):
    summary = tmp_path / "summary.json"
    summary.write_text(json.dumps({"run_id": "final", "by_config": {
        "full": {"deals": 4, "n": 5, "limit_breaches": 0, "unsupported_claims": 0, "mean_savings_vs_best_first_quote": 0.031}}}))
    p = tmp_path / "sb.json"
    p.write_text(json.dumps({"run_dir": str(run_dir), "summary": [str(summary)], "voice": VOICE, "scenes": scenes}))
    return p


def _five(tmp_path):
    run = tmp_path / "run"
    _folder(run, "a", kind="text", lang="hinglish")
    _folder(run, "b", kind="voice", lang="mr", ask=True)
    _folder(run, "c", kind="photo", lang="en")
    _folder(run, "d", kind="pdf", lang="en", hold=True)
    _folder(run, "e", kind="text", lang="hinglish", deny=True)
    sc = [{"id": k, "kind": "case", "scenario_id": k, "tags": t, "run_checks": e,
           "beats": [{"say": "Case {scenario_id}: a deal at {landed_lakh}, {saving_rupees} under the best first quote."}]}
          for k, t, e in [("a", ["matched", "final"], ["deal>=1"]), ("b", ["asks"], ["asks>=1"]), ("c", [], []),
                          ("d", ["held"], ["holds>=1"]), ("e", [], ["denied>=1", "n_blocked==1"])]]
    sc.append({"id": "m", "kind": "measured", "beats": [{"say": "It closed {full_deals} of {n}, saving {full_saving}."}]})
    return run, sc


def test_full_storyboard_passes_and_the_script_quotes_the_runs(tmp_path):
    run, sc = _five(tmp_path)
    assert build(_board(tmp_path, run, sc), tmp_path / "out") == 0
    script = (tmp_path / "out/script.txt").read_text()
    # money in the script is computed in code from run.json: 141,600 is 1.42 lakh, and 142,000 - 141,600 = 400
    assert "[b-01] Case b: a deal at 1.42 lakh rupees, 400 rupees under the best first quote." in script
    assert "[m-01] It closed 4 of 5, saving 3.1%." in script
    assert (tmp_path / "out/problems.txt").read_text().strip() == ""


def test_unmet_run_check_and_coverage_fail(tmp_path):
    run, sc = _five(tmp_path)
    sc[1]["run_checks"] = ["asks>=2"]
    assert build(_board(tmp_path, run, sc), tmp_path / "out") == 1
    problems = (tmp_path / "out/problems.txt").read_text()
    assert "b: [UNMET asks>=2 (got 1)]" in problems and "only 4 of 5 cases" in problems and "tagged 'asks'" in problems
    assert build(_board(tmp_path, run, sc), tmp_path / "out", strict=False) == 0


def test_missing_run_folder_and_missing_fact(tmp_path):
    run, sc = _five(tmp_path)
    sc[0]["scenario_id"] = "nope"
    assert build(_board(tmp_path, run, sc), tmp_path / "out") == 1
    assert "a: [MISSING run folder" in (tmp_path / "out/problems.txt").read_text()
    run2, sc2 = _five(tmp_path / "two")
    sc2[2]["beats"] = [{"say": "It cost {no_such_fact}."}]
    assert build(_board(tmp_path / "two", run2, sc2), tmp_path / "out2") == 1
    assert "no_such_fact" in (tmp_path / "out2/problems.txt").read_text()


def test_check_parser_and_facts(tmp_path):
    assert check(["bogus"], {"deal": True}) == ["bogus (unparseable)"]
    assert check(["n_blocked==1", "deal>=1"], {"n_blocked": 1, "deal": True}) == []
    assert facts(tmp_path / "none") is None
    f = facts(_folder(tmp_path, "z", deny=True))
    assert f["n_blocked"] == 1 and f["n_denied"] == 1
