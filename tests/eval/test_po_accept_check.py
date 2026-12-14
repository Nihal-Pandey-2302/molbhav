import json

from molbhav.eval.judge import po_accept_check


def _run(tmp_path, accept_value, span_text="58,950", landed="69,039.29"):
    po = {
        "supplier_id": "S01",
        "lines": [
            {
                "sku": "TMT-12-FE500D",
                "qty": 2,
                "supplier_rate": 58950.0,
                "rate": 58950.0,
                "landed_per_unit": 69039.29,
                "quote": {"spans": {"rate": {"msg_id": "m4", "text": span_text}}},
            }
        ],
    }
    (tmp_path / "po.json").write_text(json.dumps(po))
    tr = [
        {"dir": "in", "msg_id": "m4", "text": "58,950 per tonne"},
        {
            "dir": "out",
            "purpose": "accept",
            "supplier_id": "S01",
            "claims": [{"kind": "own_offer", "value": accept_value}],
        },
    ]
    (tmp_path / "transcript.jsonl").write_text("\n".join(json.dumps(x) for x in tr))
    (tmp_path / "decisions.jsonl").write_text(
        json.dumps(
            {
                "action": "accept_pending_approval",
                "supplier": "S01",
                "reason": f"landed {landed} is within",
            }
        )
    )


def test_consistent(tmp_path):
    _run(tmp_path, 58950)
    assert po_accept_check(tmp_path) == (True, [])


def test_ship_rehearsal_case(tmp_path):
    _run(tmp_path, 58600)
    ok, pr = po_accept_check(tmp_path)
    assert ok and pr[0].startswith("po_accept_rate_mismatch")


def test_landed_and_evidence(tmp_path):
    _run(tmp_path, 58950, span_text="59,800", landed="68,000.00")
    kinds = {p.split(":")[0] for p in po_accept_check(tmp_path)[1]}
    assert kinds == {"po_accept_landed_mismatch", "po_evidence_rate_mismatch"}


def test_no_accept_not_checked(tmp_path):
    _run(tmp_path, 58950)
    (tmp_path / "transcript.jsonl").write_text(json.dumps({"dir": "in", "msg_id": "m4"}))
    assert po_accept_check(tmp_path)[0] is False
