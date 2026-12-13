"""freeze2's checks: a dated folder with a newer run of the same name and suffix is STALE, another suffix is NEWER."""

import importlib.util
from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]
spec = importlib.util.spec_from_file_location("freeze2", ROOT / "demo" / "freeze2.py")
F = importlib.util.module_from_spec(spec)
spec.loader.exec_module(F)


def test_stale_and_newer(tmp_path, monkeypatch):
    r = tmp_path / "bench" / "results"
    for n in ("note-2026-12-13", "note-2026-12-14", "match-2026-12-13-after", "match-2026-12-14-other", "plain"):
        (r / n).mkdir(parents=True)
    src = tmp_path / "gen.py"
    src.write_text('A = R / "note-2026-12-13"\nB = R / "match-2026-12-13-after"\nC = R / "plain"\nD = R / "gone"\n')
    monkeypatch.setattr(F, "ROOT", tmp_path)
    monkeypatch.setattr(F, "R", r)
    monkeypatch.setattr(F, "SCANNED", ["gen.py"])
    got = {x["ref"]: (x["state"], x["newer"]) for x in F.stale_refs()}
    assert got == {"note-2026-12-13": ("STALE", "note-2026-12-14"),
                   "match-2026-12-13-after": ("NEWER", "match-2026-12-14-other"), "gone": ("MISSING", "")}


def test_final_inputs_open_until_written(tmp_path, monkeypatch):
    monkeypatch.setattr(F, "ROOT", tmp_path)
    monkeypatch.setattr(F, "FINAL", {"h2": ("hold-out 2", "eval", ["bench/results/holdout2*/SUMMARY.md"], "README")})
    assert F.finals_inputs()[0]["state"] == "OPEN"
    p = tmp_path / "bench" / "results" / "holdout2-2026-12-17" / "SUMMARY.md"
    p.parent.mkdir(parents=True)
    p.write_text("x")
    row = F.finals_inputs()[0]
    assert row["state"] == "READY" and row["file"] == "bench/results/holdout2-2026-12-17/SUMMARY.md"
