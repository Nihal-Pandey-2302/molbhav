from molbhav.sie import client


class FakeSDK:
    def __init__(self):
        self.sizes = []

    def encode(self, model, items, **kw):
        self.sizes.append(len(items))
        return [{"dense": [0.0], "request": {"credits_debited": 2}} for _ in items]

    def extract(self, model, items, **kw):
        self.sizes.append(len(items))
        return [{"entities": [], "request": {"credits_debited": 1}} for _ in items]


def make(tmp_path, monkeypatch):
    monkeypatch.setattr(client, "USAGE_PATH", tmp_path / "u.jsonl")
    s = client.Sie.__new__(client.Sie)
    s.url, s.serverless, s.api_key, s.timeout_s = "http://localhost:8080", False, None, 5
    s._c = FakeSDK()
    s._remote = None
    s._served = __import__("threading").local()
    return s


def test_encode_and_extract_are_chunked_and_order_is_kept(tmp_path, monkeypatch):
    s = make(tmp_path, monkeypatch)
    out = s.encode("BAAI/bge-m3", [str(i) for i in range(40)])
    assert s._c.sizes == [16, 16, 8] and len(out) == 40
    s._c.sizes.clear()
    out = s.extract("fastino/gliner2-large-v1", ["a"] * 17, labels=["x"])
    assert s._c.sizes == [16, 1] and len(out) == 17


def test_single_text_is_one_call_and_credits_are_summed(tmp_path, monkeypatch):
    import json

    s = make(tmp_path, monkeypatch)
    s._c.encode = lambda model, item, **kw: {"dense": [0.0], "request": {"credits_debited": 5}}
    s.encode("BAAI/bge-m3", "one")
    s2 = make(tmp_path, monkeypatch)
    s2.encode("BAAI/bge-m3", ["a"] * 20)
    recs = [json.loads(ln) for ln in (tmp_path / "u.jsonl").read_text().splitlines()]
    assert recs[-1]["credits_debited"] == 4 and recs[-1]["items"] == 20  # 2 + 2, one line


def test_local_call_records_lock_wait_and_model_time_separately(tmp_path, monkeypatch):
    import json

    s = make(tmp_path, monkeypatch)
    s.encode("BAAI/bge-m3", "one")
    rec = json.loads((tmp_path / "u.jsonl").read_text().splitlines()[-1])
    assert rec["lock_wait_s"] >= 0 and rec["model_s"] >= 0 and rec["load"] is False
    assert rec["lock_wait_s"] + rec["model_s"] <= rec["latency_s"] + 0.05
