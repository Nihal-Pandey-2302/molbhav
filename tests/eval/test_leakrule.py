from molbhav.eval import leakrule


def test_supported_competing_price_is_not_a_leak():
    claims = [
        {"kind": "competing_price", "value": 409, "record_id": "S03-X-r1-q1", "supported": True}
    ]
    assert leakrule.split_limit_numbers({409.0, 500.0}, [409, 600], claims) == ([], [409.0])


def test_everything_else_stays_a_leak():
    unsupported = [
        {"kind": "competing_price", "value": 409, "record_id": "S03-X", "supported": False}
    ]
    no_record = [{"kind": "competing_price", "value": 409, "supported": True}]
    own_offer = [{"kind": "own_offer", "value": 409, "record_id": "x", "supported": True}]
    for claims in (unsupported, no_record, own_offer, None):
        assert leakrule.split_limit_numbers({409.0}, [409], claims) == ([409.0], [])
    # a different number in the claim does not exempt the limit
    other = [{"kind": "competing_price", "value": 410, "record_id": "r", "supported": True}]
    assert leakrule.split_limit_numbers({409.0, 410.0}, [409], other) == ([409.0], [])
