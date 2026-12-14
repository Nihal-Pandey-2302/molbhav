"""FH48 J10: "भाड़ा शामिल" is included, "भाड़ा शामिल नहीं है, वो 1500 अलग लगेगा" is not; a complete Hindi quote keeps its freight."""
from molbhav.contracts import QuoteLine
from molbhav.negotiate.grounded_intake import ground


def L(**k):
    return QuoteLine("q", "s", "x", sku="TMT-12-FE500D", rate=55000.0, rate_unit="tonne", gst_included=False, **k)


def test_freight_included_in_hindi_is_kept():
    ln = L(freight="included")
    assert "freight" not in ground(ln, "ठीक है 55000 प्रति टन, जीएसटी अलग, भाड़ा शामिल, कल तक डिलीवरी") and ln.freight == "included"


def test_freight_not_included_with_an_amount_keeps_the_amount_and_refuses_included():
    t = "12 mm 55000 प्रति टन, जीएसटी अलग, भाड़ा शामिल नहीं है, वो 1500 अलग लगेगा"
    ln = L(freight="extra_fixed", freight_amount=1500.0)
    ground(ln, t)
    assert ln.freight == "extra_fixed" and ln.freight_amount == 1500.0
    wrong = L(freight="included")
    assert "freight" in ground(wrong, t) and wrong.freight is None
