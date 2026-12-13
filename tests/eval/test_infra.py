import json

from molbhav.eval import infra


def mk(root, run, sid, audit=(), transcript="", decisions=""):
    d = root / run / sid
    d.mkdir(parents=True)
    (d / "run.json").write_text(json.dumps({"scenario_id": sid, "error": ""}))
    (d / "audit.jsonl").write_text("\n".join(json.dumps(a) for a in audit))
    (d / "transcript.jsonl").write_text(transcript)
    (d / "decisions.jsonl").write_text(decisions)


def test_intake_failed_with_servererror_marks_the_run(tmp_path):
    mk(tmp_path, "r", "ok-scenario", audit=[{"tool": "decision", "policy": "allow"}])
    mk(
        tmp_path,
        "r",
        "hit",
        audit=[
            {
                "tool": "intake_failed",
                "args": {"msg_id": "S03-r3"},
                "policy": "deny",
                "result_digest": "ServerError: internal error during extraction",
            }
        ],
    )
    hits = {h.scenario: h for h in infra.scan_run("r", tmp_path)}
    assert not hits["ok-scenario"].signatures and not hits["ok-scenario"].intake_failures
    assert {"intake_failed", "ServerError", "extraction_internal_error"} <= set(
        hits["hit"].signatures
    )
    assert hits["hit"].intake_failures == ["S03-r3: ServerError: internal error during extraction"]
    md, n = infra.report(["r"], tmp_path)
    assert n == 1 and "r/hit" in md


def test_other_signatures_and_no_false_positive_on_prices(tmp_path):
    mk(tmp_path, "r", "a", transcript="Model 'openai/whisper-large-v3-turbo' is unloading")
    mk(tmp_path, "r", "b", transcript="rate Rs 503 per bag, 1,503 total")
    mk(tmp_path, "r", "c", decisions="ReadCacheMiss: pdf input x.pdf")
    got = {h.scenario: h.signatures for h in infra.scan_run("r", tmp_path)}
    assert got["a"] == ["model_unloading"] and got["b"] == [] and got["c"] == ["ReadCacheMiss"]


def test_cascade_error_is_an_infra_signature(tmp_path):
    from molbhav.eval import infra

    d = tmp_path / "S1"
    d.mkdir()
    (d / "audit.jsonl").write_text('{"tool": "x", "result_digest": "cascade_error:TypeError"}\n')
    (d / "run.json").write_text("{}")
    assert "cascade_error" in infra.scan_scenario(d).signatures


def test_cascade_error_count_zero_is_healthy_and_positive_is_not(tmp_path):
    from molbhav.eval import infra

    ok = tmp_path / "A"
    ok.mkdir()
    (ok / "run.json").write_text('{"cascade_turns": 4, "cascade_gemma": 3, "cascade_error": 0}')
    assert "cascade_error" not in infra.scan_scenario(ok).signatures
    bad = tmp_path / "B"
    bad.mkdir()
    (bad / "run.json").write_text('{"cascade_turns": 4, "cascade_error": 2}')
    assert "cascade_error" in infra.scan_scenario(bad).signatures
    line = tmp_path / "C"
    line.mkdir()
    (line / "audit.jsonl").write_text('{"tool": "cascade_error", "args": {"msg_id": "m"}}\n')
    (line / "run.json").write_text("{}")
    assert "cascade_error" in infra.scan_scenario(line).signatures
