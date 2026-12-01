import subprocess
import sys
from pathlib import Path

SCRIPT = Path(__file__).parents[2] / "docs/publish/scan_secrets.py"


def _git(d, *a):
    subprocess.run(["git", "-C", str(d), *a], check=True, capture_output=True)


def _run(d):
    return subprocess.run([sys.executable, "-I", str(SCRIPT), "--repo", str(d)],
                          capture_output=True, text=True, check=False)


def test_clean_then_leaky(tmp_path):
    _git(tmp_path, "init", "-q")
    _git(tmp_path, "config", "user.email", "t@t")
    _git(tmp_path, "config", "user.name", "t")
    (tmp_path / "a.txt").write_text("hello\n")
    _git(tmp_path, "add", "a.txt")
    _git(tmp_path, "commit", "-qm", "x")
    assert _run(tmp_path).returncode == 0
    key = "sk-ant-" + "A1b2C3d4E5f6G7h8I9j0K1"
    (tmp_path / "a.txt").write_text(f"k={key}\n")
    _git(tmp_path, "commit", "-qam", "leak")
    (tmp_path / "a.txt").write_text("clean\n")
    _git(tmp_path, "commit", "-qam", "remove")
    r = _run(tmp_path)
    assert r.returncode == 1 and "history:" in r.stdout and "anthropic-key" in r.stdout
    assert key not in r.stdout + r.stderr


def test_env_value_found_without_printing(tmp_path):
    _git(tmp_path, "init", "-q")
    _git(tmp_path, "config", "user.email", "t@t")
    _git(tmp_path, "config", "user.name", "t")
    (tmp_path / ".env").write_text("MY_TOKEN=supersecretvalue123\n")
    (tmp_path / "b.txt").write_text("x supersecretvalue123 y\n")
    r = _run(tmp_path)
    assert r.returncode == 1 and "MY_TOKEN" in r.stdout and "supersecretvalue123" not in r.stdout
