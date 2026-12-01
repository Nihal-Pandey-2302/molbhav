import os
import stat
import subprocess

import pytest

from molbhav.eval import freeze

G = {"code": ["src"], "prompts": ["prompts"], "catalogue": ["cat.json"]}


def repo(tmp_path):
    r = tmp_path / "repo"
    (r / "src").mkdir(parents=True)
    (r / "prompts").mkdir()
    (r / "src" / "a.py").write_text("x = 1\n")
    (r / "src" / "__pycache__").mkdir()
    (r / "src" / "__pycache__" / "a.pyc").write_bytes(b"junk")
    (r / "prompts" / "p.txt").write_text("hello")
    (r / "cat.json").write_text("{}")
    for c in (
        ["init", "-q"],
        ["add", "."],
        ["-c", "user.name=t", "-c", "user.email=t@t", "commit", "-qm", "x"],
    ):
        subprocess.run(["git", *c], cwd=r, check=True, capture_output=True)
    return r


def test_seed_is_private_and_stable(tmp_path):
    p = tmp_path / "seed"
    h1 = freeze.init_seed(p)
    assert stat.S_IMODE(p.stat().st_mode) == 0o600
    assert freeze.init_seed(p) == h1  # never overwritten
    assert p.read_text().strip() not in h1
    os.chmod(p, 0o644)
    with pytest.raises(PermissionError):
        freeze.init_seed(p)


def test_freeze_verify_amend(tmp_path):
    r = repo(tmp_path)
    seed, fr = tmp_path / "seed", r / "bench" / "FROZEN.txt"
    freeze.freeze(r, fr, seed, G)
    text = fr.read_text()
    assert "a.pyc" not in text and "src/a.py" in text and seed.read_text().strip() not in text
    assert not any(freeze.verify(r, fr, G).values())
    with pytest.raises(FileExistsError):
        freeze.freeze(r, fr, seed, G)
    (r / "prompts" / "p.txt").write_text("hello v2")
    (r / "src" / "new.py").write_text("y = 2\n")
    d = freeze.verify(r, fr, G)
    assert d["changed"] == ["prompts:prompts/p.txt"] and d["added"] == ["code:src/new.py"]
    with pytest.raises(ValueError):
        freeze.amend("", r, fr, seed, G)
    freeze.amend("fix prompt typo", r, fr, seed, G)
    after = fr.read_text()
    assert after.startswith(text)  # the original section is untouched
    assert "POST-FREEZE CHANGE" in after and "reason: fix prompt typo" in after
    assert not any(freeze.verify(r, fr, G).values())  # verify now tracks the latest section
    with pytest.raises(RuntimeError):
        freeze.amend("again", r, fr, seed, G)


def test_freeze_refuses_dirty_tree(tmp_path):
    r = repo(tmp_path)
    (r / "src" / "a.py").write_text("x = 99\n")
    with pytest.raises(RuntimeError, match="uncommitted"):
        freeze.freeze(r, r / "F.txt", tmp_path / "seed", G)
    freeze.freeze(r, r / "F.txt", tmp_path / "seed", G, allow_dirty=True)


def test_holdout_seed_goes_through_env_not_argv(tmp_path):
    seed = tmp_path / "seed"
    freeze.init_seed(seed)
    secret = seed.read_text().strip()
    seen = {}

    def gen(cmd, env, check):
        seen["cmd"], seen["env"] = cmd, env["MOLBHAV_HOLDOUT_SEED"]
        out = tmp_path / "ho" / "H01"
        out.mkdir(parents=True)
        (out / "scenario.json").write_text("{}")
        return subprocess.CompletedProcess(cmd, 0)

    freeze.generate_holdout(["gen"], 3, tmp_path / "ho", seed, gen)
    assert seen["env"] == secret and secret not in " ".join(seen["cmd"])
    assert seen["cmd"][-4:] == ["--n", "3", "--out", str(tmp_path / "ho")]
    with pytest.raises(RuntimeError, match="no scenario"):
        freeze.generate_holdout(
            ["gen"],
            3,
            tmp_path / "empty",
            seed,
            lambda c, env, check: subprocess.CompletedProcess(c, 0),
        )
