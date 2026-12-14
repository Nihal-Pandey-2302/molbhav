from molbhav.eval import g3, h2


def test_retired_scenarios_are_never_selected(monkeypatch):
    monkeypatch.delenv("MOLBHAV_CAST", raising=False)
    ids = [i for i in g3.holdout_ids(h2.ROOT / "bench" / "holdout2") if i not in h2.RETIRED]
    assert len(g3.holdout_ids(h2.ROOT / "bench" / "holdout2")) - len(ids) == len(h2.RETIRED) == 2
    assert not set(ids) & set(h2.RETIRED)
    assert len(ids) == 28
