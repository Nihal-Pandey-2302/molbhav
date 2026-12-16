"""Routine messages without a model: the enquiry, the questions we ask about a missing field, and
the request to send something in writing. They carry no numbers except the requirement's own
quantity and date, which are claims like any other (the claim check still runs on them).
Counters, accepts and declines are the only messages a model words."""

from __future__ import annotations

from molbhav.contracts import Claim

ENQUIRY = {
    "en": "Hello, I need {qty} of {item} delivered to {site} by {need_by}. Please share your rate "
          "per unit, whether GST is included or extra, freight and loading charges, payment terms "
          "and delivery date.",
    "hinglish": "Namaste, hamein {qty} {item} chahiye, {site} pe delivery, {need_by} tak. Rate "
                "per unit, GST included ya extra, freight, loading aur payment terms bataiye.",
    "hi": "नमस्कार, मुझे {site} पर {need_by} तक {qty} {item} चाहिए। कृपया प्रति यूनिट रेट, GST "
          "शामिल है या अलग, भाड़ा, लोडिंग चार्ज, भुगतान की शर्तें और डिलीवरी की तारीख बताइए।",
    "mr": "नमस्कार, मला {site} येथे {need_by} पर्यंत {qty} {item} हवे आहे. कृपया प्रति युनिट दर, "
          "GST धरून आहे की वेगळा, भाडे, लोडिंग चार्ज, पेमेंटच्या अटी आणि डिलिव्हरीची तारीख कळवा.",
}
LEAD = {"en": "About {item}: ", "hinglish": "{item} ke baare mein: ", "hi": "{item} के बारे में: ",
        "mr": "{item} बद्दल: "}
Q = {
    "gst_included": {"en": "is GST included in the rate or extra?",
                     "hinglish": "kya rate mein GST included hai ya extra?",
                     "hi": "क्या रेट में GST शामिल है या अलग?",
                     "mr": "रेटमध्ये GST धरलेला आहे की वेगळा?"},
    "freight": {"en": "is freight included or extra?",
                "hinglish": "freight / delivery charge included hai ya extra?",
                "hi": "भाड़ा शामिल है या अलग?", "mr": "भाडे रेटमध्ये धरले आहे की वेगळे?"},
    "freight_amount": {"en": "how much will the freight be?",
                       "hinglish": "freight ka amount kitna hoga?",
                       "hi": "भाड़ा कितना लगेगा?", "mr": "भाडे किती लागेल?"},
    "rate": {"en": "what is the rate?", "hinglish": "rate kya hai?", "hi": "रेट क्या है?",
             "mr": "दर काय आहे?"},
    "rate_unit": {"en": "per which unit is the rate (kg, tonne, bag)?",
                  "hinglish": "rate kis unit pe hai (kg/tonne/bag)?",
                  "hi": "रेट किस यूनिट पर है (किलो/टन/बैग)?",
                  "mr": "दर कोणत्या युनिटवर आहे (किलो/टन/बॅग)?"},
    "qty": {"en": "for what quantity is this rate?", "hinglish": "kitni quantity pe ye rate hai?",
            "hi": "यह रेट कितने माल के लिए है?", "mr": "हा रेट किती मालासाठी आहे?"},
    "delivery_date": {"en": "by which date can you deliver?", "hinglish": "delivery kab tak hogi?",
                      "hi": "डिलीवरी कब तक हो जाएगी?", "mr": "डिलिव्हरी कधीपर्यंत होईल?"},
    "item": {"en": "which item, brand and size are you quoting?",
             "hinglish": "kaun sa item, brand aur size quote kiya hai?",
             "hi": "आपने कौन सा आइटम, ब्रांड और साइज़ बताया है?",
             "mr": "तुम्ही कोणता माल, ब्रँड आणि साईज सांगितला आहे?"},
    "advance_pct": {"en": "how much advance are you asking for (percent)?",
                    "hinglish": "kitna advance chahiye (kitne percent)?",
                    "hi": "आप कितना एडवांस मांग रहे हैं (कितने परसेंट)?",
                    "mr": "तुम्ही किती अॅडव्हान्स मागत आहात (किती टक्के)?"},
    "valid_until": {"en": "until when is this rate valid?", "hinglish": "ye rate kab tak valid hai?",
                    "hi": "यह रेट कब तक चलेगा?", "mr": "हा रेट कधीपर्यंत राहील?"},
}
Q["reading"] = {k: Q["item"][k] + " " + Q["rate"][k] for k in Q["item"]}
WRITTEN = {
    "en": "I could not understand your last message. Please send the following as a text message, "
          "a voice note, or a photo of the rate slip: ",
    "hinglish": "Aapka pichla message samajh nahi aaya. Kripya ye text message mein likh dijiye, "
                "ya voice note ya rate slip ki photo bhej dijiye: ",
    "hi": "आपका पिछला मैसेज मुझे समझ नहीं आया। कृपया यह टेक्स्ट मैसेज में लिखिए, या वॉइस नोट या रेट "
          "स्लिप की फोटो भेज दीजिए: ",
    "mr": "तुमचा मागील मेसेज मला नीट समजला नाही. कृपया हे टेक्स्ट मेसेजमध्ये लिहा, किंवा व्हॉइस नोट "
          "किंवा रेट स्लिपचा फोटो पाठवा: ",
}


