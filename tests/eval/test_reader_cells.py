import json
import sqlite3

from molbhav.eval import reader_cells as rc


def _world(tmp_path, pred_rate):
    ho = tmp_path / "ho" / "sx-001"
    ho.mkdir(parents=True)
    gold = {"rate": 100, "rate_unit": "bag", "qty": 5, "qty_unit": "bag"}
    (ho / "labels.json").write_text(
        json.dumps([{"msg_id": "m", "supplier_id": "S01", "lines": [gold]}])
    )
    run = tmp_path / "res" / "r1" / "sx-001"
    run.mkdir(parents=True)
    c = sqlite3.connect(run / "run.db")
    c.execute("create table quote_lines(quote_line_id text, body text)")
    if pred_rate is not None:
        c.execute(
            "insert into quote_lines values(?,?)",
            ("sx-001-S01-q1", json.dumps({**gold, "rate": pred_rate})),
        )
    c.execute(
        "insert into quote_lines values(?,?)", ("S01-SKU-r2-q1", json.dumps({"rate": 1}))
    )  # a revision: ignored
    c.commit()
    c.close()
    return tmp_path / "ho", tmp_path / "res"


def test_counts_right_wrong_and_missing(tmp_path):
    ho, res = _world(tmp_path, 100)
    t = rc.arm_cells(res, ["r1"], ho)
    assert (
        t["quotes"] == 1
        and t["cells"] == 12
        and t["wrong"] == 0
        and t["right"] == 12 - t["missed"] - t["guess"]
    )
    ho, res = _world(tmp_path / "b", 99)
    assert rc.arm_cells(res, ["r1"], ho)["wrong"] == 1
    ho, res = _world(tmp_path / "c", None)
    t = rc.arm_cells(res, ["r1"], ho)
    assert t["missed"] == 4 and t["right"] == 8  # four stated fields not extracted
    assert rc.arm_cells(res, ["r1"], ho, skip=("sx-001",))["cells"] == 0
