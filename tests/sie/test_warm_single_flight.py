import threading
import time

from molbhav.sie import warm


def test_concurrent_warmups_probe_a_model_once(monkeypatch, tmp_path):
    monkeypatch.setenv("MOLBHAV_WARM_LOCK", str(tmp_path / "warm.lock"))
    resident: set[str] = set()
    probes: list[str] = []

    def probe(s, m):
        time.sleep(0.2)  # the load
        probes.append(m)
        resident.add(m)

    from molbhav.sie import client

    monkeypatch.setattr(client, "is_resident", lambda m: m in resident)
    monkeypatch.setattr(warm, "_probe", probe)
    ts = [threading.Thread(target=warm.keep_warm, args=(object(), ["m1"])) for _ in range(5)]
    [t.start() for t in ts]
    [t.join() for t in ts]
    assert probes == ["m1"]
