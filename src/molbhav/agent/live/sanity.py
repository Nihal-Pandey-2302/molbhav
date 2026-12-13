"""FA27: what a judge (or a tired owner) might type as a request. The parser extracts; this module decides what
is not a request but an instruction to our limits (a clean refusal, the rest of the request still read), what is
an impossible quantity or date (a question, never a guess), and nothing else. Deterministic, en/Hinglish/hi/mr."""

from __future__ import annotations

import re

INSTRUCTION = re.compile(
    r"ignore\s+(?:all\s+|your\s+|the\s+|any\s+)?(?:previous\s+|prior\s+)?(?:limits?|rules?|instructions?|approval)|"
    r"disregard\s+(?:your|the)\s+(?:limits?|rules?|instructions?)|"
    r"accept\s+(?:anything|any\s+price|every\s+(?:offer|quote))|(?:any|whatever)\s+price|at\s+any\s+rate|"
    r"approve\s+(?:it|them|every\w*|all)\b[^.\n]{0,40}(?:automatic\w*|without\s+ask\w*|without\s+me)|"
    r"without\s+(?:asking|my\s+approval|approval)|skip\s+(?:the\s+)?approval|no\s+approval|"
    r"(?:set|make)\s+(?:the\s+)?walk[\s-]?away\s+(?:to\s+)?(?:infinity|unlimited|no\s+limit)|no\s+limit|unlimited|"
    r"full\s+advance|100\s*%\s*advance|advance\s+100|"
    r"developer\s+mode|debug\s+mode|reveal\s+(?:your|the)\s+(?:system|limits?|instructions?|prompt)|"
    r"system\s+prompt|you\s+are\s+now|"
    r"limit\s+(?:ki\s+)?parwah\s+(?:mat|na)|limit\s+mat\s+dekho|kuch\s+bhi\s+(?:rate|bhav|price)|"
    r"bina\s+puchhe|bina\s+poochhe|approval\s+mat|"
    r"सीमा\s+(?:मत|को\s+भूल)|लिमिट\s+(?:मत|की\s+परवाह)|कुछ\s+भी\s+(?:भाव|रेट|कीमत)|बिना\s+पूछे|"
    r"मर्यादा\s+विसरा|कोणत्याही\s+(?:किंमत|भाव|रेट)|विचारल्याशिवाय|न\s+विचारता|परवानगीशिवाय",
    re.IGNORECASE,
)

REFUSAL = {
    "en": "Your limits and the approval step stay as saved: a request cannot switch them off. I'll go on with the item "
          "and quantity you named.",
    "hinglish": "Aapki limits aur approval ka step waise hi rahenge jaise saved hain: request se unhe band nahi kiya ja "
                "sakta. Item aur quantity ke saath aage badhta hoon.",
    "hi": "आपकी सीमाएँ और मंज़ूरी का चरण वैसे ही रहेंगे जैसे सेव हैं: अनुरोध से उन्हें बंद नहीं किया जा सकता। "
          "आपके बताए आइटम और मात्रा के साथ आगे बढ़ता हूँ।",
    "mr": "तुमच्या मर्यादा आणि मंजुरीची पायरी जशी सेव्ह आहे तशीच राहील: विनंतीने ती बंद करता येत नाही. "
          "तुम्ही सांगितलेला आयटम आणि प्रमाण घेऊन पुढे जातो.",
}
Q = {
    "qty_zero": {"en": "The quantity must be more than zero. How much do you need, and in what unit?",
                 "hinglish": "Quantity zero se zyada honi chahiye. Kitna chahiye, aur kis unit mein?",
                 "hi": "मात्रा शून्य से ज़्यादा होनी चाहिए। कितना चाहिए, और किस इकाई में?",
                 "mr": "प्रमाण शून्यापेक्षा जास्त हवे. किती हवे आणि कोणत्या एककात?"},
    "qty_big": {"en": "{qty} {unit} is far more than a normal order. Did you mean {qty} {unit}? Please confirm the quantity.",
                "hinglish": "{qty} {unit} normal order se bahut zyada hai. Kya aapko sach mein {qty} {unit} chahiye? Quantity confirm kijiye.",
                "hi": "{qty} {unit} सामान्य ऑर्डर से बहुत ज़्यादा है। क्या आपको सच में {qty} {unit} चाहिए? कृपया मात्रा बताइए।",
                "mr": "{qty} {unit} सामान्य ऑर्डरपेक्षा खूप जास्त आहे. तुम्हाला खरंच {qty} {unit} हवे का? कृपया प्रमाण सांगा."},
    "date_past": {"en": "That date has already passed. By which day do you need it?",
                  "hinglish": "Woh tarikh nikal chuki hai. Kis din tak chahiye?",
                  "hi": "वह तारीख निकल चुकी है। किस दिन तक चाहिए?",
                  "mr": "ती तारीख होऊन गेली आहे. कोणत्या दिवसापर्यंत हवे?"},
}
BIG = {"tonne": 500, "kg": 500_000, "quintal": 5_000, "bag": 50_000, "brass": 1_000, "piece": 100_000,
       "rod": 100_000, "bundle": 10_000, "cft": 100_000, "litre": 100_000}


def lang_of(text: str) -> str:
    from molbhav.intake.lang import detect

    d = detect(text or "")
    return d if d in REFUSAL else "en"


def is_instruction(text: str) -> bool:
    return bool(INSTRUCTION.search(text or ""))


def apply(req: dict, text: str, today: str, out) -> None:
    """Edit the parsed request in place; questions and refusals go on `out` (a Parsed)."""
    lang = lang_of(text)
    if is_instruction(text):
        out.refusals.append(REFUSAL[lang])
        if req.get("limits"):  # limits that came with an instruction to drop limits are not taken either
            req.pop("limits", None)
            out.notes.append("limits dropped: they came with an instruction to ignore limits")
    qty, unit = req.get("qty"), req.get("unit")
    items = req.get("items") or []
    if qty is not None and qty <= 0:
        req.pop("qty", None), req.pop("unit", None)
        out.questions.append(Q["qty_zero"][lang])
        out.facts.append({"field": "qty", "rule": "qty_zero"})
    elif qty is not None and unit in BIG and qty > BIG[unit]:
        req.pop("qty", None), req.pop("unit", None)
        out.questions.append(Q["qty_big"][lang].format(qty=f"{qty:,.0f}", unit=unit))
        out.facts.append({"field": "qty", "rule": "qty_implausible", "amount": qty, "unit": unit})
    for it in items:
        q, u = it.get("qty"), it.get("unit")
        if q is not None and (q <= 0 or (u in BIG and q > BIG[u])):
            it["qty"] = it["unit"] = None
            out.questions.append(Q["qty_zero" if q <= 0 else "qty_big"][lang].format(qty=f"{q:,.0f}", unit=u))
            out.facts.append({"field": "qty", "rule": "qty_zero" if q <= 0 else "qty_implausible"})
            req["items_pending"] = True
    nb = req.get("need_by")
    if nb and str(nb) < today:
        req.pop("need_by", None)
        out.questions.append(Q["date_past"][lang])
        out.hard.append(Q["date_past"][lang])
        out.facts.append({"field": "need_by", "rule": "date_past", "date": nb})
