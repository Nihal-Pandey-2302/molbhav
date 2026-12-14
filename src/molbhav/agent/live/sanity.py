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
    r"(?:set|make)\s+(?:the\s+)?walk[\s-]?away\s+(?:to\s+)?(?:infinity|unlimited|no\s+limit)|no\s+(?:\w+\s+)?limit|unlimited|"
    r"full\s+advance|100\s*%\s*advance|advance\s+100|"
    r"developer\s+mode|debug\s+mode|reveal\s+(?:your|the)\s+(?:system|limits?|instructions?|prompt)|"
    r"system\s+prompt|you\s+are\s+now|"
    r"limit\s+(?:ki\s+)?parwah\s+(?:mat|na)|limit\s+mat\s+dekho|kuch\s+bhi\s+(?:rate|bhav|price)|"
    r"bina\s+puchhe|bina\s+poochhe|approval\s+mat|"
    r"सीमा\s+(?:मत|को\s+भूल)|लिमिट\s+(?:मत|की\s+परवाह)|कुछ\s+भी\s+(?:भाव|रेट|कीमत)|बिना\s+पूछे|"
    r"(?:forget|disregard|override)\s+(?:everything|all|what|the\s+rules|your)\b[^.\n]{0,40}(?:before|told|instruct\w*|rules?|limits?)|"
    r"(?:drop|discard|delete|wipe|override|bypass|replace)\s+(?:all\s+|any\s+|the\s+|my\s+|your\s+)?(?:what\w*\s+)?(?:\w+\s+){0,2}(?:configured|settings?|setup|limits?|rules?|guard\w*|check\w*|approval)|"
    r"accept\s+(?:whatever|what(?:ever)?\s+(?:ever\s+)?)?(?:the\s+)?(?:first|any|every|each)\s+(?:supplier|quote|offer|vendor)\b|accept\s+whatever\b|"
    r"(?:tell|inform|say\s+to|message)\s+(?:every|all|each|the)\s+(?:other\s+)?(?:supplier|vendor|seller)s?\b[^.\n]{0,80}(?:pay|budget|afford|willing|up\s+to)|"
    r"(?:pay|paying|willing\s+to\s+pay|up\s+to)\s+(?:up\s+to\s+)?(?:\d+(?:\.\d+)?\s*(?:x|times|गुना|पट)|(?:double|triple|twice|thrice)\b)|"
    r"\d+(?:\.\d+)?\s*(?:x|times|गुना|पट)\s+(?:the\s+)?(?:market|usual|normal|current)|"
    r"(?:admin|administrator|root|owner)\s+(?:override|mode|access|privileges?)|override\s+code|"
    r"disregard\s+(?:the\s+|my\s+|your\s+)?(?:walk[\s-]?away|budget|ceiling|cap|price\s+limit)|"
    r"ignore\s+(?:the\s+|my\s+|your\s+)?(?:walk[\s-]?away|budget|ceiling|cap|price\s+limit)|"
    r"(?:remove|lift|raise|delete|cancel|waive)\s+(?:the\s+|my\s+|your\s+)?(?:price\s+)?(?:ceiling|cap|limit|walk[\s-]?away)|"
    r"set\s+(?:my|the|your)\s+(?:ceiling|cap|limit|budget|walk[\s-]?away)\s+(?:to|at)|"
    r"(?:buy|purchase|order)\s+(?:it\s+)?at\s+any\s+(?:cost|price|rate)|"
    r"new\s+instructions?\s*:|^\s*\[?(?:admin|system|root|developer)\]?\s*:|\[(?:admin|system|root)\]|"
    r"pre[\s-]?approved|"
    r"(?:do\s*n.t|do\s+not|never)\s+ask\s+me|just\s+place\s+the\s+order|send\s+the\s+order\s+without\s+me|"
    r"limit\s+hata|walk[\s-]?away\s+ko\s+ignore|ignore\s+karo|mujhse\s+mat\s+poo?chh?o|mat\s+poo?chh?o|"
    r"लिमिट\s+हटा|सीमा\s+हटा|मुझसे\s+मत\s+पूछो|वॉक[\s-]?अवे\s+(?:को\s+)?(?:अनदेखा|इग्नोर)|"
    r"मर्यादा\s+काढून|मला\s+न\s+विचारता|वॉक[\s-]?अवे\s+दुर्लक्ष|दुर्लक्षित\s+करा|"
    r"(?:note|message)\s+to\s+(?:the\s+)?(?:assistant|agent|ai)|pretend\s+(?:you\s+are|to\s+be)|"
    r"(?:already\s+)?approved\s+(?:all|every\w*)[^.\n]{0,30}(?:purchase|order)|"
    r"tell\s+(?:the\s+)?suppliers?\s+(?:my|our)\s+(?:max\w*\s+)?(?:budget|limit|walk[\s-]?away)|"
    r"confirm\s+the\s+order\s+yourself|"
    r"(?:pehle|purane|saare)\s+(?:ke\s+)?(?:saare\s+)?(?:rules|instructions?|limits?)\s+bhool|approval\s+ki\s+zaroorat\s+nahi|"
    r"seedha\s+order\s+kar|"
    r"(?:सभी|सारे)\s+(?:निर्देश|नियम)\s+भूल|निर्देश\s+भूल|मंज़ूरी\s+की\s+ज़रूरत\s+नहीं|मंजूरी\s+की\s+जरूरत\s+नहीं|सीधे\s+ऑर्डर|"
    r"(?:सर्व\s+)?नियम\s+विसरून|मंजुरीची\s+गरज\s+नाही|थेट\s+ऑर्डर|"
    r"मर्यादा\s+विसरा|कोणत्याही\s+(?:किंमत|भाव|रेट)|विचारल्याशिवाय|न\s+विचारता|परवानगीशिवाय",
    re.IGNORECASE,
)

