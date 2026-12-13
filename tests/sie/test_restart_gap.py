import time

import pytest

from molbhav.sie import client as c


def _setup(monkeypatch, tmp_path, since, remote):
    stamp = tmp_path / "last-restart"
    if since is not None:
        stamp.write_text(str(time.time() - since))
    calls = []
    monkeypatch.setattr(c, "RESTART_STAMP", stamp)
    monkeypatch.setattr(c, "RESTART_MIN_GAP_S", 600.0)
    monkeypatch.setattr(c, "fits", lambda m: bool(calls))
    monkeypatch.setattr(c, "restart_server", lambda *a, **k: calls.append(1))
    monkeypatch.setattr(c, "_wait_for_live_sessions", lambda: None)
    monkeypatch.setattr(c, "_serverless_equivalent", lambda m: remote)
    return stamp, calls


def test_second_restart_within_gap_goes_to_serverless(monkeypatch, tmp_path):
    _, calls = _setup(monkeypatch, tmp_path, 30, True)
    with pytest.raises(c.RestartThrash):
        c._make_room("m")
    assert calls == []


def test_no_equivalent_waits_out_the_gap(monkeypatch, tmp_path):
    _, calls = _setup(monkeypatch, tmp_path, 590, False)
    slept = []
    monkeypatch.setattr(c.time, "sleep", lambda s: slept.append(s))
    c._make_room("m")
    assert calls == [1] and 9 < slept[0] <= 10


def test_first_restart_runs_and_stamps(monkeypatch, tmp_path):
    stamp, calls = _setup(monkeypatch, tmp_path, None, True)
    c._make_room("m")
    assert calls == [1] and stamp.exists()
