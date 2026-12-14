"""A judge's own upload on the live console reaches SIE: strict (cache-only) reading is lifted for a session with a human supplier, and
stays on for a simulated-only request (eval, h2)."""
import pytest

from molbhav.agent.live.worker import live_read_mode
from molbhav.contracts import InboundMessage
from molbhav.intake import ReadCacheMiss
from molbhav.intake.read import read_ex


class Fake:
    def __init__(self, out):
        self.out, self.calls = out, []

    def extract_item(self, model, item, **kw):
        self.calls.append(model)
        return self.out


def _msg(path):
    return InboundMessage("up1", "t-S10", "S10", "2026-12-14T00:00:00+00:00", "voice", raw_path=str(path))


def test_a_human_session_lifts_strict_and_the_upload_is_read(tmp_path, monkeypatch):
    live = tmp_path / "live" / "run1" / "uploads"
    live.mkdir(parents=True)
    f = live / "reply.wav"
    f.write_bytes(b"audio")
    monkeypatch.setenv("MOLBHAV_READ_CACHE", str(tmp_path / "cache"))
    monkeypatch.setenv("MOLBHAV_READ_STRICT", "1")  # what a pinned-run shell would leave in the environment
    c = Fake({"data": {"text": "rate 58000 per tonne"}})
    with pytest.raises(ReadCacheMiss):  # before: the upload would not be read
        read_ex(_msg(f), c)
    assert live_read_mode({"suppliers": {"S10": "human", "S01": "sim"}}) is True
    m, _ = read_ex(_msg(f), c)
    assert m.text == "rate 58000 per tonne" and len(c.calls) == 1  # reached the (stubbed) SIE client


def test_a_simulated_only_request_stays_strict(monkeypatch):
    monkeypatch.setenv("MOLBHAV_READ_STRICT", "1")
    assert live_read_mode({"suppliers": {"S10": "sim", "S01": "sim"}}) is False
    import os

    assert os.environ["MOLBHAV_READ_STRICT"] == "1"


def test_unset_strict_is_untouched(monkeypatch):
    monkeypatch.delenv("MOLBHAV_READ_STRICT", raising=False)
    assert live_read_mode({"suppliers": {"S10": "human"}}) is False
