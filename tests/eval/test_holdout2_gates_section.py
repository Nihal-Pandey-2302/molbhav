import json

from molbhav.eval import holdout2_final as hf
from molbhav.eval.h2 import PREREG_SETTINGS


def _run(root, rid, rc, rs, mis):
    d = root / rid
    d.mkdir(parents=True)
    (d / "READER_CHECK").write_text(rc + "\n")
    (d / "RESOLVED_SETTINGS.json").write_text(json.dumps(rs) + "\n")
    (d / "SUMMARY.md").write_text(
        f"PO against the accept sent: 2 POs with a sent accept checked, {mis} mismatches.\n"
    )


def test_gates_pass_and_fail(tmp_path):
    _run(tmp_path, "a-r1", "ok", PREREG_SETTINGS["live"], 0)
    out = "\n".join(hf.gates_section(tmp_path, {"live": "a"}, {"live": 1}, ["a-r1"]))
    assert "All gates ok." in out
    _run(
        tmp_path,
        "b-r1",
        "MISMATCH: env MOLBHAV_HEDGE_S",
        {**PREREG_SETTINGS["live"], "guard_skip": True},
        1,
    )
    out = "\n".join(hf.gates_section(tmp_path, {"live": "b"}, {"live": 1}, ["b-r1"]))
    assert "GATE FAILURES" in out
    assert (
        "reader check MISMATCH" in out
        and "resolved settings" in out
        and "1 PO/accept mismatches" in out
    )


def test_final_defaults_to_wide_world_and_restores(monkeypatch, tmp_path):
    import os

    seen = {}
    monkeypatch.setattr(
        hf, "_run", lambda *a, **k: seen.setdefault("w", os.environ.get("MOLBHAV_WORLD"))
    )
    monkeypatch.delenv("MOLBHAV_WORLD", raising=False)
    hf.run({}, {}, tmp_path / "o", root=tmp_path / "none", dry=True)
    assert seen["w"] == "wide"
    assert "MOLBHAV_WORLD" not in os.environ


def test_envscope_restores(monkeypatch):
    import os

    from molbhav.eval import envscope

    monkeypatch.delenv("MOLBHAV_WORLD", raising=False)
    monkeypatch.setenv("MOLBHAV_SIE_MODE", "stub")
    with envscope.scoped({"MOLBHAV_WORLD": "wide"}, {"MOLBHAV_SIE_MODE": "live"}):
        assert os.environ["MOLBHAV_WORLD"] == "wide"
        assert os.environ["MOLBHAV_SIE_MODE"] == "stub"  # default does not override
    assert "MOLBHAV_WORLD" not in os.environ and os.environ["MOLBHAV_SIE_MODE"] == "stub"
