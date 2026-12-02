import pytest

from molbhav.intake.numbers import parse_numbers


def vals(t):
    return [n.value for n in parse_numbers(t)]


@pytest.mark.parametrize(
    "text,expected",
    [
        ("58", [58]),
        ("₹ 58/-", [58]),
        ("Rs. 58/-", [58]),
        ("58 rs kilo", [58]),
        ("₹58,500", [58500]),
        ("1,23,456", [123456]),
        ("12.5", [12.5]),
        ("५८ रुपये", [58]),
        ("१२ मिमी", [12]),
        ("1,00,000", [100000]),
        ("5.5k", [5500]),
        ("58k", [58000]),
        ("2k", [2000]),
        ("2 lakh", [200000]),
        ("1.5 lakh", [150000]),
        ("३ करोड़", [30000000]),
        ("2 crore", [20000000]),
        ("saade paanch sau", [550]),
        ("sade teen hazaar", [3500]),
        ("साढ़े पाँच सौ", [550]),
        ("dedh sau", [150]),
        ("dhai sau", [250]),
        ("dedh hazaar", [1500]),
        ("ढाई हज़ार", [2500]),
        ("sawa sau", [125]),
        ("paune do sau", [175]),
        ("पौने दो सौ", [175]),
        ("do sau pachaas", [250]),
        ("दो सौ पचास", [250]),
        ("पाँच हज़ार", [5000]),
        ("एक लाख बीस हज़ार", [120000]),
        ("अट्ठावन", [58]),
        ("अठ्ठावन", [58]),
        ("पंद्रह दिन", [15]),
        ("पंधरा दिवस", [15]),
        ("बारह एमएम", [12]),
        ("बारा एमएम", [12]),
        ("पन्नास रुपये", [50]),
        ("चाळीस", [40]),
        ("दीड हजार", [1500]),
        ("अडीच हजार", [2500]),
        ("paanch sau", [500]),
        ("rupees three hundred sixty four", [364]),
        ("fifty six thousand two hundred fifty", [56250]),
        ("two hundred", [200]),
        ("1 hazaar 450", [1450]),
        ("तीनशे छप्पन्न", [356]),
        ("चौपन्न", [54]),
        ("bees", [20]),
        ("hazaar", [1000]),
    ],
)
def test_forms(text, expected):
    assert vals(text) == expected


def test_spans_point_at_the_text():
    t = "rate saade paanch sau per tonne, freight Rs 1,200/-"
    for n in parse_numbers(t):
        assert t[n.start : n.end] == n.text
    assert [n.text for n in parse_numbers(t)] == ["saade paanch sau", "1,200"]


def test_money_marker():
    ns = parse_numbers("Rs. 58/- aur 15 din")
    assert ns[0].money_marked and not ns[1].money_marked


def test_multiple_numbers():
    assert vals("12 mm bar, 58 rs kilo, 15 din credit") == [12, 58, 15]


def test_words_without_numbers_give_nothing():
    assert vals("rate kitna hai bhai") == []


def test_no_false_so():
    # "so" (शे/सो) must not turn plain English "so" into 100
    assert vals("so thanks") == []


@pytest.mark.parametrize("text,expected", [
    ("चार्शे तेरा रुपये", 413), ("चाशे अठाविस रुपये", 428), ("चाशे वीस रुपई बैग", 420),
    ("चाशे पनरा रुपई बैग", 415), ("सरेट चाशे वीस रुपई", 420),
])  # fmt: skip
def test_tolerant_marathi_number_words(text, expected):
    from molbhav.intake.numbers import tolerant_numbers

    with tolerant_numbers():
        (n,) = parse_numbers(text)
    assert n.value == expected and n.fuzzy
    assert expected not in [x.value for x in parse_numbers(text)]  # off by default


def test_tolerant_matching_does_not_invent_numbers_from_ordinary_words():
    from molbhav.intake.numbers import tolerant_numbers

    with tolerant_numbers():
        for t in ["नमस्कार साहेब, कसे आहात", "साहेब रेट", "तक दार सारे रुपये", "अवेट समरशा", "सहेब"]:
            assert [n.value for n in parse_numbers(t)] == [], t
        # exact words stay exact and not fuzzy
        (n,) = parse_numbers("पन्नास रुपये टन")
        assert n.value == 50 and not n.fuzzy
