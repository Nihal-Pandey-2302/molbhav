import importlib.util
import json
import os
from pathlib import Path

import pytest

from molbhav.cli import main
from molbhav.world import vocab
from molbhav.world.generate_stress import KINDS, TRAPS, generate_stress

needs_piper = pytest.mark.skipif(
    importlib.util.find_spec("piper") is None,
    reason="piper-tts not installed (uv sync --group world)")



@needs_piper
def test_stress_generator_deterministic_and_expectations_from_ledger(tmp_path):
    a = generate_stress(41, 12, tmp_path / "a")
    b = generate_stress(41, 12, tmp_path / "b")
    assert a == b and len(a) == 12
    traps = 0
    kinds = set()
    for sid in a:
        assert (tmp_path / "a" / sid / "labels.json").read_text() == (
            tmp_path / "b" / sid / "labels.json").read_text()
        h = json.loads((tmp_path / "a/_hidden_expected" / f"{sid}.json").read_text())
        assert h["winner_by_first_quote_landed"] in h["eligible_suppliers"]
        w = h["suppliers"][h["winner_by_first_quote_landed"]]
        assert w["complete"] and w["ledger_trail"]
        assert all(w["landed_per_owner_unit"] <= h["suppliers"][s]["landed_per_owner_unit"]
                   for s in h["eligible_suppliers"])
        traps += h["headline_is_trap"]
        sc = json.loads((tmp_path / "a" / sid / "scenario.json").read_text())
        kinds.add(sc["facts"]["stress_kind"])
        blob = json.dumps(sc)
        assert all(word not in blob for word in ("winner", "floor", "persona", "landed_per"))
        assert len(sc["live_sim"]) == len(sc["scripted_replies"]) >= 2
    assert traps >= 10  # the trap bites in nearly every draw
    assert len(kinds) >= 6


@needs_piper
def test_stress_covers_every_trap_kind_over_enough_draws(tmp_path):
    ids = generate_stress(42, 30, tmp_path)
    seen = {json.loads((tmp_path / s / "scenario.json").read_text())["facts"]["stress_kind"]
            for s in ids}
    assert seen == set(KINDS)
    assert set(KINDS) == set(TRAPS)


@needs_piper
def test_stress_item_mentions_are_not_catalogue_aliases(tmp_path):
    aliases = vocab.catalogue_alias_norms()
    ids = generate_stress(43, 16, tmp_path)
    total = hit = 0
    for sid in ids:
        for lab in json.loads((tmp_path / sid / "labels.json").read_text()):
            total += 1
            hit += vocab.norm(lab["lines"][0]["raw_item"]) in aliases
    assert total >= 40 and hit / total < 0.30, f"{hit}/{total}"


@needs_piper
def test_stress_cli_holdout_seed_from_env_never_in_output(tmp_path, monkeypatch, capsys):
    seed = "918273645"
    monkeypatch.setenv("MOLBHAV_HOLDOUT_SEED", seed)
    out = tmp_path / "ho"
    assert main(["world", "generate", "--n", "3", "--prefix", "h", "--stress",
                 "--out", str(out)]) == 0
    printed = capsys.readouterr().out
    assert seed not in printed
    ids = printed.split()
    assert len(ids) == 3
    for root, _d, files in os.walk(out):
        assert seed not in root
        for f in files:
            assert seed not in f
            if f.endswith(".json"):
                assert seed not in (Path(root) / f).read_text()
    for sid in ids:
        assert (out / sid / "scenario.json").exists()
        assert (out / "_hidden_expected" / f"{sid}.json").exists()


@needs_piper
def test_stress_scenarios_load_through_runtime(tmp_path, monkeypatch):
    import molbhav.world.runtime as rt

    ids = generate_stress(44, 4, tmp_path)
    monkeypatch.setattr(rt, "SCEN", tmp_path)
    for sid in ids:
        s = rt.load_scenario(sid)
        assert set(s["sims"]) == set(s["requirement"]["supplier_ids"])
