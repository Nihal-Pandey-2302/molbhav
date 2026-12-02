import json
import subprocess

import pytest

from molbhav.eval import freeze, g3

G = {"code": ["src"], "prompts": ["bench/prompts"]}


def scen(d, sid, text, lines=(("TMT-12", 2),), replies=("quote A",)):
    p = d / sid
    (p / "inputs").mkdir(parents=True)
    rs = []
    for i, r in enumerate(replies):
        (p / "inputs" / f"r{i}.txt").write_text(r)
        rs.append({"supplier_id": f"S0{i}", "kind": "text", "file": f"inputs/r{i}.txt"})
    (p / "scenario.json").write_text(
        json.dumps(
            {
                "requirement": {"text": text, "lines": [{"sku": a, "qty": b} for a, b in lines]},
                "scripted_replies": rs,
            }
        )
    )


def test_duplicates_are_found(tmp_path):
    dev, ho = tmp_path / "dev", tmp_path / "ho"
    scen(dev, "neg1", "2 ton tmt chahiye Friday")
    scen(ho, "h1", "2 TON tmt chahiye, friday!")  # same text, different punctuation
    scen(ho, "h2", "something else", replies=("quote A",))  # same order, suppliers, replies
    scen(ho, "h3", "something else again", lines=(("CEM", 9),))  # genuinely new
    d = g3.holdout_dupes(ho, dev)
    assert any("h1" in x and "requirement text" in x for x in d)
    assert any("h2" in x and "same order" in x for x in d)
    assert not any("h3" in x for x in d)


def _repo(tmp_path):
    r = tmp_path / "repo"
    (r / "src").mkdir(parents=True)
    (r / "bench" / "prompts").mkdir(parents=True)
    (r / "world" / "scenarios").mkdir(parents=True)
    (r / "src" / "a.py").write_text("x=1\n")
    (r / "bench" / "prompts" / "p.txt").write_text("p")
    (r / ".gitignore").write_text(
        "bench/holdout/\nbench/results/\nbench/cache/\nbench/FROZEN.txt.bak\n"
    )
    for c in (
        ["init", "-q", "-b", "main"],
        ["add", "."],
        ["-c", "user.name=t", "-c", "user.email=t@t", "commit", "-qm", "x"],
    ):
        subprocess.run(["git", *c], cwd=r, check=True, capture_output=True)
    return r


def test_g3_freezes_before_running_and_pins_a_worktree(tmp_path, monkeypatch):
    monkeypatch.setattr(g3, "FROZEN_GROUPS", G)
    monkeypatch.setattr(freeze, "GROUPS", G)
    r = _repo(tmp_path)
    scen(r / "bench" / "holdout", "hx1", "brand new text", lines=(("AGG", 3),), replies=("zzz",))
    seed = tmp_path / "seed"
    calls = []

    def fake(cmd, cwd, env, check):
        # the freeze file must already exist, and the run must be pinned to the worktree
        assert (r / "bench" / "FROZEN.txt").exists()
        calls.append((cmd[cmd.index("--config") + 1], str(cwd), env["PYTHONPATH"]))
        return subprocess.CompletedProcess(cmd, 0)

    out = g3.run_g3(r, seed_path=seed, runner=fake, check_cache=False, keep_worktree=True)
    assert [c[0] for c in calls] == ["full", "baseline", "no_sie"]
    wt = r / "bench" / "cache" / f"wt-{out['sha']}"
    assert all(c[1] == str(wt) and c[2] == str(wt / "src") for c in calls)
    assert (wt / "bench" / "holdout").is_symlink() and (wt / "bench" / "results").is_symlink()
    text = (r / "bench" / "FROZEN.txt").read_text()
    assert "[holdout]" in text and "[code]" in text and seed.read_text().strip() not in text
    for c in ("full", "baseline", "no_sie"):
        assert (r / "bench" / "results" / f"g3-{c}" / "PINNED_SHA").read_text().strip() == out[
            "sha"
        ]


