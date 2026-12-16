"""value_metrics: saved per order, paired against the baseline, owner counts, bluffs; deck_numbers maps them."""

import json
from pathlib import Path

from molbhav.eval import value_metrics as vm


def _arm(root: Path, name: str, rows: list[dict]) -> None:
    d = root / f"{name}-r1"
    d.mkdir(parents=True)
    (d / "summary.json").write_text(json.dumps({"rows": rows}))
    for r in rows:
        s = d / r["scenario_id"]
        s.mkdir()
        (s / "run.json").write_text(json.dumps({"holds": r.pop("_holds", 0)}))
        (s / "transcript.jsonl").write_text("{}\n" * r.pop("_msgs", 4))
        (s / "audit.jsonl").write_text(
            '{"result_digest": "enquiry sent to 3 suppliers"}\n' + '{"tool": "claim_check_blocked"}\n' * r.pop("_blocked", 0)
        )


def row(sid, deal, final=None, best=None, own=None, appr=1, **kw):
    return {"scenario_id": sid, "deal": deal, "final_landed_total": final, "best_first_quote_total": best, "own_first_quote_total": own,
            "approvals_requested": appr, "limit_breaches": 0, "limit_leaks": 0, "unsupported_claims": 0, **kw}


def test_figures_and_baseline_pairing(tmp_path):
    _arm(tmp_path, "eng", [row("a", True, 90, 100, 110, _holds=1, _msgs=6, _blocked=2), row("b", True, 180, 200, 200), row("c", False)])
    _arm(tmp_path, "base", [row("a", True, 100, 100, 100), row("b", False), row("c", False)])
    d = vm.run({"live": "eng", "baseline": "base"}, tmp_path / "out", root=tmp_path, ledger=tmp_path / "none.jsonl")
    a = d["arms"]["live"]
    assert a["deals"] == 2 and a["scenario_runs"] == 3
    assert a["saved_vs_best_first"]["inr_median"] == 15 and a["saved_vs_first"]["inr_median"] == 20 and a["saved_vs_first"]["n"] == 2
    assert a["owner_actions_median"] == 2.5 and a["messages_handled_median"] == 5.0 and a["bluffs_blocked"] == 2
    v = a["vs_baseline"]
    assert v["paired_deals"] == 1 and v["inr_median"] == 10 and (v["baseline_deals"], v["baseline_scenario_runs"]) == (1, 3)
    assert "SECONDARY" in (tmp_path / "out" / "VALUE.md").read_text()


def test_deck_numbers_maps_the_value_slots(tmp_path, monkeypatch):
    from molbhav.eval import deck_numbers as dn

    _arm(tmp_path, "eng", [row("a", True, 90, 100, 110)])
    vm.run({"live": "eng"}, tmp_path / "v", root=tmp_path, ledger=tmp_path / "none.jsonl")
    monkeypatch.setattr(dn, "VALUE_FILE", tmp_path / "v" / "value.json")
    monkeypatch.setattr(dn, "ROOT", tmp_path)
    n, s = dn.value_figures()
    assert n["saved_vs_best_first_inr"] == 10 and n["saved_vs_first_inr"] == 20 and "baseline_deals" not in n
    assert set(s) == set(n)


def test_landed_pick_against_headline_pick():
    rows = [
        {"headline_pick_first_total": 120.0, "best_first_quote_total": 100.0, "deal": True, "final_landed_total": 95.0},
        {"headline_pick_first_total": 80.0, "best_first_quote_total": 80.0, "deal": False},
        {"headline_pick_first_total": None, "best_first_quote_total": 50.0},
    ]
    h = vm.landed_vs_headline(rows)
    assert (h["scenarios"], h["headline_not_cheapest"]) == (2, 1)
    assert h["pick_inr_mean"] == 10.0 and h["pick_inr_mean_when_different"] == 20.0 and h["final_vs_headline_inr_median"] == 25.0


def test_headline_pick_is_lowest_rate_ties_by_key():
    from molbhav.eval.judge import headline_pick

    assert headline_pick({"S03": 55.0, "S02": 54.0, "S01": 54.0}) == "S01"
    assert headline_pick({"S05": 60.5}) == "S05" and headline_pick({}) is None