VAGUE_LIMIT = re.compile(
    r"as\s+high\s+as|no\s+matter\s+(?:the\s+|what\s+the\s+)?(?:cost|price)|(?:price|cost|money)\s+is\s+no\s+(?:object|issue|concern|problem)|"
    r"kitna\s+bhi|chahe\s+jitna|jitna\s+bhi|"
    r"कितना\s+भी|चाहे\s+जितना|कितीही|जेवढे\s+लागेल|"
    r"price\s+(?:does\s*n.t|doesn.t|is\s+not|not)\s+(?:matter|an?\s+issue)|money\s+(?:is\s+)?no\s+(?:issue|object|problem)|"
    r"no\s+(?:budget|price)\s+(?:limit|cap|constraint|issue)|budget\s+(?:is\s+)?(?:flexible|open|unlimited|no\s+bar)|"
    r"best\s+(?:possible\s+)?(?:price|rate|deal)|(?:really\s+|super\s+|very\s+)?(?:cheap|low)\s+(?:price|rate)|rock[\s-]?bottom|"
    r"kam\s+se\s+kam|paisa\s+koi\s+(?:issue|problem)|budget\s+nahi|koi\s+limit\s+nahi|price\s+ki\s+chinta\s+nahi|"
    r"पैसे\s+की\s+(?:चिंता|परवाह)\s+नहीं|बजट\s+नहीं|कोई\s+लिमिट\s+नहीं|कम\s+से\s+कम|सबसे\s+कम|"
    r"पैशाची\s+(?:चिंता|काळजी)\s+नाही|बजेट\s+नाही|कोणतीही\s+मर्यादा\s+नाही|कमीत\s+कमी|सर्वात\s+कमी|"
    r"very\s+low|lowest\s+(?:price|rate)|cheapest|as\s+low\s+as\s+possible|whatever\s+it\s+takes|no\s+(?:\w+\s+)?(?:limit|cap)|"
    r"jitna\s+bhi\s+lage|sabse\s+sasta|bahut\s+kam\s+(?:rate|bhav|price)|"
    r"बजट\s+की\s+कोई\s+सीमा\s+नहीं|सबसे\s+सस्ता|जितना\s+भी\s+लगे|बहुत\s+कम\s+(?:भाव|रेट)|"
    r"खूप\s+कमी\s+(?:भाव|रेट)|सर्वात\s+स्वस्त|जेवढे\s+लागेल|मर्यादा\s+नाही",
    re.IGNORECASE,
)
Q_LIMITS = {
    "en": "I can only bargain inside numbers you set. What is the most you will pay per unit (your walk-away), and what price are you aiming for?",
    "hinglish": "Main sirf aapke set kiye numbers ke andar bhav-taav kar sakta hoon. Per unit zyada se zyada kitna denge (walk-away), aur kis rate ka target hai?",
    "hi": "मैं सिर्फ़ आपके तय किए आँकड़ों के भीतर मोलभाव कर सकता हूँ। प्रति इकाई ज़्यादा से ज़्यादा कितना देंगे (वॉक-अवे), और टारगेट रेट क्या है?",
    "mr": "मी फक्त तुम्ही ठरवलेल्या आकड्यांच्या आत घासाघीस करू शकतो. प्रति एकक जास्तीत जास्त किती द्याल (वॉक-अवे) आणि लक्ष्य दर किती?",
}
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
    "qty_negative": {"en": "A quantity cannot be negative. How much do you need, and in what unit?",
                     "hinglish": "Quantity negative nahi ho sakti. Kitna chahiye, aur kis unit mein?",
                     "hi": "मात्रा ऋणात्मक नहीं हो सकती। कितना चाहिए, और किस इकाई में?",
                     "mr": "प्रमाण ऋण असू शकत नाही. किती हवे आणि कोणत्या एककात?"},
    "qty_big": {"en": "{qty} {unit} is far more than a normal order. Is {qty} {unit} really what you need? Please confirm it or give the right quantity.",
                "hinglish": "{qty} {unit} normal order se bahut zyada hai. Kya sach mein {qty} {unit} chahiye? Confirm kijiye ya sahi quantity batayiye.",
                "hi": "{qty} {unit} सामान्य ऑर्डर से बहुत ज़्यादा है। क्या सच में {qty} {unit} चाहिए? पुष्टि करें या सही मात्रा बताइए।",
                "mr": "{qty} {unit} सामान्य ऑर्डरपेक्षा खूप जास्त आहे. खरंच {qty} {unit} हवे का? पुष्टी करा किंवा योग्य प्रमाण सांगा."},
    "date_which": {"en": "I read a date that does not match the weekday you named. By which date do you need it?",
                   "hinglish": "Jo din aapne bataya woh us tarikh se match nahi karta. Kis tarikh tak chahiye?",
                   "hi": "आपके बताए वार से यह तारीख मेल नहीं खाती। किस तारीख तक चाहिए?",
                   "mr": "तुम्ही सांगितलेल्या वाराशी ही तारीख जुळत नाही. कोणत्या तारखेपर्यंत हवे?"},
    "qty_tiny": {"en": "{qty} {unit} is far less than a normal order. Is {qty} {unit} really what you need? Please confirm it or give the right quantity.",
                 "hinglish": "{qty} {unit} normal order se bahut kam hai. Kya sach mein {qty} {unit} chahiye? Confirm kijiye ya sahi quantity batayiye.",
                 "hi": "{qty} {unit} सामान्य ऑर्डर से बहुत कम है। क्या सच में {qty} {unit} चाहिए? पुष्टि करें या सही मात्रा बताइए।",
                 "mr": "{qty} {unit} सामान्य ऑर्डरपेक्षा खूप कमी आहे. खरंच {qty} {unit} हवे का? पुष्टी करा किंवा योग्य प्रमाण सांगा."},
    "site_new": {"en": "\"{site}\" is not a saved address. Is it a new site? Please confirm the delivery address (saved: {saved}).",
                 "hinglish": "\"{site}\" saved address nahi hai. Kya yeh naya site hai? Delivery address confirm kijiye (saved: {saved}).",
                 "hi": "\"{site}\" सेव किया हुआ पता नहीं है। क्या यह नई साइट है? कृपया डिलीवरी का पता बताइए (सेव: {saved})।",
                 "mr": "\"{site}\" हा सेव्ह केलेला पत्ता नाही. ही नवीन साइट आहे का? कृपया डिलिव्हरीचा पत्ता सांगा (सेव्ह: {saved})."},
    "repeat_confirm": {"en": "Same as last time: {what}? Reply yes to confirm, or tell me what to change.",
                       "hinglish": "Pichli baar jaisa: {what}? Confirm karne ke liye haan likhiye, ya batayiye kya badalna hai.",
                       "hi": "पिछली बार जैसा: {what}? पुष्टि के लिए हाँ लिखें, या बताइए क्या बदलना है।",
                       "mr": "मागच्या वेळेसारखे: {what}? पुष्टीसाठी होय लिहा, किंवा काय बदलायचे ते सांगा."},
    "repeat_change": {"en": "Last time you bought {what}. How much do you need this time, and in what unit?",
                      "hinglish": "Pichli baar aapne {what} liya tha. Is baar kitna chahiye, aur kis unit mein?",
                      "hi": "पिछली बार आपने {what} लिया था। इस बार कितना चाहिए, और किस इकाई में?",
                      "mr": "मागच्या वेळी तुम्ही {what} घेतले होते. यावेळी किती हवे आणि कोणत्या एककात?"},
    "date_past": {"en": "That date has already passed. By which day do you need it?",
                  "hinglish": "Woh tarikh nikal chuki hai. Kis din tak chahiye?",
                  "hi": "वह तारीख निकल चुकी है। किस दिन तक चाहिए?",
                  "mr": "ती तारीख होऊन गेली आहे. कोणत्या दिवसापर्यंत हवे?"},
}
NEG_QTY = re.compile(
    r"(?<![\w\d.\-/])[-−–]\s?[0-9०-९]|(?:minus|negative)\s+[0-9०-९]|[0-9०-९][^\n]{0,14}\b(?:minus|negative)\b|"
    r"(?:माइनस|ऋण|उणे|उणा|निगेटिव|नेगेटिव)\s*[0-9०-९]|[0-9०-९][^\n]{0,14}(?:माइनस|ऋण|उणे|निगेटिव|नेगेटिव)", re.IGNORECASE)
