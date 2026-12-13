import json

from molbhav.sie import cache_audit as ca


def test_status_levels(tmp_path, monkeypatch):
    monkeypatch.setattr(ca, "_stamp_path", lambda: tmp_path / "v.json")
    assert ca.read_version_status()["level"] == "WARN"  # no stamp
    ca.write_stamp(3)
    assert ca.read_version_status()["level"] == "OK"
    rec = json.loads((tmp_path / "v.json").read_text())
    rec["read_version"] = "auto-old"
    (tmp_path / "v.json").write_text(json.dumps(rec))
    st = ca.read_version_status()
    assert st["level"] == "WARN" and st["h2_level"] == "NO-GO"