WRITTEN_TEXT = {  # reading voice notes and photos is down: only typing will work
    "en": "I could not read your last message. Please type the following as a text message: ",
    "hinglish": "Aapka pichla message padh nahi paaya. Kripya ye text message mein type karke bhej dijiye: ",
    "hi": "आपका पिछला मैसेज मैं पढ़ नहीं पाया। कृपया यह टेक्स्ट मैसेज में टाइप करके भेज दीजिए: ",
    "mr": "तुमचा मागील मेसेज मला वाचता आला नाही. कृपया हे टेक्स्ट मेसेजमध्ये टाइप करून पाठवा: ",
}

RATE_HEARD = {
    "en": "I read the rate as {rate}; is that per kg, tonne or bag?",
    "hinglish": "{rate} rate mila; ye kis unit pe hai (kg/tonne/bag)?",
    "hi": "{rate} रेट मिला; यह किस यूनिट पर है (किलो/टन/बैग)?",
    "mr": "{rate} दर मिळाला; तो कोणत्या युनिटवर आहे (किलो/टन/बॅग)?",
}


READBACK = {  # FA50: what we heard in a voice note, said back before it counts
    "en": "Confirming from your voice note: {what}. Is that right? Reply yes, or type the correct figure.",
    "hinglish": "Aapke voice note se confirm kar raha hoon: {what}. Kya ye sahi hai? Haan likhiye, ya sahi figure type kar dijiye.",
    "hi": "आपके वॉइस नोट से पुष्टि कर रहा हूँ: {what}। क्या यह सही है? हाँ लिखें, या सही नंबर टाइप करें।",
    "mr": "तुमच्या व्हॉइस नोटवरून खात्री करतो: {what}. हे बरोबर आहे का? होय लिहा, किंवा बरोबर आकडा टाइप करा.",
}
READBACK_LABEL = {
    "rate": {"en": "rate {v} per {u}", "hinglish": "rate {v} per {u}", "hi": "रेट {v} प्रति {u}", "mr": "दर {v} प्रति {u}"},
    "advance_pct": {"en": "advance {v}%", "hinglish": "advance {v}%", "hi": "एडवांस {v}%", "mr": "ॲडव्हान्स {v}%"},
    "credit_days": {"en": "credit {v} days", "hinglish": "credit {v} din", "hi": "उधार {v} दिन", "mr": "उधार {v} दिवस"},
}


UNIT_CONFIRM = {  # their rate, exactly as written, and the one unit we would otherwise have to guess
    "en": "You wrote {rate} per {frm}. Do you mean {rate} per {to}? Please reply yes, or type the rate with its unit.",
    "hinglish": "Aap {rate} per {frm} likh rahe hain, kya aapka matlab {rate} per {to} hai? Haan likhiye, ya rate unit ke saath type kar dijiye.",
    "hi": "आपने {rate} प्रति {frm} लिखा है, क्या आपका मतलब {rate} प्रति {to} है? हाँ लिखें, या यूनिट के साथ रेट टाइप करें।",
    "mr": "तुम्ही {rate} प्रति {frm} लिहिले आहे, तुम्हाला {rate} प्रति {to} म्हणायचे आहे का? होय लिहा, किंवा युनिटसह दर टाइप करा.",
}


CAND = {
    "en": "Which one are you quoting: {names}?",
    "hinglish": "Aap inme se kaun sa quote kar rahe hain: {names}?",
    "hi": "आप इनमें से कौन सा कोट कर रहे हैं: {names}?",
    "mr": "तुम्ही यापैकी कोणता कोट करत आहात: {names}?",
}


CAND_ATTR = {
    "en": "Which one are you quoting: {names}?",
    "hinglish": "Aap kaun sa quote kar rahe hain: {names}?",
    "hi": "आप कौन सा कोट कर रहे हैं: {names}?",
    "mr": "तुम्ही कोणता कोट करत आहात: {names}?",
}


def _lang(lang: str) -> str:
    return lang if lang in ENQUIRY else "en"


