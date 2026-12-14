import time

from molbhav.intake import evidence
from molbhav.sie import client


def test_prefetch_one_in_flight_and_yields_to_reads(monkeypatch, tmp_path):
    monkeypatch.setenv("MOLBHAV_PREFETCH_LOCK", str(tmp_path / "p.lock"))
    live, peak, order = [0], [0], []
    base = client.inflight()  # other tests in the run may leave a call counted

    def fake_layout(msg, c, fetch=False, lang_hint=None):
        if getattr(msg, "msg_id", None) != "m":
            return  # a prefetch thread left by another test
        live[0] += 1
        peak[0] = max(peak[0], live[0])
        order.append(("prefetch-start", client.inflight() - base))
        time.sleep(0.15)
        live[0] -= 1

    monkeypatch.setattr(evidence, "layout", fake_layout)

    class M:
        kind, raw_path, msg_id = "pdf", "x.pdf", "m"

    monkeypatch.setattr(evidence, "PREFETCH_WAIT_S", 5.0)
    with client.busy():  # a real read is in flight: the prefetch must wait for it
        ts = [evidence.prefetch(M()) for _ in range(3)]
        time.sleep(0.4)
        assert order == []  # nothing started while the read was in flight
    [t.join() for t in ts]
    assert peak[0] == 1  # three prefetches, never two at once
    assert [x[1] for x in order] == [0, 0, 0]  # each started with no read in flight


def test_evidence_calls_are_not_counted_as_reads():
    base = client.inflight()
    with client.busy(False):
        assert client.inflight() == base
    with client.busy():
        assert client.inflight() == base + 1
    assert client.inflight() == base
