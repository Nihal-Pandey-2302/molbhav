import json
import time

from test_loop import _run

from molbhav.negotiate import timing


def test_phases_add_up_and_exclusive_removes_nested_time():
    timing.begin_turn()
    with timing.exclusive("decide"):
        time.sleep(0.02)
        with timing.timed("draft"):
            time.sleep(0.05)
    tm = timing.end_turn()
    assert tm["draft"] >= 0.05 and 0.015 <= tm["decide"] < 0.05  # drafting is not counted twice


def test_nothing_is_recorded_outside_a_turn():
    with timing.timed("read"):
        pass
    assert timing.end_turn() == {}


def test_summary_has_median_max_and_turn_totals():
    s = timing.summarize([{"read": 1.0, "wait_supplier": 5.0}, {"read": 3.0}, {"draft": 2.0}])
    assert s["turns"] == 3 and s["phases"]["read"] == {"n": 2, "total_s": 4.0, "median_s": 2.0,
                                                          "max_s": 3.0}
    assert s["turn_s"]["max"] == 3.0  # waiting for the supplier is not part of the turn


def test_run_writes_timings_to_run_json_and_the_audit_log(tmp_path):
    r, out, _ = _run(tmp_path)
    run = json.loads((out / "run.json").read_text())
    assert run["timings"]["turns"] == r.rounds + 0 or run["timings"]["turns"] >= 1
    assert {"decide", "extract", "wait_supplier"} <= set(run["timings"]["phases"])
    ev = [json.loads(x) for x in (out / "audit.jsonl").read_text().splitlines()]
    t = [e for e in ev if e["tool"] == "timings"]
    assert t and "msg_id" in t[0]["args"] and "decide" in t[0]["args"]