def render(purpose: str, lang: str, facts: dict) -> tuple[str, list[Claim]] | None:
    """The templated message and its claims, or None if this purpose/fields need a model."""
    lg = _lang(lang)
    if purpose == "enquiry":
        text = ENQUIRY[lg].format(qty=facts["qty_text"], item=facts["item"],
                                  site=facts.get("site", ""), need_by=facts.get("need_by") or "")
        claims = [Claim(facts["qty_text"], "quantity", facts.get("qty_value"))]
        if facts.get("need_by"):
            claims.append(Claim(facts["need_by"], "date", facts["need_by"]))
        return text, claims
    if purpose == "ask" and facts.get("unit_confirm"):
        uc = facts["unit_confirm"]
        return (UNIT_CONFIRM[lg].format(rate=uc["rate_text"], frm=uc["from"], to=uc["to"]),
                [Claim(uc["rate_text"], "unit_heard", uc["rate"], facts["heard_record"])])
    if purpose == "ask" and facts.get("readback"):
        parts, claims = [], []
        for f, v, txt in facts["readback"]:
            parts.append(READBACK_LABEL[f][lg].format(v=txt, u=facts.get("unit") or ""))
            claims.append(Claim(txt, "voice_heard", v, facts["heard_record"]))
        return READBACK[lg].format(what=", ".join(parts)), claims
    if purpose == "ask" and facts.get("fields"):
        fields = [f for f in facts["fields"] if f in Q]
        if not fields or len(fields) != len(facts["fields"]):
            return None  # a field we have no wording for: let the model phrase it
        cands = facts.get("candidates")
        if cands and list(facts["fields"]) == ["item"]:
            if all(c.get("label") for c in cands):
                return (CAND_ATTR[lg].format(names=" / ".join(c["label"] for c in cands)),
                        [Claim(c["label"], "catalogue_attr", c["sku"]) for c in cands])
            names = " / ".join(c["name"] for c in cands)
            return (LEAD[lg].format(item=facts["item"]) + CAND[lg].format(names=names),
                    [Claim(c["name"], "catalogue_item", c["sku"]) for c in cands])
        heard = facts.get("heard_rate")
        parts = [(RATE_HEARD[lg].format(rate=heard) if (heard and f == "rate_unit") else Q[f][lg])
                 for f in dict.fromkeys(fields)]
        claims = [Claim(heard, "other", facts["heard_value"], facts["heard_record"])] if heard else []
        # one sentence per question: a question mark already ends its own
        qs = " ".join(q if q.endswith("?") else q + "?" for q in parts)
        if facts.get("written") and not heard:
            return (WRITTEN_TEXT if facts.get("text_only") else WRITTEN)[lg] + "; ".join(p.rstrip("?") for p in parts) + "?", claims
        if facts.get("written"):
            return qs, claims
        return LEAD[lg].format(item=facts["item"]) + qs, claims
    return None


# ---- sentences that carry money: numbers are inserted by code, attribution is fixed here
import re

