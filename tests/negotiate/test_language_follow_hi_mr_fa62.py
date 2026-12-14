"""FA62 (J10): a Hindi thread is not flipped to Marathi by a short Devanagari message with no Marathi word in it."""
from types import SimpleNamespace

from molbhav.contracts import InboundMessage
from molbhav.negotiate.engine import _follow_language


def _th(lang):
    return SimpleNamespace(lang=lang)


def _m(text, lang):
    return InboundMessage("m", "t", "S", "t", "text", raw_text=text, text=text, lang=lang)


def test_hindi_thread_stays_hindi_when_the_message_has_no_marathi_word():
    th = _th("hi")
    _follow_language(th, _m("55000 प्रति टन, कल तक डिलीवरी", "mr"), True)
    assert th.lang == "hi"


def test_a_marathi_word_switches_a_hindi_thread():
    th = _th("hi")
    _follow_language(th, _m("भाडे किती लागेल", "mr"), True)
    assert th.lang == "mr"


def test_marathi_thread_stays_unless_a_hindi_word_shows():
    th = _th("mr")
    _follow_language(th, _m("55000 प्रति टन", "hi"), True)
    assert th.lang == "mr"
    _follow_language(th, _m("भाड़ा शामिल नहीं है", "hi"), True)
    assert th.lang == "hi"