def test_g3_refuses(tmp_path, monkeypatch):
    monkeypatch.setattr(g3, "FROZEN_GROUPS", G)
    monkeypatch.setattr(freeze, "GROUPS", G)
    r = _repo(tmp_path)
    with pytest.raises(RuntimeError, match="no hold-out"):
        g3.run_g3(r, seed_path=tmp_path / "s", check_cache=False)
    scen(r / "bench" / "holdout", "hx1", "2 ton tmt chahiye")
    scen(r / "world" / "scenarios", "neg1", "2 ton tmt chahiye")
    with pytest.raises(RuntimeError, match="overlaps dev"):
        g3.run_g3(r, seed_path=tmp_path / "s", check_cache=False)
    (r / "world" / "scenarios" / "neg1").rename(r / "world" / "scenarios" / "gone")
    import shutil

    shutil.rmtree(r / "world" / "scenarios" / "gone")
    (r / "src" / "a.py").write_text("x=2\n")  # uncommitted change to a frozen path
    with pytest.raises(RuntimeError, match="uncommitted"):
        g3.run_g3(r, seed_path=tmp_path / "s", check_cache=False)


def test_build_holdout_mixes_parts_drops_duplicates_and_keeps_n(tmp_path):
    r = _repo(tmp_path)
    scen(r / "world" / "scenarios", "neg1", "dup text", lines=(("TMT", 1),))
    seed = tmp_path / "seed"

    def gen(cmd, env, check):
        prefix = cmd[cmd.index("--prefix") + 1]
        out = r / "bench" / "holdout"
        for i, text in enumerate(["dup text", f"{prefix} a", f"{prefix} b", f"{prefix} c"]):
            scen(out, f"{prefix}{i}", text, lines=(("X", i),), replies=(f"{prefix}{i}",))
            (out / "_hidden_expected").mkdir(exist_ok=True)
            (out / "_hidden_expected" / f"{prefix}{i}.json").write_text("{}")
        return subprocess.CompletedProcess(cmd, 0)

    parts = [(["gen", "--stress", "--prefix", "s"], 2), (["gen", "--prefix", "h"], 1)]
    res = g3.build_holdout(parts, r, spare=2, seed_path=seed, runner=gen)
    assert res["kept"] == 3 and set(res["dropped_duplicates"]) == {"h0", "s0"}
    ids = g3.holdout_ids(r / "bench" / "holdout")
    assert ids == ["h1", "s1", "s2"]
    assert not (r / "bench" / "holdout" / "_hidden_expected" / "s3.json").exists()
    with pytest.raises(FileExistsError):
        g3.build_holdout(parts, r, spare=2, seed_path=seed, runner=gen)


def test_g3_resumes_on_the_same_commit_only(tmp_path, monkeypatch):
    monkeypatch.setattr(g3, "FROZEN_GROUPS", G)
    monkeypatch.setattr(freeze, "GROUPS", G)
    r = _repo(tmp_path)
    scen(r / "bench" / "holdout", "hx1", "brand new text", lines=(("AGG", 3),), replies=("zzz",))
    seed = tmp_path / "seed"
    calls = []

    def fake(cmd, cwd, env, check):
        calls.append(cmd[cmd.index("--config") + 1])
        return subprocess.CompletedProcess(cmd, 1)

    out = g3.run_g3(r, seed_path=seed, runner=fake, check_cache=False, keep_worktree=True)
    wt = r / "bench" / "cache" / f"wt-{out['sha']}"
    assert (wt / "world" / "scenarios" / "hx1").is_symlink()  # hold-out visible to the frozen `run`
    first = (r / "bench" / "FROZEN.txt").read_text()
    out2 = g3.run_g3(
        r, sha=out["sha"], seed_path=seed, runner=fake, check_cache=False, keep_worktree=True
    )
    assert (r / "bench" / "FROZEN.txt").read_text() == first  # not rewritten on resume
    assert out2["sha"] == out["sha"] and len(calls) == 6
    (r / "src" / "a.py").write_text("x=3\n")
    subprocess.run(
        ["git", "-c", "user.name=t", "-c", "user.email=t@t", "commit", "-qam", "y"],
        cwd=r,
        check=True,
        capture_output=True,
    )
    with pytest.raises(FileExistsError):
        g3.run_g3(r, seed_path=seed, runner=fake, check_cache=False)  # a different commit
