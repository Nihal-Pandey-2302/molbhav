from molbhav.sie.day_sheet import build


def test_sheet_reads_the_thresholds_from_the_code():
    from molbhav.sie import preflight as p

    t = build()
    assert f"{p.MIN_DISK_GB} GB" in t and f"${p.MIN_CREDITS_USD:g}" in t and "SIE_SERVERLESS_SUBSTITUTES" in t and "MOLBHAV_HEDGE_S" in t