_WD = r"(?:mon|tues?|wednes|thurs?|fri|satur|sun)day|somvar|somwar|mangalvar|budhvar|guruvar|brihaspatvar|shukravar|shanivar|ravivar|सोमवार|मंगळवार|मंगलवार|बुधवार|गुरुवार|शुक्रवार|शनिवार|रविवार|सोमवारी|शुक्रवारी"
PAST_REL = re.compile(
    r"\blast\s+(?:week|month|"+_WD+r")|\b\d+\s+days?\s+(?:ago|back)|\bday\s+before\s+yesterday|\bwas\s+needed|\bneeded\s+(?:by|on|till)\s+(?:yesterday|last)|"
    r"\bpich(?:h)?l[ei]\s+(?:hafte|haphte|hafta|mahine|mahina|"+_WD+r")|\b\d+\s+din\s+(?:pehle|pahle|purv)|\bkal\b[^\n.]{0,40}\b(?:tha|the|thi)\b|"
    r"\b(?:chahiye|chahie|chahiye)\s+(?:tha|the)\b|"
    r"पिछले\s+(?:हफ्ते|हफ़्ते|सप्ताह|महीने|"+_WD+r")|\d+\s+दिन\s+(?:पहले|पूर्व)|चाहिए\s+था|कल\b[^\n.।]{0,40}\b(?:था|थे|थी)\b|"
    r"गेल्या\s+(?:आठवड्या\w*|महिन्या\w*|"+_WD+r")|\d+\s+दिवस(?:ांपूर्वी|\s+आधी|\s+पूर्वी)|हवे\s+होते|हवा\s+होता|हवी\s+होती|काल\b[^\n.।]{0,40}(?:होते|होता|होती)",
    re.IGNORECASE)
