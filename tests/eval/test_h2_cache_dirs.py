from pathlib import Path

from molbhav.eval import h2


def test_arm_cache_dirs(monkeypatch):
    for k in ("MOLBHAV_READ_CACHE", "MOLBHAV_READ_CACHE_LIVE", "MOLBHAV_READ_CACHE_LOCAL"):
        monkeypatch.delenv(k, raising=False)
    live = {h2.read_cache_for(c) for c in ("live", "all-sie")}
    local = {h2.read_cache_for(c) for c in ("full", "baseline")}
    assert live == {str(h2.ROOT / "bench/cache/reads-h2-live")}
    assert local == {str(h2.ROOT / "bench/cache/reads-h2-local")}


def test_plain_read_cache_ignored_for_holdout2(monkeypatch):
    monkeypatch.setenv("MOLBHAV_READ_CACHE", "/tmp/one")
    assert h2.read_cache_for("full") != "/tmp/one"
    assert h2.read_cache_for("full", split="holdout") == "/tmp/one"
    monkeypatch.setenv("MOLBHAV_READ_CACHE_LOCAL", "/tmp/loc")
    assert h2.read_cache_for("baseline") == "/tmp/loc"


def test_provenance_in_both_dirs(tmp_path, monkeypatch):
    from molbhav.eval import holdout2_final as hf

    monkeypatch.setenv("SIE_SERVERLESS_SUBSTITUTES", "")
    root = tmp_path / "w"
    (root / "inputs").mkdir(parents=True)
    d = {"live": tmp_path / "l", "local": tmp_path / "c"}
    for p in d.values():
        p.mkdir()
    outs = hf.fill_provenance_passes(d, [root], "abc1234", "rv-test")
    assert set(outs) == {"live", "local"}
    live = outs["live"].read_text()
    assert "live, all-sie" in live and "route snapshot" in live and '"route": {' in live
    assert "full, baseline" in outs["local"].read_text()
    assert (d["live"] / "READ_VERSION").read_text().strip() == "rv-test"
    assert (d["local"] / "READ_VERSION").exists()


def test_reader_fingerprint_gate(tmp_path, monkeypatch):
    import json

    monkeypatch.setenv("SIE_SERVERLESS_SUBSTITUTES", "")
    wt = tmp_path / "wt"
    for f in h2.READER_FILES:
        (wt / f).parent.mkdir(parents=True, exist_ok=True)
        (wt / f).write_text("x")
    cache = tmp_path / "c"
    cache.mkdir()
    assert "no READER_FINGERPRINT" in h2.verify_reader(wt, str(cache))
    (cache / "READER_FINGERPRINT.json").write_text(json.dumps(h2.reader_fingerprint(wt)))
    assert h2.verify_reader(wt, str(cache)) == "ok"
    (wt / h2.READER_FILES[0]).write_text("changed")
    assert "voice_prep.py" in h2.verify_reader(wt, str(cache))
    (wt / h2.READER_FILES[0]).write_text("x")
    monkeypatch.setenv("SIE_SERVERLESS_SUBSTITUTES", "ocr")
    assert "env SIE_SERVERLESS_SUBSTITUTES" in h2.verify_reader(wt, str(cache))


def test_reader_gate_covers_every_file_and_routing_env(tmp_path, monkeypatch):
    import json

    for k in h2.READER_ENV:
        monkeypatch.delenv(k, raising=False)
    wt = tmp_path / "wt"
    for f in h2.READER_FILES:
        (wt / f).parent.mkdir(parents=True, exist_ok=True)
        (wt / f).write_text("x")
    cache = tmp_path / "c"
    cache.mkdir()
    (cache / "READER_FINGERPRINT.json").write_text(json.dumps(h2.reader_fingerprint(wt)))
    for k in (
        "SIE_SERVERLESS_SUBSTITUTES",
        "MOLBHAV_HEDGE_S",
        "MOLBHAV_CASCADE",
        "MOLBHAV_GUARD_MODEL",
    ):
        assert k in h2.READER_ENV
    for k in h2.READER_ENV:
        monkeypatch.setenv(k, "changed")
        assert f"env {k}" in h2.verify_reader(wt, str(cache))
        monkeypatch.delenv(k)
        assert h2.verify_reader(wt, str(cache)) == "ok"
    for f in h2.READER_FILES:
        (wt / f).write_text("y")
        assert f.rsplit("/", 1)[1] in h2.verify_reader(wt, str(cache))
        (wt / f).write_text("x")
    assert {"cascade.py", "turn_combined.py"} <= {f.rsplit("/", 1)[1] for f in h2.READER_FILES}


def test_resolved_settings_prereg_and_refusal(monkeypatch):
    import pytest

    plan = Path("bench/holdout2/RUN-PLAN.md").read_text()
    assert "{cascade: true, combined_read: false, guard_skip: false, engine: real}" in plan
    assert "{cascade: true, combined_read: false, guard_skip: false, engine: all-sie}" in plan
    for c in ("live", "all-sie"):
        assert h2.resolved_settings(c) == h2.PREREG_SETTINGS[c]
    assert h2.resolved_settings("full") is None
    assert h2.resolved_settings("live", "--setting combined_read=on")["combined_read"] is True
    assert h2.resolved_settings("live", "--setting=guard_skip=on")["guard_skip"] is True
    assert h2.resolved_settings("live", "--no-cascade")["cascade"] is False
    assert {"agent/live/settings.py", "agent/live/plan.py"} <= {
        f.split("molbhav/")[1] for f in h2.READER_FILES
    }
    monkeypatch.delenv("MOLBHAV_ALLOW_NO_FINGERPRINT", raising=False)
    monkeypatch.delenv("MOLBHAV_CAST", raising=False)
    with pytest.raises(SystemExit, match="resolved settings differ"):
        h2.go(
            ["live"],
            None,
            None,
            1,
            "abc1234",
            extra="--setting guard_skip=on",
            runner=lambda *a, **k: (_ for _ in ()).throw(
                AssertionError("must refuse before running")
            ),
        )
