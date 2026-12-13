import httpx

from molbhav.sie import client as c


def test_live_resident_answer_is_cached_and_short(monkeypatch):
    calls = []

    class R:
        status_code = 200

        def json(self):
            return {"loaded": True}

    def get(url, timeout):
        calls.append(timeout)
        return R()

    monkeypatch.undo()
    monkeypatch.setattr(c.sl, "live_mode", lambda: True)
    monkeypatch.setattr(httpx, "get", get)
    c._resident_seen.clear()
    assert c.is_resident("m") and c.is_resident("m") and c.is_resident("m")
    assert calls == [1]  # one 1 s question, then the cached answer


def test_live_timeout_is_not_resident_and_not_cached(monkeypatch):
    def get(url, timeout):
        raise httpx.ReadTimeout("slow")

    monkeypatch.undo()
    monkeypatch.setattr(c.sl, "live_mode", lambda: True)
    monkeypatch.setattr(httpx, "get", get)
    c._resident_seen.clear()
    assert not c.is_resident("m") and "m" not in c._resident_seen