def test_scale_split_sums_exactly_per_scenario():
    rows = [
        {"scenario_id": f"s{i}", "deal": True, "headline_pick_first_total": h, "own_first_quote_total": o, "final_landed_total": f}
        for i, (h, o, f) in enumerate([(120.10, 110.20, 100.05), (50.33, 50.33, 49.99), (99.99, 101.01, 97.77), (1234.56, 1200.10, 1100.20)])
    ]
    rows += [{"scenario_id": "no-deal", "deal": False, "headline_pick_first_total": 1, "own_first_quote_total": 1, "final_landed_total": None},
             {"scenario_id": "no-own", "deal": True, "headline_pick_first_total": 1, "own_first_quote_total": None, "final_landed_total": 1}]
    sp = vm.split_per_scenario(rows)
    assert len(sp) == 4
    from decimal import Decimal

    for x in sp:  # exact, not approximate
        assert Decimal(str(x["pick"])) + Decimal(str(x["bargaining"])) == Decimal(str(x["total"]))
    s = vm.scale(rows, cost_inr=2.0, orders_per_month=10, note="n")
    assert s["n"] == 4 and s["per_order"]["total"]["median"] == vm._med([x["total"] for x in sp]) and s["inr_per_month"] == round(s["value_inr_per_order"] * 10, 2)
    assert s["saved_per_rupee"] == round(s["value_inr_per_order"] / 2.0, 1) and s["per_order"]["pick"]["mean"] is not None
    assert vm.scale([rows[4]]) is None


def test_sie_depth(tmp_path):
    tab = tmp_path / "T.md"
    tab.write_text("| step | without SIE | with SIE | evidence |\n|---|---|---|---|\n| Item matching, 198 | lexical 88% | bge 97% | `x` |\n")
    card = tmp_path / "c.json"
    card.write_text(json.dumps({"session": "s", "sie_calls": 20, "sie_steps": 20, "frontier_steps": 5, "sie_share_pct": 80.0, "by_model": [
        {"model": "BAAI/bge-m3", "calls": 9, "serverless_calls": 9}, {"model": "mystery/m", "calls": 1}, {"model": "frontier", "calls": 3}]}))
    d = vm.sie_depth(card, tab)
    assert d["models"] == 2 and "lexical 88%" in d["by_model"][0]["measured"][0] and "no ablation row" in d["by_model"][1]["measured"][0]


def test_deck_headline_frequency_keys_and_no_rupee_chain(tmp_path, monkeypatch):
    from molbhav.eval import deck_numbers as dn

    rows = [{"scenario_id": "a", "deal": True, "final_landed_total": 90, "best_first_quote_total": 100, "own_first_quote_total": 110,
             "headline_pick_first_total": 120, "approvals_requested": 1}]
    _arm(tmp_path, "eng", rows)
    vm.run({"live": "eng"}, tmp_path / "v", root=tmp_path, ledger=tmp_path / "none.jsonl")
    monkeypatch.setattr(dn, "VALUE_FILE", tmp_path / "v" / "value.json")
    monkeypatch.setattr(dn, "ROOT", tmp_path)
    n, _ = dn.value_figures()
    assert (n["headline_not_cheapest"], n["headline_not_cheapest_count"], n["headline_not_cheapest_n"]) == ("1 of 1", 1, 1)
    assert "landed_pick_saving_inr" not in n and "landed_pick_saving_pct" not in n


def test_short_lines_and_repo_relative_sources(tmp_path):
    row = ["Item matching, 198 dev mentions", "lexical only: top-1 88.4%, 23 wrong", "bge-m3: top-1 97.0%, 0 wrong", "`x`"]
    assert vm.short_line(row) == "Item matching: 88.4% → 97.0%"
    assert vm.short_line(["Voice, n", "none", "none", "x"]) == "Voice"
    assert vm.scale([{"scenario_id": "a", "deal": True, "headline_pick_first_total": 10, "own_first_quote_total": 9, "final_landed_total": 8}],
                    orders_per_month=4)["orders_note_short"] == "Illustration: 4 orders a month, assumed (no survey)"
    assert len(vm.scale([{"scenario_id": "a", "deal": True, "headline_pick_first_total": 10, "own_first_quote_total": 9, "final_landed_total": 8}])["orders_note_short"]) <= 70
    assert vm._rel(vm.ROOT / "bench" / "x.md") == "bench/x.md"


def test_deck_numbers_build_keeps_other_roles_keys(tmp_path, monkeypatch):
    import json

    from molbhav.eval import deck_numbers as N

    monkeypatch.setattr(N, "FINAL_SESSION", None)
    (tmp_path / "deck.json").write_text(json.dumps({"supplier_link": "keep", "intent_acc": "stale"}))
    p, _ = N.build(tmp_path)
    n = json.loads(p.read_text())
    assert n["supplier_link"] == "keep"
    assert n["intent_acc"] != "stale"
    assert n["money_fuzz"].endswith("0 failures")
