from typing import ClassVar

from molbhav.contracts import InboundMessage, QuoteLine
from molbhav.negotiate.grounded_intake import GroundedIntake


class _Sie:
    def read(self, m):
        return m

    def extract(self, m):
        return []


class _Frontier:
    intents: ClassVar[dict] = {}
    tokens_in = tokens_out = 0

    def extract_text(self, m, text, images=None):
        return [QuoteLine("q1", m.supplier_id, "TMT 12 mm", rate=56500)]


def test_dropped_unit_and_freight_are_restored_from_the_rules_reader():
    from molbhav.world.loaders import load_catalogue

    gi = GroundedIntake(_Sie(), _Frontier())
    gi.fill_missing = {i.sku: i for i in load_catalogue()}
    m = InboundMessage("m1", "t", "S01", "2026-12-13T10:00:00", "text", raw_text="TMT 12mm 56500 per tonne freight included GST extra",
                       text="TMT 12mm 56500 per tonne freight included GST extra", read_by="as_is")
    ln = gi.extract(m)[0]
    got = gi.report["m1"]["filled_by_rules"]
    assert (ln.rate_unit, ln.freight, ln.gst_included) == ("tonne", "included", False)
    assert {f["field"] for f in got} == {"rate_unit", "freight", "gst_included"}


def test_a_value_the_frontier_has_is_never_overwritten():
    from molbhav.world.loaders import load_catalogue

    class F(_Frontier):
        def extract_text(self, m, text, images=None):
            return [QuoteLine("q1", m.supplier_id, "TMT", rate=56500, freight="extra_fixed", rate_unit="tonne")]

    gi = GroundedIntake(_Sie(), F())
    gi.fill_missing = {i.sku: i for i in load_catalogue()}
    t = "TMT 12mm 56500 per tonne freight included GST extra"
    m = InboundMessage("m2", "t", "S01", "2026-12-13T10:00:00", "text", raw_text=t, text=t, read_by="as_is")
    assert gi.extract(m)[0].freight == "extra_fixed"