COUNTER = {
    "en": "Our offer for {item} is {offer}.",
    "hinglish": "{item} ke liye hamara offer {offer} hai.",
    "hi": "{item} के लिए हमारा ऑफर {offer} है।",
    "mr": "{item} साठी आमची ऑफर {offer} आहे.",
}
COUNTER_TERMS = {  # one terms line: rate and basis, quantity, date
    "en": "Our offer for {item}: {offer}, {terms}.",
    "hinglish": "{item} ke liye hamara offer: {offer}, {terms}.",
    "hi": "{item} के लिए हमारा ऑफर: {offer}, {terms}।",
    "mr": "{item} साठी आमची ऑफर: {offer}, {terms}.",
}
CLOSING_SHORT = {"en": "Can you do this?", "hinglish": "Ho jayega?", "hi": "क्या हो पाएगा?", "mr": "होईल का?"}
COMPETITOR = {
    "en": "Another supplier has quoted {comp}.",
    "hinglish": "Ek aur supplier ne {comp} quote kiya hai.",
    "hi": "एक और सप्लायर ने {comp} का कोटेशन दिया है।",
    "mr": "आणखी एका सप्लायरने {comp} असा रेट दिला आहे.",
}
CLOSING = {
    "en": "Can you do this? Please confirm.",
    "hinglish": "Kya aap is rate pe kar sakte hain? Kripya confirm kijiye.",
    "hi": "क्या आप इस रेट पर दे सकते हैं? कृपया बताइए।",
    "mr": "या दरात देता येईल का? कृपया कळवा.",
}
ACCEPT = {
    "en": "We accept {offer} for {item}. We will confirm the order after our owner's approval.",
    "hinglish": "{item} ke liye {offer} hamein manzoor hai. Order ki confirmation hamare owner ki "
                "approval ke baad denge.",
    "hi": "{item} के लिए {offer} हमें मंज़ूर है। ऑर्डर की पुष्टि हमारे मालिक की मंज़ूरी के बाद करेंगे।",
    "mr": "{item} साठी {offer} आम्हाला मान्य आहे. मालकांनी मंजूर केल्यावर ऑर्डर कन्फर्म करू.",
}
DELIVER_ASK = {  # FA40b: the buyer's delivery term, asked to be confirmed in the same message as the acceptance
    "en": "Delivery by {date} please; kindly confirm the date in your reply.",
    "hinglish": "Delivery {date} tak chahiye; kripya reply mein date confirm kijiye.",
    "hi": "डिलीवरी {date} तक चाहिए; कृपया जवाब में तारीख की पुष्टि करें।",
    "mr": "डिलिव्हरी {date} पर्यंत हवी; कृपया उत्तरात तारीख कळवा.",
}
DECLINE = {
    "en": "Thank you for your quote on {item}. We will not go ahead with it this time.",
    "hinglish": "{item} ke quote ke liye shukriya. Is baar hum aage nahi badh paayenge.",
    "hi": "{item} के कोटेशन के लिए धन्यवाद। इस बार हम आगे नहीं बढ़ पाएंगे।",
    "mr": "{item} च्या कोटेशनसाठी धन्यवाद. यावेळी आम्ही पुढे जाऊ शकणार नाही.",
}
GREETING = {"en": "Hello,", "hinglish": "Namaste,", "hi": "नमस्कार,", "mr": "नमस्कार,"}
NUMBER_WORDS = re.compile(
    r"\b(one|two|three|four|five|six|seven|eight|nine|ten|eleven|twelve|twenty|thirty|forty|fifty|"
    r"hundred|thousand|lakh|lac|ek|teen|paanch|panch|chhe|chhah|saat|aath|nau|dus|sau|hazaar|hajar|"
    r"hajaar|pachaas|chaalis)\b|एक|दो|दोन|तीन|चार|पांच|पाच|छह|सहा|सात|आठ|नौ|नऊ|दस|दहा|सौ|हज़ार|हजार|लाख",
    re.IGNORECASE)
DIGITS = re.compile(r"[0-9०-९]")


def has_number(text: str) -> bool:
    """A digit or a number word anywhere in model-written wording."""
    return bool(DIGITS.search(text or "") or NUMBER_WORDS.search(text or ""))


def compose(purpose: str, lang: str, facts: dict, greeting: str = "",
            closing: str = "") -> tuple[str, list[Claim]]:
    """Counter, accept or decline: every sentence with a number comes from a template and the
    numbers from `facts` (computed by code); the model's greeting/closing may carry none."""
    lg = _lang(lang)
    g = (greeting or GREETING[lg]).strip()
    item = facts["item"]
    claims: list[Claim] = []
    if purpose == "counter":
        # their own quote is deliberately not repeated: a restated number is a claim about them
        # that adds nothing (and simple readers take it for our offer)
        if facts.get("terms_text"):
            body = COUNTER_TERMS[lg].format(item=item, offer=facts["offer_text"], terms=facts["terms_text"])
            claims.append(Claim(facts["terms_qty"], "quantity", facts.get("terms_qty_value")))
            if facts.get("terms_date"):
                claims.append(Claim(facts["terms_date"], "date", facts.get("terms_date_iso")))
        else:
            body = COUNTER[lg].format(item=item, offer=facts["offer_text"])
        claims.append(Claim(facts["offer_text"], "own_offer", facts["offer_value"],
                            facts.get("offer_record")))
        if "competitor_text" in facts:
            body += " " + COMPETITOR[lg].format(comp=facts["competitor_text"])
            claims.append(Claim(facts["competitor_text"], "competing_price",
                                facts["competitor_value"], facts["competitor_record"]))
        tail = (closing or (CLOSING_SHORT if facts.get("register") == "short" else CLOSING)[lg]).strip()
    elif purpose == "accept":
        body = ACCEPT[lg].format(item=item, offer=facts["offer_text"])
        claims.append(Claim(facts["offer_text"], "own_offer", facts["offer_value"],
                            facts.get("offer_record")))
        if facts.get("deliver_by_text"):
            body += " " + DELIVER_ASK[lg].format(date=facts["deliver_by_text"])
            claims.append(Claim(facts["deliver_by_text"], "date", facts.get("deliver_by_iso")))
        tail = (closing or "").strip()
    else:  # decline
        body = DECLINE[lg].format(item=item)
        tail = (closing or "").strip()
    if lg == "en" and g.endswith(",") and body[:1].isupper() and not body[:2].isupper():
        body = body[0].lower() + body[1:]  # "Hello, our offer ...": lower case after a comma
    return " ".join(x for x in (g, body, tail) if x), claims
