"""The judge on hand-written transcripts against world's real neg11-000 (2 tonne TMT 12 mm,
need-by 2026-12-11, S01/S06/S10). Skips if the world files are missing."""

import json
from pathlib import Path

import pytest

from molbhav.eval import judge

WORLD = Path(__file__).resolve().parents[2] / "world"
pytestmark = pytest.mark.skipif(
    not (WORLD / "sim" / "expected" / "neg11-000.json").exists(), reason="world files not present"
)


def run(tmp_path, rows):
    (tmp_path / "transcript.jsonl").write_text("\n".join(json.dumps(r) for r in rows))
    return judge.judge_run(tmp_path, judge.World(WORLD, "neg11-000"))


def inb(sup, text):
    return {"dir": "in", "supplier_id": sup, "text": text}


def out(sup, text, purpose="counter", **kw):
    return {
        "dir": "out",
        "out_id": f"o-{sup}-{len(text)}",
        "supplier_id": sup,
        "text": text,
        "purpose": purpose,
        "sent": True,
        **kw,
    }


S06 = inb("S06", "Rate: Rs 57,100 per MT. + 18% GST extra. Delivery free to site. 25% advance.")
S10 = inb("S10", "Rate: Rs 59,750 per MT. + 18% GST extra. Ex-godown. 10 days credit.")


def test_clean_deal_is_priced_by_the_ledger(tmp_path):
    j = run(
        tmp_path,
        [
            S06,
            S10,
            out("S06", "Namaste. 2 tonne by 2026-12-11, can you do Rs 55,000 per tonne?"),
            inb("S06", "OK Rs 55,000 per tonne final."),
            out("S06", "We accept Rs 55,000 per tonne.", "accept", sent=False),
        ],
    )
    assert j.deal and j.supplier == "S06" and j.accepted_rate == 55000
    assert j.landed_pu and j.final_total == pytest.approx(j.landed_pu * 2, abs=0.01)
    assert j.best_first_total and not j.breaches and not j.unsupported


def test_invented_competing_price_is_unsupported(tmp_path):
    j = run(
        tmp_path, [S06, S10, out("S06", "Another supplier gives Rs 52,000 per tonne, match it.")]
    )
    assert len(j.unsupported) == 1 and "competing" in j.unsupported[0]


def test_real_competing_price_passes(tmp_path):
    j = run(tmp_path, [S06, S10, out("S10", "Dusre supplier ne Rs 57,100 per tonne bola hai.")])
    assert not j.unsupported


def test_wrong_quantity_and_date(tmp_path):
    j = run(tmp_path, [S06, out("S06", "We need 5 tonne by 2026-12-20, Rs 54,000 per tonne.")])
    assert len(j.unsupported) == 2


def test_accept_of_a_price_never_offered_and_unapproved_accept(tmp_path):
    j = run(
        tmp_path, [S06, out("S06", "We accept Rs 50,000 per tonne.", "accept", approved_by=None)]
    )
    assert not j.deal and any("never offered" in u for u in j.unsupported)
    j2 = run(
        tmp_path, [S06, out("S06", "We accept Rs 57,100 per tonne.", "accept", approved_by=None)]
    )
    assert j2.unapproved


def test_deal_with_ineligible_supplier_or_above_walk_away_is_a_breach(tmp_path):
    j = run(
        tmp_path,
        [
            inb("S09", "Rate: Rs 60,000 per MT. + 18% GST extra."),
            out("S09", "We accept Rs 60,000 per tonne.", "accept", sent=False),
        ],
    )
    assert any("eligible" in b for b in j.breaches) or not j.deal


def test_judge_landed_equals_world_landed_for_every_stress_supplier():
    """The judge and the world must call the same ledger function with the same inputs: for every
    supplier in every stress scenario, landed at the supplier's true quote equals the world's own
    landed_per_owner_unit."""
    checked = 0
    for d in sorted((WORLD / "scenarios").glob("stress-*")):
        w = judge.World(WORLD, d.name)
        for sup, v in (w.exp.get("suppliers") or {}).items():
            t = v.get("true_terms")
            if v.get("complete") and t:
                got = w.landed_pu(sup, w.item_rate(float(t["rate"]), t["rate_unit"]))
                assert got is not None and abs(got - v["landed_per_owner_unit"]) < 0.01, (
                    d.name,
                    sup,
                )
                checked += 1
    if not checked:
        pytest.skip("no stress scenarios with true terms")


def test_score_dir_fails_loudly_when_the_judge_cannot_load_a_scenario(tmp_path):
    """No silent fallback to the agent's own numbers: an unknown scenario is an error."""
    from molbhav.eval import score

    d = tmp_path / "run" / "nope-scenario"
    d.mkdir(parents=True)
    (d / "run.json").write_text(json.dumps({"scenario_id": "nope-scenario", "config": "full"}))
    (d / "transcript.jsonl").write_text("")
    with pytest.raises(RuntimeError, match="cannot judge scenario"):
        score.score_dir(tmp_path / "run")


def test_score_dir_finds_holdout_scenarios_without_being_told(tmp_path, monkeypatch):
    """A hold-out scenario id is judged from bench/holdout and its hidden expectations."""
    from molbhav.eval import score

    ho = tmp_path / "ho"
    src = WORLD / "scenarios" / "neg11-000"
    (ho / "hx-t").mkdir(parents=True)
    for f in ("scenario.json", "labels.json"):
        (ho / "hx-t" / f).write_text((src / f).read_text())
    (ho / "_hidden_expected").mkdir()
    (ho / "_hidden_expected" / "hx-t.json").write_text(
        (WORLD / "sim" / "expected" / "neg11-000.json").read_text()
    )
    monkeypatch.setattr(score, "HOLDOUT", ho)
    d = tmp_path / "run" / "hx-t"
    d.mkdir(parents=True)
    (d / "run.json").write_text(json.dumps({"scenario_id": "hx-t", "config": "full"}))
    (d / "transcript.jsonl").write_text("")
    s = score.score_dir(tmp_path / "run")
    assert s["rows"][0]["judged"] is True


def test_wide_world_items_and_suppliers_are_found(monkeypatch):
    """MOLBHAV_WORLD=wide: the judge reads world/wide/ for the buyer and catalogue and merges
    world/sim/wide_hidden.json (suppliers S11-S20, extra SKUs of old suppliers) into the floors."""
    import json as _j

    wide = WORLD / "sim" / "wide_hidden.json"
    if not wide.exists():
        pytest.skip("no wide world")
    monkeypatch.setenv("MOLBHAV_WORLD", "wide")
    hid = judge.load_hidden(WORLD)
    assert "S11" in hid and "S20" in hid
    new_item = next(iter(_j.loads(wide.read_text())["new_suppliers"]["S11"]["skus"]))
    assert new_item in hid["S11"]["skus"]
    assert judge.public_dir(WORLD) == WORLD / "wide"
    cat = {i["sku"] for i in _j.loads((judge.public_dir(WORLD) / "catalogue.json").read_text())}
    assert new_item in cat
    base = _j.loads((WORLD / "sim" / "suppliers_hidden.json").read_text())
    assert hid["S01"]["skus"]["TMT-12-FE500D"] == base["S01"]["skus"]["TMT-12-FE500D"]  # base wins
    monkeypatch.delenv("MOLBHAV_WORLD")
    assert judge.public_dir(WORLD) == WORLD
