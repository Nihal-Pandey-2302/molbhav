import json

from molbhav.intake import fill_cache as fc
from molbhav.sie import cache_audit as ca


def _setup(tmp_path, monkeypatch, missing):
    monkeypatch.setattr(ca, "_stamp_path", lambda: tmp_path / "v.json")
    monkeypatch.setattr(fc, "missing_jobs", lambda roots, mode=None: [("photo", tmp_path / "a.jpg", None)] * missing)


def test_status_levels(tmp_path, monkeypatch):
    _setup(tmp_path, monkeypatch, 0)
    st = ca.read_version_status([str(tmp_path)])
    assert st["level"] == "WARN" and st["h2_level"] == "NO-GO"  # no stamp
    ca.write_stamp(3)
    st = ca.read_version_status([str(tmp_path)])
    assert st["level"] == "OK" and st["h2_level"] == "OK" and st["missing"] == 0
    rec = json.loads((tmp_path / "v.json").read_text())
    rec["read_version"] = "auto-old"
    (tmp_path / "v.json").write_text(json.dumps(rec))
    st = ca.read_version_status([str(tmp_path)])
    assert st["level"] == "WARN" and st["h2_level"] == "NO-GO"


def test_a_missing_read_is_warn_for_the_demo_and_no_go_for_h2_even_with_a_current_stamp(tmp_path, monkeypatch):
    _setup(tmp_path, monkeypatch, 2)
    ca.write_stamp(3)
    st = ca.read_version_status([str(tmp_path)])
    assert st["level"] == "WARN" and st["h2_level"] == "NO-GO" and st["missing"] == 2
    assert "2 reads" in st["line"]
