import time

import pytest

from molbhav.sie import client as c


class Slow:
    def encode(self, model, *a, **k):
        time.sleep(1.0)
        return "late"


def make(monkeypatch, resident=True):
    s = c.Sie.__new__(c.Sie)
    s._remote = Slow()
    monkeypatch.setattr(c, "is_resident", lambda m: resident)
    return s


def test_light_resident_model_times_out_to_local(monkeypatch):
    monkeypatch.setenv("MOLBHAV_SERVERLESS_DEADLINE_S", "0.2")
    s = make(monkeypatch)
    with pytest.raises(TimeoutError, match="served locally"):
        s._remote_call("encode", "BAAI/bge-m3", "BAAI/bge-m3", (), {})


def test_no_deadline_when_off_or_not_resident(monkeypatch):
    monkeypatch.setenv("MOLBHAV_SERVERLESS_DEADLINE_S", "0")
    assert make(monkeypatch)._remote_call("encode", "BAAI/bge-m3", "BAAI/bge-m3", (), {}) == "late"
    monkeypatch.setenv("MOLBHAV_SERVERLESS_DEADLINE_S", "0.2")
    assert make(monkeypatch, resident=False)._remote_call("encode", "BAAI/bge-m3", "BAAI/bge-m3", (), {}) == "late"
