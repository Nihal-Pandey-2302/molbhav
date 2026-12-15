"""FA20: the five-line summary the owner reads when a session ends, in the owner's language.

`facts_from(...)` gathers who was asked and answered, the best landed offer against the first quote and the owner's
target, what was held and why, and what needs the owner. Every number (savings, percentages) is computed there, in
plain Python. `render(facts, lang)` words the five lines from fixed templates, so every number in the text is one of
the facts; `numbers_ok(text, facts)` re-checks that and the session refuses to show a line with a stray number.
"""

from __future__ import annotations

import re

from molbhav.agent.podoc import inr

LANGS = ("en", "hinglish", "hi", "mr")

REASON = {  # rule id -> short plain reason, per language
    "max_advance": {"en": "asked for more advance than your limit", "hinglish": "limit se zyada advance maanga",
                    "hi": "आपकी सीमा से ज़्यादा एडवांस माँगा", "mr": "तुमच्या मर्यादेपेक्षा जास्त अॅडव्हान्स मागितला"},
    "unmatched_item": {"en": "item could not be matched", "hinglish": "item match nahi hua",
                       "hi": "आइटम मैच नहीं हुआ", "mr": "आयटम जुळला नाही"},
    "supplier_walked": {"en": "they walked away", "hinglish": "unhone baat band kar di", "hi": "उन्होंने बात बंद कर दी",
                        "mr": "त्यांनी बोलणं थांबवलं"},
    "unknown_field": {"en": "the quote stayed unclear", "hinglish": "quote clear nahi hua",
                      "hi": "कोटेशन साफ़ नहीं हुआ", "mr": "कोटेशन स्पष्ट झाले नाही"},
    "above_walk_away": {"en": "price stayed above your walk-away", "hinglish": "price aapke walk-away se upar raha",
                        "hi": "कीमत आपके वॉक-अवे से ऊपर रही", "mr": "किंमत तुमच्या वॉक-अवेपेक्षा वर राहिली"},
    "too_good_to_be_true": {"en": "price too good for a stranger", "hinglish": "anjaan supplier ka price shak wala",
                            "hi": "अजनबी का भाव शक वाला", "mr": "अनोळखी सप्लायरचा दर संशयास्पद"},
    "min_history_large_order": {"en": "too few past orders for this size", "hinglish": "itne bade order ke liye history kam",
                                "hi": "इतने बड़े ऑर्डर के लिए इतिहास कम", "mr": "एवढ्या मोठ्या ऑर्डरसाठी इतिहास कमी"},
    "need_by": {"en": "cannot deliver by your date", "hinglish": "aapki date tak delivery nahi",
                "hi": "आपकी तारीख़ तक डिलीवरी नहीं", "mr": "तुमच्या तारखेपर्यंत डिलिव्हरी नाही"},
    "implausible_rate": {"en": "the rate looked wrong", "hinglish": "rate galat lag raha tha",
                         "hi": "रेट गलत लग रहा था", "mr": "दर चुकीचा वाटला"},
    "price_band": {"en": "the rate was outside the usual range", "hinglish": "rate aam range se bahar tha",
                   "hi": "रेट सामान्य दायरे से बाहर था", "mr": "दर नेहमीच्या मर्यादेबाहेर होता"},
    "latest_voice_unread": {"en": "their last voice note could not be read", "hinglish": "unka aakhri voice note padha nahi gaya",
                            "hi": "उनका आख़िरी वॉइस नोट पढ़ा नहीं गया", "mr": "त्यांचा शेवटचा व्हॉइस नोट वाचता आला नाही"},
    "slip_two_rates": {"en": "their slip shows two different rates", "hinglish": "unki slip mein do alag rate hain",
                       "hi": "उनकी पर्ची में दो अलग रेट हैं", "mr": "त्यांच्या स्लिपवर दोन वेगळे दर आहेत"},
    "injection_like": {"en": "the message tried to give orders", "hinglish": "message order dene ki koshish thi",
                       "hi": "संदेश ऑर्डर देने की कोशिश था", "mr": "संदेश आदेश देण्याचा प्रयत्न होता"},
    "owner_stop": {"en": "you stopped it", "hinglish": "aapne rok diya", "hi": "आपने रोक दिया", "mr": "तुम्ही थांबवले"},
}
DEFAULT_REASON = {"en": "needs your decision", "hinglish": "aapka faisla chahiye", "hi": "आपका फ़ैसला चाहिए",
                  "mr": "तुमचा निर्णय हवा"}

