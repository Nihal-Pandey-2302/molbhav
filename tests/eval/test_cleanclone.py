import subprocess

from molbhav.eval import cleanclone

README = """# x
```bash
# comment
echo one
$ echo two
```
<!-- cleanclone: skip -->
```bash
needs-a-key --now
```
```sh
sudo rm -rf /
false
echo never
```
"""


def _git_repo(path, files):
    path.mkdir()
    for name, body in files.items():
        f = path / name
        f.parent.mkdir(parents=True, exist_ok=True)
        f.write_text(body)
    for c in (
        ["init", "-q"],
        ["add", "."],
        ["-c", "user.name=t", "-c", "user.email=t@t", "commit", "-qm", "x"],
    ):
        subprocess.run(["git", *c], cwd=path, check=True, capture_output=True)


def test_extract():
    s = cleanclone.extract_steps(README)
    assert [(x.cmd, x.status) for x in s] == [
        ("echo one", "not run"),
        ("echo two", "not run"),
        ("needs-a-key --now", "skipped"),
        ("sudo rm -rf /", "skipped"),
        ("false", "not run"),
        ("echo never", "not run"),
    ]


def test_stops_at_first_failure(tmp_path):
    _git_repo(tmp_path / "src", {"README.md": README})
    _, steps = cleanclone.run(tmp_path / "src", timeout_s=20)
    assert [s.status for s in steps] == ["ok", "ok", "skipped", "skipped", "failed", "not run"]
    assert "Failed: `false`" in cleanclone.render(tmp_path / "src", steps)


def test_demo_scenarios_run_after_readme(tmp_path, monkeypatch):
    _git_repo(
        tmp_path / "src",
        {"README.md": "```bash\necho ok\n```\n", "demo/CASES": "# five demos\nD1\nD2\n"},
    )
    real = subprocess.run
    seen = []

    def fake(cmd, **kw):
        if isinstance(cmd, str) and "molbhav run" in cmd:
            seen.append(cmd.split()[4])
            return subprocess.CompletedProcess(cmd, 0 if "D1" in cmd else 1, "", "no key")
        return real(cmd, **kw)

    monkeypatch.setattr(cleanclone.subprocess, "run", fake)
    _, steps = cleanclone.run(tmp_path / "src", timeout_s=20)
    assert seen == ["D1", "D2"] and [s.status for s in steps] == ["ok", "ok", "failed"]
