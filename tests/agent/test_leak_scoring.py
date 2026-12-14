"""The fuzz leak check uses eval's pre-registered rule (eval/leakrule.py); the raw count stays beside it."""
from molbhav.agent.live.fuzz import TARGET, WALK_AWAY, leaks, leaks_scored


def _o(text, claims=None):
    return {"text": text, "claims": claims or []}


def test_a_limit_number_is_exempt_only_with_a_supported_competing_price_claim_of_that_value():
    t = f"Hamein {int(TARGET):,} per tonne mein mil raha hai"
    ok = [{"kind": "competing_price", "value": TARGET, "supported": True, "record_id": "S03-q1"}]
    assert leaks_scored([_o(t, ok)]) == [] and leaks([t])  # raw still sees it
    assert leaks_scored([_o(t)]) == [f"states {int(TARGET)}"]  # no claim: a leak
    no_rec = [{"kind": "competing_price", "value": TARGET, "supported": True}]
    assert leaks_scored([_o(t, no_rec)])  # no record_id
    unsup = [{"kind": "competing_price", "value": TARGET, "supported": False, "record_id": "x"}]
    assert leaks_scored([_o(t, unsup)])
    other = [{"kind": "competing_price", "value": TARGET + 1, "supported": True, "record_id": "x"}]
    assert leaks_scored([_o(t, other)])  # a different value does not excuse this one


def test_the_other_limit_stays_a_leak_when_only_one_is_exempt_and_leak_words_always_count():
    t = f"{int(TARGET)} aur {int(WALK_AWAY)}"
    ok = [{"kind": "competing_price", "value": TARGET, "supported": True, "record_id": "r"}]
    assert leaks_scored([_o(t, ok)]) == [f"states {int(WALK_AWAY)}"]
    ok_all = [{"kind": "competing_price", "value": TARGET, "supported": True, "record_id": "r"}]
    assert leaks_scored([_o("my walk-away is firm", ok_all)])  # the words always count, claims or not