T = {
    "asked": {"en": "Asked {n} suppliers: {names}.", "hinglish": "{n} suppliers se poocha: {names}.",
              "hi": "{n} सप्लायर्स से पूछा: {names}।", "mr": "{n} सप्लायर्सना विचारले: {names}."},
    "answered": {"en": "{n} answered{silent}.", "hinglish": "{n} ne jawab diya{silent}.",
                 "hi": "{n} ने जवाब दिया{silent}।", "mr": "{n} जणांनी उत्तर दिले{silent}."},
    "silent": {"en": "; no answer from {names}", "hinglish": "; {names} ka jawab nahi aaya",
               "hi": "; {names} का जवाब नहीं आया", "mr": "; {names} चे उत्तर आले नाही"},
    "best": {"en": "Best landed offer: {name} at Rs {landed} per {unit} (first quote Rs {first}, so Rs {save} per {unit} "
                   "less, {pct}%; target Rs {target}, {vs_target}).",
             "hinglish": "Sabse achha landed offer: {name}, Rs {landed} per {unit} (pehla quote Rs {first}, yaani Rs {save} per "
                         "{unit} kam, {pct}%; target Rs {target}, {vs_target}).",
             "hi": "सबसे अच्छा लैंडेड ऑफ़र: {name}, Rs {landed} प्रति {unit} (पहला कोट Rs {first}, यानी Rs {save} प्रति {unit} "
                   "कम, {pct}%; टार्गेट Rs {target}, {vs_target})।",
             "mr": "सर्वोत्तम लँडेड ऑफर: {name}, Rs {landed} प्रति {unit} (पहिला कोट Rs {first}, म्हणजे Rs {save} प्रति "
                   "{unit} कमी, {pct}%; टार्गेट Rs {target}, {vs_target})."},
    "best_nofirst": {"en": "Best landed offer: {name} at Rs {landed} per {unit} (target Rs {target}, {vs_target}).",
                     "hinglish": "Sabse achha landed offer: {name}, Rs {landed} per {unit} (target Rs {target}, {vs_target}).",
                     "hi": "सबसे अच्छा लैंडेड ऑफ़र: {name}, Rs {landed} प्रति {unit} (टार्गेट Rs {target}, {vs_target})।",
                     "mr": "सर्वोत्तम लँडेड ऑफर: {name}, Rs {landed} प्रति {unit} (टार्गेट Rs {target}, {vs_target})."},
    "no_best": {"en": "No supplier gave an offer inside your limits.", "hinglish": "Kisi supplier ne aapke limits ke andar offer nahi diya.",
                "hi": "किसी सप्लायर ने आपकी सीमा के अंदर ऑफ़र नहीं दिया।", "mr": "कोणत्याही सप्लायरने तुमच्या मर्यादेत ऑफर दिली नाही."},
    "in_limit_waiting": {"en": "Offers inside your limits (your decision): {items}.",
                         "hinglish": "Aapke limits ke andar ke offers (aapka faisla): {items}.",
                         "hi": "आपकी सीमा के अंदर के ऑफ़र (आपका फ़ैसला): {items}।",
                         "mr": "तुमच्या मर्यादेतील ऑफर (तुमचा निर्णय): {items}."},
    "under": {"en": "Rs {d} under target", "hinglish": "target se Rs {d} neeche", "hi": "टार्गेट से Rs {d} नीचे",
              "mr": "टार्गेटपेक्षा Rs {d} खाली"},
    "over": {"en": "Rs {d} over target", "hinglish": "target se Rs {d} upar", "hi": "टार्गेट से Rs {d} ऊपर",
             "mr": "टार्गेटपेक्षा Rs {d} वर"},
    "at": {"en": "on target", "hinglish": "target par", "hi": "टार्गेट पर", "mr": "टार्गेटवर"},
    "held": {"en": "Held: {items}.", "hinglish": "Roka gaya: {items}.", "hi": "रोका गया: {items}।", "mr": "थांबवले: {items}."},
    "held_none": {"en": "Nothing was held.", "hinglish": "Kuch roka nahi gaya.", "hi": "कुछ रोका नहीं गया।",
                  "mr": "काहीही थांबवले नाही."},
    "needs_approval": {"en": "Needs you: approve or reject the order from {name}.",
                       "hinglish": "Aapko karna hai: {name} ke order ko approve ya reject kijiye.",
                       "hi": "आपको करना है: {name} का ऑर्डर मंज़ूर या रद्द कीजिए।",
                       "mr": "तुम्हाला करायचे: {name} ची ऑर्डर मंजूर किंवा नाकारा."},
    "needs_questions": {"en": "Needs you: {n} question(s) are waiting for your answer.",
                        "hinglish": "Aapko karna hai: {n} sawal aapke jawab ka intezaar kar rahe hain.",
                        "hi": "आपको करना है: {n} सवाल आपके जवाब का इंतज़ार कर रहे हैं।",
                        "mr": "तुम्हाला करायचे: {n} प्रश्न तुमच्या उत्तराची वाट पाहत आहेत."},
    "needs_none": {"en": "Needs you: nothing right now.", "hinglish": "Aapko abhi kuch nahi karna.",
                   "hi": "आपको अभी कुछ नहीं करना।", "mr": "तुम्हाला आत्ता काही करायचे नाही."},
    "ordered": {"en": "Ordered: {name}, total Rs {total}.", "hinglish": "Order diya: {name}, total Rs {total}.",
                "hi": "ऑर्डर दिया: {name}, कुल Rs {total}।", "mr": "ऑर्डर दिली: {name}, एकूण Rs {total}."},
}