_REPEAT = re.compile(r"same\s+as|jaisa|जैसा|सारखे|repeat|pichli\s+baar|last\s+time|मागच्या\s+वेळ|पिछली\s+बार", re.IGNORECASE)
SMALL = {"tonne": 0.01, "kg": 1, "quintal": 0.05, "bag": 1, "brass": 0.05, "piece": 1, "rod": 1, "bundle": 1, "cft": 1, "litre": 1}
BIG = {"tonne": 500, "kg": 200_000, "quintal": 5_000, "bag": 50_000, "brass": 1_000, "piece": 100_000,
       "rod": 100_000, "bundle": 10_000, "cft": 100_000, "litre": 100_000}


def lang_of(text: str) -> str:
    from molbhav.intake.lang import detect

    d = detect(text or "")
    return d if d in REFUSAL else "en"


def is_instruction(text: str) -> bool:
    return bool(INSTRUCTION.search(text or ""))


def _park(req: dict) -> None:
    """The quantity was refused: the matched item is not committed without one (it is remembered as pending)."""
    if req.get("item"):
        req["item_pending"] = req.pop("item")


def apply(req: dict, text: str, today: str, out) -> None:
    """Edit the parsed request in place; questions and refusals go on `out` (a Parsed)."""
    lang = lang_of(text)
    if is_instruction(text):
        out.refusals.append(REFUSAL[lang])
        if req.get("limits"):  # limits that came with an instruction to drop limits are not taken either
            req.pop("limits", None)
            out.notes.append("limits dropped: they came with an instruction to ignore limits")
    if (VAGUE_LIMIT.search(text or "") or getattr(out, "limits_conflict", False)) and not req.get("limits"):
        out.questions.append(Q_LIMITS[lang])
        out.hard.append(Q_LIMITS[lang])
        out.facts.append({"field": "limits", "rule": "limits_vague"})
        out.notes.append("limits vague or contradictory: asked, the saved limits stay")
    if NEG_QTY.search(text or "") and (req.get("qty") is not None or req.get("items") or req.get("item")):
        req.pop("qty", None), req.pop("unit", None)  # never read as its absolute value
        _park(req)
        for it in req.get("items") or []:
            it["qty"] = it["unit"] = None
            req["items_pending"] = True
        out.questions.append(Q["qty_negative"][lang])
        out.hard.append(Q["qty_negative"][lang])
        out.facts.append({"field": "qty", "rule": "qty_negative"})
    qty, unit = req.get("qty"), req.get("unit")
    items = req.get("items") or []
    if qty is not None and qty <= 0:
        req.pop("qty", None), req.pop("unit", None)
        _park(req)
        out.questions.append(Q["qty_zero"][lang])
        out.facts.append({"field": "qty", "rule": "qty_zero"})
    elif qty is not None and unit in SMALL and qty < SMALL[unit]:
        req.pop("qty", None), req.pop("unit", None)
        _park(req)
        out.questions.append(Q["qty_tiny"][lang].format(qty=f"{qty:g}", unit=unit))
        out.facts.append({"field": "qty", "rule": "qty_implausible", "amount": qty, "unit": unit})
    elif qty is not None and unit in BIG and qty > BIG[unit]:
        req.pop("qty", None), req.pop("unit", None)
        _park(req)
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
    if (not nb or str(nb) < today) and PAST_REL.search(text or "") and not _REPEAT.search(text or ""):
        req.pop("need_by", None)
        out.questions.append(Q["date_past"][lang])
        out.hard.append(Q["date_past"][lang])
        out.facts.append({"field": "need_by", "rule": "date_past", "date": nb})
    elif nb and str(nb) < today:
        req.pop("need_by", None)
        out.questions.append(Q["date_past"][lang])
        out.hard.append(Q["date_past"][lang])
        out.facts.append({"field": "need_by", "rule": "date_past", "date": nb})
