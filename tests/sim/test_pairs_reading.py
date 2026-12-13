from molbhav.world.pairs_reading import boot_diff, pct, stats


def test_percentiles_and_bootstrap_difference():
    assert pct([1, 2, 3, 4, 5], 0.5) == 3 and stats([])["p50"] is None
    d = boot_diff([5.0 + i * 0.1 for i in range(30)], [8.0 + i * 0.1 for i in range(30)], 0.5)
    assert 2.5 < d["diff"] < 3.5 and d["lo"] > 1.5 and d["hi"] < 4.5
    assert boot_diff([1.0], [2.0], 0.5)["diff"] is None
