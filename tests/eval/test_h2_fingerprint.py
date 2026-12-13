import hashlib

from molbhav.eval.h2 import verify_fingerprint


def _tree(tmp_path, body="x"):
    (tmp_path / "world" / "results").mkdir(parents=True)
    (tmp_path / "world" / "sim").mkdir(parents=True)
    f = tmp_path / "world" / "sim" / "a.json"
    f.write_text(body)
    return f


def test_fingerprint_verified_mismatch_unrecorded(tmp_path):
    assert verify_fingerprint(tmp_path) == "unrecorded"
    f = _tree(tmp_path)
    fp = tmp_path / "world" / "results" / "sim-fingerprint-abc1234.txt"
    fp.write_text(f"{hashlib.sha256(b'x').hexdigest()}  world/sim/a.json\n")
    assert verify_fingerprint(tmp_path).endswith(":verified")
    f.write_text("changed")
    assert verify_fingerprint(tmp_path).startswith("MISMATCH")
    fp.write_text("nothing useful\n")
    assert verify_fingerprint(tmp_path).startswith("MISMATCH")
