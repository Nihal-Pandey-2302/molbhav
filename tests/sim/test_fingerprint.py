import hashlib
import subprocess
import sys

from molbhav.world import fingerprint


def test_fingerprint_lines_are_sha256sum_format_and_files_only():
    text = fingerprint.render()
    body = [ln for ln in text.splitlines() if not ln.startswith("#")]
    assert len(body) > 20 and text.rstrip().splitlines()[-1].startswith("# combined ")
    root = fingerprint._root()
    for ln in body:
        digest, path = ln.split("  ", 1)
        assert len(digest) == 64 and (root / path).is_file()
        assert digest == hashlib.sha256((root / path).read_bytes()).hexdigest()
    assert any(p.endswith("src/molbhav/sim/supplier.py") for p in (ln.split("  ", 1)[1] for ln in body))
    assert any(p.endswith("src/molbhav/world/cast.py") for p in (ln.split("  ", 1)[1] for ln in body))


def test_check_flags_a_changed_file(tmp_path):
    f = tmp_path / "fp.txt"
    f.write_text(fingerprint.render().replace("0", "1", 1))  # corrupt the first digest
    r = subprocess.run([sys.executable, "-m", "molbhav.world.fingerprint", "--check", str(f)], capture_output=True, text=True, check=False)
    assert r.returncode == 1 and "DIFF" in r.stdout
