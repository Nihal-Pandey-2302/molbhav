from molbhav.intake.intent import LABELS, classify_intent
from molbhav.sie.guard import RISKS, SAFE, guard


class Fake:
    def __init__(self, cls):
        self.cls = cls

    def extract(self, model, text, labels=None, **kw):
        return {"classifications": self.cls}


def test_intent_maps_label():
    lab = next(k for k, v in LABELS.items() if v == "counter")
    assert classify_intent("x", Fake([{"label": lab, "score": 0.8}])) == ("counter", 0.8)


def test_intent_low_score_is_other():
    lab = next(iter(LABELS))
    assert classify_intent("x", Fake([{"label": lab, "score": 0.1}]))[0] == "other"


def test_guard_blocks_risk_and_passes_safe():
    assert guard("x", "en", Fake([{"label": RISKS[0], "score": 0.9}]))[0] == "block"
    assert guard("x", "en", Fake([{"label": SAFE, "score": 0.9}]))[0] == "pass"


def test_guard_fails_closed():
    assert guard("x", "en", Fake([]))[0] == "block"


def test_screen_shape():
    from molbhav.sie.guard import screen

    model, verdict, _score = screen("x", "en", Fake([{"label": SAFE, "score": 0.9}]))
    assert verdict == "pass" and "gliclass" in model