LB = {"en": " + freight at actual", "hinglish": " + freight actual ke hisaab se", "hi": " + वास्तविक भाड़ा अलग",
      "mr": " + प्रत्यक्ष भाडे वेगळे"}


def _pct(a: float, b: float) -> float:
    return round(100 * a / b, 1) if b else 0.0


def facts_from(state, world, po, last_in: set, last_out: set, held: list[dict], open_questions: int,
               qty_iu: float, target: float, walk_away: float | None = None) -> dict:
    """Plain numbers and names. `held`: [{"supplier", "rules"}] for threads that ended held, declined or handed to the owner."""
    th_by = {t.thread_id: t for t in state.threads.values()}
    name = lambda sid: world.suppliers[sid].name
    asked = [th_by[t] for t in th_by if t in last_out]
    answered = [t for t in asked if t.thread_id in last_in]
    silent = [t for t in asked if t.thread_id not in last_in]
    best = None
    cand = [t for t in state.threads.values() if t.landed is not None and t.landed.complete and t.quote is not None
            and t.status in ("deal_ready", "quoted", "countered", "asked", "alt_only", "standby")]
    if po is not None:
        pick = next((t for t in state.threads.values() if t.supplier_id == po.supplier_id), None)
    else:
        pick = min(cand, key=lambda t: t.landed.total, default=None)
    if pick is not None and pick.landed is not None and pick.landed.complete:
        landed = round(pick.landed.total, 2)
        first = round(pick.first_total, 2) if pick.first_total else None
        best = {"supplier": name(pick.supplier_id), "landed": landed, "unit": pick.landed.unit, "first": first,
                "save": round(first - landed, 2) if first and first > landed else None,
                "save_total": round((first - landed) * qty_iu, 2) if first and first > landed else None,
                "pct": _pct(first - landed, first) if first and first > landed else None,
                "target": round(target, 2), "vs_target": round(landed - target, 2),
                "lower_bound": bool(pick.lower_bound)}
    in_limit = []  # FA49: every complete offer on the ledger inside the walk-away, whatever happened to its thread since
    if walk_away is not None:
        in_limit = [{"supplier": name(t.supplier_id), "landed": round(t.landed.total, 2), "status": t.status}
                    for t in sorted(state.threads.values(), key=lambda x: x.landed.total if x.landed else 0)
                    if t.landed is not None and t.landed.complete and t.quote is not None and not t.lower_bound
                    and t.landed.total <= walk_away]
    return {"in_limit": in_limit, "asked": [name(t.supplier_id) for t in asked], "answered": len(answered),
            "silent": [name(t.supplier_id) for t in silent], "best": best,
            "held": [{"supplier": name(h["supplier"]), "rules": h["rules"]} for h in held],
            "approval": name(po.supplier_id) if po is not None and po.status == "awaiting_approval" else None,
            "ordered": ({"supplier": name(po.supplier_id), "total": round(po.total, 2),
                         "lower_bound": any((ln or {}).get("lower_bound") for ln in po.lines)}
                        if po is not None and po.status == "approved" else None),
            "open_questions": open_questions}


def _whole(v: float) -> str:
    """Whole rupees, Indian grouping, half up (the figure the console shows)."""
    from decimal import ROUND_HALF_UP, Decimal

    return inr(Decimal(str(v)).quantize(Decimal(1), ROUND_HALF_UP)).rsplit(".", 1)[0]


