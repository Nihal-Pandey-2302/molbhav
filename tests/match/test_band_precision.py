from molbhav.match.band_precision import score_asks


def test_precision_per_kind_and_overall():
    r = score_asks([{"kind": "digit_swap", "warranted": True}, {"kind": "digit_swap", "warranted": False},
                    {"kind": "out_of_band", "warranted": True}])
    assert r["digit_swap"]["k"] == 1 and r["digit_swap"]["n"] == 2 and r["digit_swap"]["p"] == 0.5
    assert r["all"]["k"] == 2 and r["all"]["n"] == 3
    assert score_asks([])["all"]["p"] is None
