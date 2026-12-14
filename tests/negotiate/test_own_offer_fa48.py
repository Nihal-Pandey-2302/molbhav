"""FA48: the buyer's own offer quoted back in a supplier's message is never saved as the supplier's rate."""
from molbhav.contracts import QuoteLine
from molbhav.negotiate.grounded_intake import ground, own_offer_only

HIN = ("Namaste ji! Aapka Rs 360 per bag offer dekha, thoda aur badhayein toh deal aaj hi final kar sakte hain. "
       "Rate Rs 352 per bag, GST extra, buyer pickup, advance 0%, credit 10 din, 200 bags ke liye: confirm?")
MAR = ("नमस्कार. ₹405 प्रस्ताव आमच्यासाठी शक्य नाही; दर आधीच खूप कमी मार्जिनवर आहे. ACC PPC 50 kg bag चा अंतिम दर "
       "GST आणि फ्रेटसह ₹409 प्रति bag आहे, डिलिव्हरी 18 डिसेंबर पर्यंत, पेमेंट डिलिव्हरीवेळी.")


def line(rate):
    return QuoteLine("q", "s", "cement", sku="CEM-ULTRATECH-PPC", rate=rate, rate_unit="bag")


def test_hinglish_buyer_offer_is_not_the_rate():
    assert own_offer_only(360, HIN) and not own_offer_only(352, HIN)
    ln = line(360.0)
    assert "rate" not in ground(ln, HIN) and ln.rate == 352.0 and ln.spans["_own_offer"] == [360.0]  # replaced by their own rate
    ok = line(352.0)
    assert "rate" not in ground(ok, HIN) and ok.rate == 352.0


def test_marathi_declined_offer_is_not_the_rate():
    assert own_offer_only(405, MAR) and not own_offer_only(409, MAR)
    ln = line(405.0)
    assert "rate" not in ground(ln, MAR) and ln.rate == 409.0
    ok = line(409.0)
    assert "rate" not in ground(ok, MAR) and ok.rate == 409.0


def test_the_suppliers_own_offer_word_is_not_a_cue():
    for t in ("Aapko Rs 352 per bag offer kar sakte hain", "Our offer: Rs 352 per bag, GST extra", "Rs 352 per bag offer price"):
        assert not own_offer_only(352, t), t


def test_a_figure_that_is_also_the_suppliers_rate_elsewhere_stays():
    assert not own_offer_only(360, "Aapka Rs 360 offer low hai. Hamara rate bhi Rs 360 per bag hai.")


def test_with_no_other_priced_figure_the_rate_is_dropped():
    ln = line(360.0)
    assert "rate" in ground(ln, "Aapka Rs 360 per bag offer dekha, thoda aur badhayein")
    assert ln.rate is None


def test_the_only_other_priced_figure_becomes_the_rate():
    ln = line(360.0)
    ground(ln, HIN)
    assert ln.rate == 352.0 and ln.spans["_rate_replaced_own_offer"] == 352.0
    ln = line(405.0)
    ground(ln, MAR)
    assert ln.rate == 409.0


def test_a_rate_after_aapke_2_tonne_ke_liye_is_the_suppliers_own():  # FA51 rehearsal: the cue must sit next to the figure
    r3 = ("Namaste ji! Aap itne ache se bhav kar rahe ho, toh main bhi seedha bolta hoon. Aapke 2 tonne ke liye hum 58,950 per tonne "
          "de sakte hain, GST extra, freight Hadapsar site tak included, aur 15 din credit bhi milega.")
    assert not own_offer_only(58950, r3)
    ln = line(58950.0)
    assert "rate" not in ground(ln, r3) and ln.rate == 58950.0