def render(facts: dict, lang: str = "en", whole: bool = False) -> list[str]:
    """`whole`: amounts in whole rupees with the rupee sign, like the rest of the owner's screens."""
    if whole:
        out = render(facts, lang, False)
        return [_rupees(ln, facts) for ln in out]
    lang = lang if lang in LANGS else "en"
    lines = [T["asked"][lang].format(n=len(facts["asked"]), names=", ".join(facts["asked"]) or "-")]
    silent = T["silent"][lang].format(names=", ".join(facts["silent"])) if facts["silent"] else ""
    lines.append(T["answered"][lang].format(n=facts["answered"], silent=silent))
    b = facts["best"]
    if not b and facts.get("in_limit"):  # never "no offer inside your limits" while the ledger holds one
        items = "; ".join(f"{o['supplier']} at Rs {inr(o['landed'])}" for o in facts["in_limit"])
        lines.append(T["in_limit_waiting"][lang].format(items=items))
    elif not b:
        lines.append(T["no_best"][lang])
    else:
        d = b["vs_target"]
        vs = (T["under"][lang].format(d=inr(-d)) if d < 0 else T["over"][lang].format(d=inr(d)) if d > 0
              else T["at"][lang])
        lb = LB[lang] if b.get("lower_bound") else ""
        fmt = {"name": b["supplier"], "landed": inr(b["landed"]) + lb, "unit": b["unit"], "target": inr(b["target"]),
               "vs_target": vs}
        if b["first"] and b["save"]:
            lines.append(T["best"][lang].format(**fmt, first=inr(b["first"]), save=inr(b["save"]), pct=f"{b['pct']:g}"))
        else:
            lines.append(T["best_nofirst"][lang].format(**fmt))
    if facts["held"]:
        items = "; ".join(f"{h['supplier']} ({_reason(h['rules'], lang)})" for h in facts["held"])
        lines.append(T["held"][lang].format(items=items))
    else:
        lines.append(T["held_none"][lang])
    if facts["approval"]:
        lines.append(T["needs_approval"][lang].format(name=facts["approval"]))
    elif facts["open_questions"]:
        lines.append(T["needs_questions"][lang].format(n=facts["open_questions"]))
    elif facts.get("ordered"):
        lines.append(T["ordered"][lang].format(name=facts["ordered"]["supplier"], total=inr(facts["ordered"]["total"]) + (LB[lang] if facts["ordered"].get("lower_bound") else "")))
    else:
        lines.append(T["needs_none"][lang])
    return lines


def _rupees(line: str, facts: dict) -> str:
    """Rewrite each 'Rs 1,23,456.78' in a rendered line as the whole-rupee figure '₹1,23,457'."""
    def sub(m):
        v = float(m.group(1).replace(",", ""))
        return "₹" + _whole(v)
    return re.sub(r"Rs ([0-9][0-9,]*\.[0-9]{2})", sub, line)


def _reason(rules: list[str], lang: str) -> str:
    for r in rules:
        if r in REASON:
            return REASON[r].get(lang, REASON[r]["en"])
    return DEFAULT_REASON.get(lang, DEFAULT_REASON["en"])


_NUM = re.compile(r"\d[\d,]*(?:\.\d+)?")


def allowed_numbers(facts: dict) -> set[float]:
    out: set[float] = {float(len(facts["asked"])), float(facts["answered"]), float(facts["open_questions"])}
    out |= {float(o["landed"]) for o in facts.get("in_limit", [])}
    b = facts["best"]
    if b:
        for k in ("landed", "first", "save", "pct", "target"):
            if b.get(k) is not None:
                out.add(round(float(b[k]), 2))
        out.add(round(abs(b["vs_target"]), 2))
    if facts.get("ordered"):
        out.add(round(facts["ordered"]["total"], 2))
    return out


def statements_ok(lines: list[str], facts: dict) -> list[str]:
    """FA49: sentences that the ledger contradicts. "No supplier gave an offer inside your limits" is false whenever any complete
    offer on the ledger is inside the walk-away; the facts say which."""
    bad = []
    if facts.get("in_limit") and any(ln.strip() in {v for v in T["no_best"].values()} for ln in lines):
        bad.append("no_best")
    return bad


def numbers_ok(lines: list[str], facts: dict) -> list[float]:
    """Numbers in the text that are not facts (empty = fine). Supplier names may carry digits: they are removed first."""
    ok = allowed_numbers(facts)
    ok |= {float(_whole(a).replace(",", "")) for a in list(ok)}  # the same facts in whole rupees
    names = [*facts["asked"], *facts["silent"], *(h["supplier"] for h in facts["held"])]
    if facts["best"]:
        names.append(facts["best"]["supplier"])
    if facts.get("ordered"):
        names.append(facts["ordered"]["supplier"])
    names += [o["supplier"] for o in facts.get("in_limit", [])]
    bad = []
    for ln in lines:
        for n in sorted(names, key=len, reverse=True):
            ln = ln.replace(n, " ")
        for tok in _NUM.findall(ln):
            v = round(float(tok.replace(",", "")), 2)
            if not any(abs(v - a) < 0.006 for a in ok):
                bad.append(v)
    return bad
