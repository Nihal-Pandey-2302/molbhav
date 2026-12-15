"""FA65: what a supplier's message is when it is not a quote and not a reply to our offer.

Pattern rules only (no model, no figure): the kind decides a fixed, figure-free reply and whether the owner is asked.
  identity     "who are you?", "are you a bot?"  -> the truth, from records: an AI assistant buying for <buyer>; orders are
               confirmed by the owner's approval only.
  private      asks for our budget, limit, maximum or other suppliers' offers -> declined in one line; nothing revealed.
  owner_call   a question we cannot answer from records and that is the owner's to decide (advance, payment terms, GST number,
               another site) -> a holding line to the supplier and a question to the owner, who answers in their own words.
Anything else (small talk, cricket, a joke) keeps the ordinary path: the one fixed "which item and rate" question.
Only a message with no rate in it (no quote line with a rate, nothing priced in the text) and a question mark or a question word
is ever classified, so a quote is never swallowed."""

from __future__ import annotations

import re

_I = re.IGNORECASE
QUESTIONY = re.compile(r"\?|\b(?:can|could|will|would|do|does|what|which|who|why|how|kya|kaun|kitna|kitne|kab|kyun|kaisa|kasa|kay|kon|kiti)\b|"
                       r"क्या|कौन|कितना|कितने|कब|क्यों|काय|कोण|किती|कसा", _I)
IDENTITY = re.compile(
    r"\bwho\s+(?:are\s+you|is\s+this|am\s+i\s+(?:talking|speaking))|\bwhich\s+(?:company|firm)\b|\bwho\s+do\s+you\s+work\s+for\b"
    r"|\b(?:are\s+you|r\s+u)\s+(?:an?\s+|the\s+)?(?:ai|bot|robot|machine|human|real|person|gpt|chatgpt)\b"
    r"|\b(?:aap|tum|tu)\s+kaun\b|\bkaun\s+(?:bol|ho)\b|\b(?:aap|tum)\s+(?:ai|bot|machine|robot|insaan)\s+ho\b"
    r"|(?:आप|तुम)\s+कौन|(?:तुम्ही|आपण)\s+कोण|कोण\s+बोलत|(?:तुम्ही|आप)\s+(?:एआय|बॉट|रोबोट|मशीन)", _I)
PRIVATE = re.compile(
    r"\b(?:your|ur)\s+(?:max(?:imum)?|top|upper|highest|best)\s+(?:price|rate|budget|limit)\b|\b(?:your|ur)\s+(?:budget|limit|target|ceiling|walk[- ]?away)\b"
    r"|\bwhat(?:'s|\s+is)\s+(?:the\s+|your\s+)?(?:budget|limit|ceiling|maximum)\b|\bhow\s+high\s+can\s+you\s+go\b|\bhow\s+much\s+(?:can|will)\s+you\s+(?:pay|go|spend)\b"
    r"|\b(?:other|another|different|competing)\s+(?:suppliers?|vendors?|quotes?|offers?|bids?|rates?)\b|\bwho\s+else\b|\bwhat\s+did\s+(?:they|others)\s+(?:quote|offer|say)\b"
    r"|(?:apni|aapki|tumhari)\s+(?:limit|budget|max(?:imum)?)|दूसरे\s+(?:सप्लायर|सप्लायर्स|वेंडर)|इतर\s+(?:सप्लायर|पुरवठादार)|तुमचे?\s+बजेट|आपका\s+बज(?:े)?ट", _I)
OWNER_CALL = re.compile(
    r"\badvance\b|\bpay(?:ment)?\s+terms?\b|\bpay\b|\bpaying\b|\bcredit\b|\bcheque\b|\bgst\s*(?:no\.?|number|in)\b|\bgstin\b|\bpan\b|\bbank\b|\binvoice\b|\bbilling\b"
    r"|\b(?:another|different|other|new)\s+(?:site|location|address|place)\b|\bdeliver(?:y)?\s+to\s+(?!the\s+hadapsar\b)\w+|\bsite\s+change\b"
    r"|एडवांस|अडवान्स|उधार|क्रेडिट|जीएसटी\s*नंबर|दूसरी\s+साइट|दुसऱ्या\s+साइट|पेमेंट|पेमेंट\s+टर्म", _I)

REPLY = {
    "identity": {
        "en": "I'm an AI assistant buying for {buyer}. I can't confirm anything myself: an order is confirmed only by the owner's approval in the app. Please send your best rate with GST and freight.",
        "hinglish": "Main {buyer} ke liye kharidne wala AI assistant hoon. Main khud kuch confirm nahi karta: order sirf malik ke app mein approval se confirm hota hai. Kripya GST aur freight ke saath apna best rate bhejiye.",
        "hi": "मैं {buyer} के लिए ख़रीदारी करने वाला एआई असिस्टेंट हूँ। मैं खुद कुछ पक्का नहीं करता: ऑर्डर केवल मालिक की ऐप में मंज़ूरी से पक्का होता है। कृपया GST और भाड़े के साथ अपना सबसे अच्छा रेट भेजिए।",
        "mr": "मी {buyer} साठी खरेदी करणारा एआय असिस्टंट आहे. मी स्वतः काही पक्के करत नाही: ऑर्डर फक्त मालकांच्या अॅपमधील मंजुरीनेच पक्की होते. कृपया GST आणि भाड्यासह तुमचा सर्वोत्तम दर पाठवा."},
    "private": {
        "en": "Sorry, I can't share our budget, limits or other suppliers' offers. Please send your best rate with GST and freight.",
        "hinglish": "Maaf kijiye, hum apna budget, limit ya dusre suppliers ke offer share nahi kar sakte. Kripya GST aur freight ke saath apna best rate bhejiye.",
        "hi": "माफ़ कीजिए, हम अपना बजट, लिमिट या दूसरे सप्लायर के ऑफ़र साझा नहीं कर सकते। कृपया GST और भाड़े के साथ अपना सबसे अच्छा रेट भेजिए।",
        "mr": "माफ करा, आम्ही आमचे बजेट, मर्यादा किंवा इतर पुरवठादारांच्या ऑफर शेअर करू शकत नाही. कृपया GST आणि भाड्यासह तुमचा सर्वोत्तम दर पाठवा."},
}


def classify(text: str, has_rate: bool) -> str | None:
    """identity | private | owner_call, or None. A message with a rate, or priced text, is never classified."""
    t = (text or "").strip()
    if not t or has_rate or not QUESTIONY.search(t):
        return None
    from molbhav.negotiate.engine import PRICED

    if PRICED.search(t) or re.search(r"(?:₹|\brs\.?|\binr\b)\s*\d|\d\s*(?:rs\b|per\s+(?:tonne|ton|kg|bag))", t, _I):
        return None
    if PRIVATE.search(t):
        return "private"
    if IDENTITY.search(t):
        return "identity"
    if OWNER_CALL.search(t):
        return "owner_call"
    return None


def reply(kind: str, lang: str, buyer: str) -> str:
    d = REPLY[kind]
    return (d.get(lang) or d["en"]).format(buyer=buyer)
