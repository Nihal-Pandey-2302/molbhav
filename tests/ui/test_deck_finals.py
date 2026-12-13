from molbhav.ui import deck_finals as D


def test_every_number_is_a_slot_until_its_file_exists():
    page, open_slots = D.render({})
    assert page.count('<section class="slide') == 10
    assert set(open_slots) <= set(D.SLOTS) and "holdout_deals" in open_slots
    assert 'class="ph"' in page


def test_slots_fill_from_the_numbers_file_and_evidence_is_quoted_verbatim():
    _page, open_slots = D.render({k: 7 for k in D.SLOTS})
    assert open_slots == [] or set(open_slots) == {"sie_calls"}  # the SIE table reads its own usage file
    assert all(q in D.EVIDENCE.read_text() for _h, q, _s in D._evidence())
    assert len(D._evidence()) == 3
