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


def test_file_named_for_the_pinned_sha_comes_from_the_main_tree(tmp_path, monkeypatch):
    import hashlib

    from molbhav.eval import h2

    wt, main = tmp_path / "wt", tmp_path / "main"
    (wt / "x").mkdir(parents=True)
    (wt / "x" / "a.py").write_text("a")
    (main / "world" / "results").mkdir(parents=True)
    (main / "world" / "results" / "sim-fingerprint-abc1234.txt").write_text(
        hashlib.sha256(b"a").hexdigest() + "  x/a.py\n"
    )
    monkeypatch.setattr(h2, "ROOT", main)
    assert h2.verify_fingerprint(wt, "abc1234ffff").endswith(":verified")
    assert h2.verify_fingerprint(wt, "999999999").startswith(("unrecorded", "MISMATCH"))
