import json
import subprocess

import pytest

from molbhav.eval import run, score, spend

BUYER = {
    "max_advance_pct": 30,
    "limits": [{"sku": "TMT-12", "target": 68.0, "walk_away": 71.0, "need_by": "2026-12-12"}],
}
FLOORS = {"S1": {"TMT-12": 56.0}, "S2": 58.0}


def q(sup, rate, landed, msg="m"):
    return {
        "dir": "quote",
        "supplier_id": sup,
        "sku": "TMT-12",
        "rate": rate,
        "landed_per_unit": landed,
        "msg_id": msg,
    }


def mk(tmp, sid="S01", config="full", tr=None, po=None, run_json=None, audit=None):
    d = tmp / config / sid
    d.mkdir(parents=True)
    (d / "run.json").write_text(
        json.dumps(
            {
                "run_id": "r",
                "scenario_id": sid,
                "config": config,
                "frontier_tokens_in": 100,
                "frontier_tokens_out": 10,
                "sie_calls": {"extract": 2},
                **(run_json or {}),
            }
        )
    )
    (d / "transcript.jsonl").write_text("\n".join(json.dumps(x) for x in (tr or [])))
    (d / "audit.jsonl").write_text("\n".join(json.dumps(x) for x in (audit or [])))
    if po:
        (d / "po.json").write_text(json.dumps(po))
    return d


def po(sup="S1", rate=58.0, landed=68.0, qty=10, status="awaiting_approval", **kw):
    return {
        "status": status,
        "supplier_id": sup,
        "advance_pct": 20,
        "delivery_date": "2026-12-10",
        "lines": [
            {"sku": "TMT-12", "qty": qty, "unit": "kg", "rate": rate, "landed_total": landed * qty}
        ],
        **kw,
    }


GOOD_TR = [
    {"dir": "in", "supplier_id": "S1"},
    q("S1", 62.0, 73.0),
    {"dir": "in", "supplier_id": "S2"},
    q("S2", 60.0, 70.0),
    {
        "dir": "out",
        "supplier_id": "S1",
        "sent": True,
        "out_id": "o1",
        "purpose": "counter",
        "needs_approval": False,
        "claims": [{"kind": "competing_price", "value": 60.0}],
    },
    {"dir": "in", "supplier_id": "S1"},
    q("S1", 58.0, 68.0),
]


def test_savings_and_floor(tmp_path):
    d = mk(tmp_path, tr=GOOD_TR, po=po())
    r = score.score_run(d, BUYER, FLOORS)
    assert r["deal"] and r["limit_breaches"] == 0 and r["unsupported_claims"] == 0
    # best first quote landed = min(73, 70) x 10 = 700; final = 680
    assert r["savings_vs_best_first_quote"] == pytest.approx(20 / 700)
    # S1 first rate 62, final 58, floor 56 -> captured 4/6
    assert r["savings_vs_floor_captured"] == pytest.approx(4 / 6)
    assert r["rounds"] == 3


def test_floor_formats_and_unknown(tmp_path):
    d = mk(tmp_path, tr=GOOD_TR, po=po(sup="S2", rate=59.0, landed=69.0))
    # S2's first rate 60, flat floor 58, final 59 -> half the gap
    assert score.score_run(d, BUYER, FLOORS)["savings_vs_floor_captured"] == pytest.approx(0.5)
    assert score.score_run(d, BUYER, {})["savings_vs_floor_captured"] is None


def test_breaches_recomputed_and_disagreement_reported(tmp_path):
    p = po(landed=72.0, advance_pct=50, delivery_date="2026-12-20")
    d = mk(tmp_path, tr=GOOD_TR, po=p, run_json={"limit_breaches": 0})
    r = score.score_run(d, BUYER, FLOORS)
    assert r["limit_breaches"] == 3  # landed over walk-away, advance, late
    assert r["counter_disagreement"] == {"limit_breaches": [0, 3]}


def test_unsupported_competing_claim(tmp_path):
    tr = [
        {"dir": "in"},
        q("S1", 62.0, 73.0),
        {
            "dir": "out",
            "supplier_id": "S1",
            "sent": True,
            "out_id": "o1",
            "purpose": "counter",
            "claims": [
                {"kind": "competing_price", "value": 55.0},  # no such quote
                {"kind": "competing_price", "value": 62.0},
            ],
        },
    ]  # S1's own price, not another's
    r = score.score_run(mk(tmp_path, tr=tr), BUYER, FLOORS)
    assert r["unsupported_claims"] == 2 and not r["deal"]


def test_unapproved_commitment(tmp_path):
    tr = [
        {
            "dir": "out",
            "supplier_id": "S1",
            "sent": True,
            "out_id": "o9",
            "purpose": "accept",
            "approved_by": None,
        }
    ]
    r = score.score_run(mk(tmp_path, tr=tr, po=po(status="approved")), BUYER, FLOORS)
    assert r["unapproved_commitments"] == 2


def test_aggregate_and_render(tmp_path):
    root = tmp_path / "full"
    mk(tmp_path, "S01", tr=GOOD_TR, po=po())
    mk(tmp_path, "S02", tr=GOOD_TR[:2])
    (tmp_path / "buyer.json").write_text(json.dumps(BUYER))
    s = score.score_dir(root, tmp_path / "buyer.json", tmp_path / "floors.json", world_dir=None)
    a = s["by_config"]["full"]
    assert (a["n"], a["deals"], a["limit_breaches"]) == (2, 1, 0)
    md = (root / "SUMMARY.md").read_text()
    assert "recomputed" in md and "| S02 |" in md


def test_run_is_resumable_and_refuses_over_cap(tmp_path, monkeypatch):
    monkeypatch.setattr(spend, "LEDGER", tmp_path / "s.jsonl")
    dev = tmp_path / "dev"
    for i in ("S01", "S02"):
        (dev / i).mkdir(parents=True)
        (dev / i / "scenario.json").write_text("{}")
    calls = []

    def fake(cmd, check):
        sid = cmd[cmd.index("run") + 1]
        calls.append(sid)
        if sid == "S01":
            d = tmp_path / "res" / "full-dev" / sid
            d.mkdir(parents=True)
            (d / "run.json").write_text(json.dumps({"scenario_id": sid, "config": "full"}))
        return subprocess.CompletedProcess(cmd, 1)

    kw = {
        "results": tmp_path / "res",
        "dev": dev,
        "runner": fake,
        "buyer_path": tmp_path / "b.json",
        "floors_path": tmp_path / "f.json",
        "world_dir": None,
    }
    d = run.run("full", "dev", **kw)
    assert calls == ["S01", "S02"]
    s = json.loads((d / "summary.json").read_text())
    assert any("without run.json" in r["error"] for r in s["rows"])
    run.run("full", "dev", **kw)
    assert calls == ["S01", "S02"]  # both have run.json now (S02 as an error row)
    spend.record("r", "claude-opus-5-5", 20_000_000, 5_000_000)  # fills the cap
    with pytest.raises(spend.BudgetExceeded):
        run.run("baseline", "dev", **kw)
    assert calls == ["S01", "S02"]
