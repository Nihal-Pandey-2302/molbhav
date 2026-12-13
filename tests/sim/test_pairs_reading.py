from molbhav.world.pairs_reading import boot_diff, pct, stats


def test_percentile_is_the_drivers_method():
    v = [1, 2, 3, 4, 5, 6, 7, 8, 9, 10]
    assert pct(v, 0.5) == 6 and pct(v, 0.95) == 10 and stats([])["p50"] is None


def test_cluster_bootstrap_resamples_sessions():
    a = [[5.0 + i * 0.1 for i in range(8)] for _ in range(5)]
    b = [[8.0 + i * 0.1 for i in range(8)] for _ in range(5)]
    d = boot_diff(a, b, 0.5)
    assert 2.5 < d["diff"] < 3.5 and d["lo"] > 2 and d["hi"] < 4
    assert boot_diff([[1.0]], [[2.0]], 0.5)["diff"] is None
