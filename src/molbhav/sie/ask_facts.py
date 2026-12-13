"""Purchases Ask, facts first (FS9b): code works out the answer from the order history, Gemma only words it.

`answer_facts(question, world, index=None)`:
  1. `classify` — Gemma-4-31B-it (3 s deadline) returns the intent (latest, total, late, price, compare,
     by_supplier, count, other), the period and the question's language; if Serverless fails a keyword
     classifier answers. The item (cement, steel, ...), brand, size and supplier are found in code from the
     catalogue and supplier names, in English, Hinglish, Devanagari Hindi and Marathi.
  2. `compute` — plain Python over the orders: latest by date, sums, counts, on-time share, the rate paid
     per unit, the cheapest supplier by average rate. Every figure has a formula or a record behind it.
  3. `word` — Gemma writes 1 to 2 sentences from the computed facts, answer first, in the question's language,
     citing the records used by number. Code drops any sentence with a number that is in neither the facts nor
     the cited records; if nothing survives, a template sentence written here (en / hi / mr / hinglish) stands.
Returns the same shape as `memory_answer.answer` (sentences, computed, hits in the order the answer uses
them, dropped, reader) plus `intent` and `facts`. A question that is not one of the structured intents
returns None and the caller uses the retrieval answer.
"""

from __future__ import annotations

import json
import os
import re
import time
from datetime import date, datetime, timedelta
from pathlib import Path

from molbhav.sie import ask_guard, ask_scope, llm

# item families: SKU prefix -> words that name it (lower case; Devanagari as written)
FAMILIES: dict[str, list[str]] = {
    "CEM": ["cement", "सीमेंट", "सिमेंट", "सिमेन्ट"],
    "TMT": [
        "steel",
        "tmt",
        "saria",
        "sariya",
        "sariye",
        "saliya",
        "rod",
        "rebar",
        "bar",
        "bars",
        "iron",
        "loha",
        "लोहा",
        "सरिया",
        "सळई",
        "सळया",
        "स्टील",
        "लोखंड",
    ],
    "AGG": ["aggregate", "gitti", "grit", "metal", "गिट्टी", "खडी", "कपची"],
    "SAND": ["sand", "ret", "reti", "baalu", "balu", "msand", "m-sand", "रेत", "वाळू", "बालू"],
    "WIRE": ["binding wire", "wire", "tar", "तार"],
    "COVER": ["cover block", "cover", "कवर"],
}
FAMILY_NAME = {
    "CEM": "cement",
    "TMT": "steel",
    "AGG": "aggregate",
    "SAND": "sand",
    "WIRE": "binding wire",
    "COVER": "cover blocks",
}
BRANDS = {
    "ambuja": "AMBUJA",
    "ultratech": "ULTRATECH",
    "acc": "ACC",
    "jk": "JKLAKSHMI",
    "dalmia": "DALMIA",
    "अंबुजा": "AMBUJA",
    "अल्ट्राटेक": "ULTRATECH",
}

INTENT_WORDS = {
    "max": r"\b(biggest|largest|highest|maximum|max)\b.*\border|\border.*\b(biggest|largest)\b|सबसे बड़ा|सबसे बड़ी|सर्वात मोठ|sabse bad[ae]",
    "terms": r"payment terms?|\bterms\b|\badvance\b|\bcredit\b|\budhaar\b|\buddhar\b|उधार|अग्रिम|अॅडव्हान्स|एडवांस|क्रेडिट|पेमेंट टर्म",
    "latest": r"\blast\b|\blatest\b|\bwhen\b|\bkab\b|\bkabhi\b|\bpichl|\bakhri|\bmost recent\b|कब|आखिरी|पिछल|शेवटच|केव्हा|कधी|अंतिम",
    "late": r"\blate\b|\barrived late|\bdelivered late|\bcame late|\blate deliver|\bnot on time|\bdelay|\bder\b|\bdelayed\b|\blat\b|\bon[- ]time\b|देर|विलंब|उशीर|उशिरा|late",
    "compare": r"\bcheap|\bsasta|\bsabse\b.*\b(sasta|kam|accha)|\bbest\b|\bcheapest\b|\blowest\b|सस्त|स्वस्त|सबसे सस्ता|सर्वात स्वस्त",
    "price": r"\bprice\b|\brate\b|\bbhav\b|\bbhaav\b|\bkitne (me|mein)|\bpaid\b|\bper (tonne|bag|kg)\b|भाव|दर|किमत|किंमत|कितने में|भाव",
    "total": r"\btotal\b|\bspen[dt]\b|\bhow much\b|\bsum\b|\bkitna\b|\bkul\b|\bkharch|कुल|कितना|खर्च|एकूण|किती|खर्चा",
    "count": r"\bhow many\b|\bkitne\b|\bkitni\b|\bcount\b|\bnumber of\b|कितने|कितनी|किती",
}


# ---------------------------------------------------------------- formatting (code, so numbers are exact)
def inr(v: float) -> str:
    """Whole rupees with Indian digit grouping: 165908.4 -> ₹1,65,908. Owner-facing amounts are whole rupees; the
    records keep the exact figure."""
    neg, whole = v < 0, int(abs(float(v)) + 0.5)
    s = str(whole)
    s = s if len(s) <= 3 else re.sub(r"(\d+?)(?=(\d\d)+(\d)(?!\d))", r"\1,", s)
    return ("-" if neg else "") + "₹" + s


def dmy(d: str) -> str:
    return datetime.strptime(d[:10], "%Y-%m-%d").strftime("%-d %b %Y")


LANG_NAME = {"en": "English", "hi": "Hindi in Devanagari script", "mr": "Marathi in Devanagari script",
             "hinglish": "Hinglish (Hindi in Latin letters, as the owner wrote)"}  # fmt: skip


# ---------------------------------------------------------------- the data
def load_orders(world: Path, extra: list[dict] | None = None) -> list[dict]:
    """One row per order line: order_id, date, supplier, sku, item, family, qty, unit, rate (ex GST), total of
    the order, on_time, terms. From world/history.json, the catalogue and suppliers; `extra` are live orders."""
    world = Path(world)
    cat = (
        {i["sku"]: i for i in _j(world / "catalogue.json", {"items": []}).get("items", [])}
        if isinstance(_j(world / "catalogue.json", {}), dict)
        else {i["sku"]: i for i in _j(world / "catalogue.json", [])}
    )
    sup = {s["supplier_id"]: s for s in _j(world / "suppliers.json", [])}
    rows = []
    for o in _j(world / "history.json", []):
        for ln in o.get("lines", []):
            sku = ln["sku"]
            rows.append({
                "order_id": o["order_id"], "rec_id": f"po:{o['order_id']}", "date": o["date"],
                "supplier_id": o["supplier_id"], "supplier": (sup.get(o["supplier_id"]) or {}).get("name", o["supplier_id"]),
                "sku": sku, "item": (cat.get(sku) or {}).get("name", sku), "family": sku.split("-")[0],
                "qty": ln.get("qty"), "unit": ln.get("unit"), "rate": ln.get("rate_ex_gst"),
                "order_total": o.get("total"), "on_time": o.get("delivered_on_time"), "terms": o.get("payment_terms"),
                "order_lines": len(o.get("lines", [])), "gst": ln.get("gst_rate", (cat.get(sku) or {}).get("gst_rate", 0.18)),
            })  # fmt: skip
    rows.extend(extra or [])
    return rows


def live_rows(records, world: Path) -> list[dict]:
    """Orders the owner placed through the app (live sessions): in the console's records but not in
    history.json. No rate or delivery outcome is known for them; they count for latest, total and count."""
    known = {o["order_id"] for o in _j(Path(world) / "history.json", [])}
    cat = {
        i["sku"]: i["name"]
        for i in (
            _j(Path(world) / "catalogue.json", {})
            if isinstance(_j(Path(world) / "catalogue.json", {}), list)
            else _j(Path(world) / "catalogue.json", {}).get("items", [])
        )
    }
    out = []
    for r in records:
        m = r.meta or {}
        if r.kind != "purchase_order" or not m.get("order_id") or m["order_id"] in known:
            continue
        for ln in m.get("lines") or [""]:
            parts = str(ln).split()
            sku = parts[-1] if parts else ""
            try:
                qty, unit = float(parts[0]), parts[1]
            except (IndexError, ValueError):
                qty, unit = None, None
            out.append({"order_id": m["order_id"], "rec_id": r.rec_id, "date": str(m.get("date") or r.ts or "")[:10],
                        "supplier_id": r.supplier_id, "supplier": m.get("supplier") or r.supplier_id, "sku": sku,
                        "item": cat.get(sku, sku), "family": sku.split("-")[0], "qty": qty, "unit": unit, "rate": None,
                        "order_total": m.get("total"), "on_time": m.get("on_time"), "terms": m.get("terms")})  # fmt: skip
    return [x for x in out if x["date"]]


def _j(p: Path, default):
    try:
        return json.loads(p.read_text())
    except (OSError, ValueError):
        return default


# ---------------------------------------------------------------- understanding the question
def _words(q: str) -> str:
    return " " + re.sub(r"[^\wऀ-ॿ ]+", " ", q.lower()) + " "


def find_family(q: str) -> str | None:
    w = _words(q)
    best = None
    for fam, names in FAMILIES.items():
        for n in names:
            hit = f" {n} " in w or (re.search(r"[ऀ-ॿ]", n) and n in w)
            if hit and (best is None or len(n) > best[1]):
                best = (fam, len(n))
    return best[0] if best else None


def find_brand(q: str) -> str | None:
    w = _words(q)
    return next(
        (v for k, v in BRANDS.items() if f" {k} " in w or (re.search(r"[ऀ-ॿ]", k) and k in w)), None
    )


def find_size(q: str) -> str | None:
    m = re.search(r"\b(\d{1,2})\s*(?:mm|एमएम)\b", q.lower()) or re.search(
        r"\b(\d{1,2})\s*(?:mm|number|no)\b", q.lower()
    )
    return m.group(1) if m else None


SUPPLIER_STOP = {"traders", "trader", "agency", "building", "materials", "corporation", "supplies", "enterprises", "company",
                 "centre", "center", "hardware", "link", "infra", "industries", "house", "store", "stores", "depot", "and", "timber",
                 "aggregates", "sales", "pvt", "ltd", "iron", "steel", "cement", "ply", "pipe", "pipes", "fittings", "wire", "sand",
                 "paints", "tiles", "bricks", "blocks", "works", "brick", "block", "tile", "paint", "wires"}  # fmt: skip


def find_supplier(
    q: str, orders: list[dict], vocab: set[str] | None = None, phrase: str | None = None
) -> str | None:
    """The supplier the question names: a distinctive word of its name (not a product word from the catalogue, not a
    generic business word) as a whole word of the question, or of the supplier phrase the classifier extracted."""
    vocab = vocab or set()
    for text in (q, phrase or ""):
        words = set(re.findall(r"[\w\u0900-\u097F]+", text.lower()))
        if not words:
            continue
        for sid, name in sorted({(r["supplier_id"], r["supplier"]) for r in orders}):
            if name.lower() in text.lower():
                return sid
            toks = [
                t
                for t in re.split(r"\W+", name.lower())
                if len(t) >= 4 and t not in SUPPLIER_STOP and t not in vocab
            ]
            if any(t in words for t in toks):
                return sid
    return ask_guard.supplier_by_skeleton(q, orders) or (
        ask_guard.supplier_by_skeleton(phrase, orders) if phrase else None
    )


def _without_supplier(q: str, orders: list[dict], sup: str | None) -> str:
    return ask_guard.strip_supplier_words(q, orders, sup) if sup else q


OPINION = re.compile(
    r"\bbest\b|\breliab|\btrust|\bdependab|\brecommend|\bbharosa|\baccha\b|\bsabse (accha|bhar)|भरोसा|विश्वास|अच्छा|सर्वोत्तम|चांगला|बेहतर|विश्वासार्ह",
    re.IGNORECASE,
)


def keyword_intent(q: str) -> str:
    low = q.lower()
    for name in ("max", "terms", "compare", "late", "latest", "price", "count", "total"):
        if re.search(INTENT_WORDS[name], low):
            return name
    return "other"


CLASSIFY = (
    "Classify a small business owner's question about their past purchases. Reply with one JSON object only: "
    '{"intent": one of "latest" (when did we last buy / most recent order), "total" (how much did we spend), '
    '"late" (which deliveries were late / on-time share), "price" (what price/rate did we pay), '
    '"compare" (which supplier is cheapest / best), "count" (how many orders), '
    '"max" (biggest / largest single order), "terms" (payment terms: advance, credit days), "other"; '
    '"period": one of "all", "this_year", "last_month", "this_month", "last_3_months"; '
    '"lang": "en", "hi", "mr" or "hinglish"; '
    '"item": the product the owner names, in their own words, or null if none; '
    '"supplier": the supplier the owner names, or null}.\n\nQuestion: '
)


def classify(q: str, today: date) -> dict:
    t0 = time.time()
    try:
        out = llm.chat_text(
            CLASSIFY + q, max_tokens=120, deadline_s=3, tag="ask-classify", call="ask-classify"
        )
        m = re.search(r"\{.*\}", out, re.DOTALL)
        d = json.loads(m.group(0)) if m else {}
        if d.get("intent") in {"latest", "total", "late", "price", "compare", "count", "max", "terms", "other"}:
            d["reader"] = "gemma-4-31B-it via SIE Serverless"
            kw = keyword_intent(q)
            if d["intent"] == "other" and kw != "other":
                d["intent"], d["reader"] = kw, d["reader"] + " + keywords"
            return d
    except (llm.ChatUnavailable, ValueError, KeyError) as e:
        llm.log_call(
            "ask-classify",
            llm.GEMMA,
            t0,
            "keywords (Serverless unavailable)",
            fallback=str(e)[:100],
        )
    return {
        "intent": keyword_intent(q),
        "period": _period_words(q),
        "lang": _lang(q),
        "reader": "keywords",
    }


def _lang(q: str) -> str:
    if re.search(r"[ऀ-ॿ]", q):
        return "mr" if re.search(r"किती|आम्ही|घेतले|शेवटचे|कधी|उशीर", q) else "hi"
    return (
        "hinglish"
        if re.search(r"\b(kab|kitna|kitne|kya|hai|sabse|sasta|liya|kaun|mein|ka|ki)\b", q.lower())
        else "en"
    )


def _period_words(q: str) -> str:
    low = q.lower()
    if re.search(r"this year|is saal|इस साल|ह्या वर्षी|yearly", low):
        return "this_year"
    if re.search(r"last month|pichle mahine|पिछले महीने|मागच्या महिन्यात", low):
        return "last_month"
    if re.search(r"this month|is mahine|इस महीने", low):
        return "this_month"
    return "all"


def period_range(name: str, today: date) -> tuple[str, str] | None:
    if name == "this_year":
        return f"{today.year}-01-01", today.isoformat()
    if name == "this_month":
        return today.replace(day=1).isoformat(), today.isoformat()
    if name == "last_month":
        end = today.replace(day=1) - timedelta(days=1)
        return end.replace(day=1).isoformat(), end.isoformat()
    if name == "last_3_months":
        return (today - timedelta(days=92)).isoformat(), today.isoformat()
    return None


# ---------------------------------------------------------------- the facts
def select(
    orders: list[dict],
    fam: str | None,
    brand: str | None,
    size: str | None,
    supplier: str | None,
    rng,
) -> list[dict]:
    rows = orders
    if fam:
        rows = [r for r in rows if r["family"] == fam]
    if brand:
        rows = [r for r in rows if brand in r["sku"]]
    if size:
        rows = [
            r for r in rows if re.search(rf"-{size}-|^{re.escape(r['family'])}-{size}\b", r["sku"])
        ]
    if supplier:
        rows = [r for r in rows if r["supplier_id"] == supplier]
    if rng:
        rows = [r for r in rows if rng[0] <= r["date"] <= rng[1]]
    return rows


def catalogue_items(world: Path) -> list[dict]:
    c = _j(Path(world) / "catalogue.json", [])
    return c.get("items", c) if isinstance(c, dict) else c


def select_skus(
    orders: list[dict], skus: list[str] | None, supplier: str | None, rng
) -> list[dict]:
    rows = orders
    if skus is not None:
        keep = set(skus)
        rows = [r for r in rows if r["sku"] in keep]
    if supplier:
        rows = [r for r in rows if r["supplier_id"] == supplier]
    if rng:
        rows = [r for r in rows if rng[0] <= r["date"] <= rng[1]]
    return rows


def _scope(fam, brand, size, supplier_name) -> str:
    parts = [
        brand.title() if brand else "",
        (size + " mm ") if size else "",
        FAMILY_NAME.get(fam, "") if fam else "purchases",
    ]
    s = " ".join(p for p in parts if p).strip()
    return s + (f" from {supplier_name}" if supplier_name else "")


def order_values(rows: list[dict]) -> tuple[dict[str, float], int]:
    """Value of each order in scope, and how many hold other items too. An order whose every line is in scope counts at
    its full total (GST, freight); otherwise only the in-scope lines with GST and no share of freight."""
    orders = {x["order_id"]: x for x in rows}
    per: dict[str, float] = {}
    partial = 0
    for oid, o in orders.items():
        mine = [x for x in rows if x["order_id"] == oid]
        if len(mine) >= o.get("order_lines", 1):
            per[oid] = float(o["order_total"] or 0)
        else:
            partial += 1
            per[oid] = sum(
                float(x["qty"] or 0) * float(x["rate"] or 0) * (1 + float(x.get("gst") or 0)) for x in mine
            )
    return per, partial


def terms_kind(t: str) -> str:
    low = (t or "").lower()
    return "advance" if "advance" in low else "credit" if "credit" in low else "other"


def compute(intent: str, rows: list[dict], scope: str) -> dict | None:
    """The facts for one intent, with the order rows used, in the order the answer uses them."""
    if not rows:
        return {"intent": intent, "empty": True, "scope": scope, "used": []}
    by_date = sorted(rows, key=lambda r: (r["date"], r["order_id"]), reverse=True)
    if intent == "latest":
        r = by_date[0]
        same = [x for x in by_date if x["order_id"] == r["order_id"]]
        return {"intent": intent, "scope": scope, "date": dmy(r["date"]), "supplier": r["supplier"],
                "lines": [f"{x['qty']:g} {x['unit']} {x['item']}" for x in same], "order_total": inr(r["order_total"]),
                "order_id": r["order_id"], "orders_matching": len({x["order_id"] for x in rows}), "used": [r["rec_id"]]}  # fmt: skip
    if intent == "total":
        orders = {x["order_id"]: x for x in rows}
        per, partial = order_values(rows)
        tot = sum(per.values())
        note = "includes GST" + (
            " and freight"
            if not partial
            else f"; {partial} order{'s' if partial != 1 else ''} also held other items, so only these lines are counted, without freight"
        )
        return {"intent": intent, "scope": scope, "orders": len(orders), "total": inr(tot), "total_value": round(tot, 2),
                "note": note, "from": dmy(min(x["date"] for x in rows)), "to": dmy(max(x["date"] for x in rows)),
                "used": [o["rec_id"] for o in sorted(orders.values(), key=lambda r: r["date"], reverse=True)]}  # fmt: skip
    if intent == "max":
        per, partial = order_values(rows)
        oid = max(per, key=lambda k: (per[k], k))
        mine = [x for x in rows if x["order_id"] == oid]
        return {"intent": intent, "scope": scope, "order_id": oid, "date": dmy(mine[0]["date"]), "supplier": mine[0]["supplier"],
                "value": inr(per[oid]), "value_amount": round(per[oid], 2), "lines": [f"{x['qty']:g} {x['unit']} {x['item']}" for x in mine],
                "orders_matching": len(per), "note": "includes GST" + ("" if partial else " and freight"), "used": [mine[0]["rec_id"]]}  # fmt: skip
    if intent == "terms":
        per_s: dict[str, dict[str, list[str]]] = {}
        for x in by_date:
            if x.get("terms"):
                kinds = per_s.setdefault(x["supplier"], {"advance": [], "credit": [], "other": []})
                if x["terms"] not in kinds[terms_kind(x["terms"])]:
                    kinds[terms_kind(x["terms"])].append(x["terms"])
        if not per_s:
            return {"intent": intent, "empty": True, "scope": scope, "used": []}
        names = sorted(per_s, key=lambda n: -sum(1 for x in rows if x["supplier"] == n))[:6]
        return {"intent": intent, "scope": scope, "suppliers": [{"supplier": n, **per_s[n]} for n in names],
                "used": [next(x["rec_id"] for x in by_date if x["supplier"] == n) for n in names]}  # fmt: skip
    if intent == "compare_items":
        by_sku: dict[str, dict[str, list[dict]]] = {}
        for x in rows:
            if x["rate"] is not None:
                by_sku.setdefault(x["sku"], {}).setdefault(x["supplier"], []).append(x)
        out = []
        for per_sup in by_sku.values():
            name, v = min(per_sup.items(), key=lambda kv: sum(r["rate"] for r in kv[1]) / len(kv[1]))
            last = max(v, key=lambda r: r["date"])
            out.append((last["item"], name, sum(r["rate"] for r in v) / len(v), last["unit"], last["rec_id"], len(per_sup)))
        out.sort(key=lambda t: t[0])
        return {"intent": intent, "scope": scope, "items": [{"item": i, "supplier": n, "avg_rate": inr(a), "unit": u, "suppliers_compared": k}
                for i, n, a, u, _, k in out[:8]], "note": "average rate paid per item before GST", "used": [t[4] for t in out[:8]]}  # fmt: skip
    if intent == "late":
        orders = {x["order_id"]: x for x in rows}
        known = [o for o in orders.values() if o["on_time"] is not None]
        late = sorted(
            (o for o in known if o["on_time"] is False), key=lambda r: r["date"], reverse=True
        )
        return {"intent": intent, "scope": scope, "orders": len(orders), "known": len(known), "late": len(late),
                "on_time": len(known) - len(late), "late_orders": [f"{o['order_id']} {o['supplier']} {dmy(o['date'])}" for o in late],
                "used": [o["rec_id"] for o in late] or [o["rec_id"] for o in list(orders.values())[:3]]}  # fmt: skip
    if intent == "price":
        rated = [x for x in by_date if x["rate"] is not None]
        if not rated:
            return {"intent": intent, "empty": True, "scope": scope, "used": []}
        r = rated[0]
        low = min(rated, key=lambda x: x["rate"])
        return {"intent": intent, "scope": scope, "latest_item": r["item"], "latest_rate": inr(r["rate"]), "unit": r["unit"],
                "latest_date": dmy(r["date"]), "supplier": r["supplier"], "lowest_rate": inr(low["rate"]),
                "lowest_item": low["item"], "lowest_supplier": low["supplier"], "lowest_date": dmy(low["date"]),
                "note": "rates are before GST", "used": [r["rec_id"]] + ([low["rec_id"]] if low["rec_id"] != r["rec_id"] else [])}  # fmt: skip
    if intent == "reliability":
        per_o: dict[str, dict[str, dict]] = {}
        for x in rows:
            per_o.setdefault(x["supplier"], {})[x["order_id"]] = x
        ranked = []
        for n, od in per_o.items():
            known = [o for o in od.values() if o["on_time"] is not None]
            ranked.append((-(sum(1 for o in known if o["on_time"]) / len(known)) if known else 0, -len(od), n, len(od), len(known), sum(1 for o in known if o["on_time"])))  # fmt: skip
        ranked.sort()
        return {"intent": intent, "scope": scope, "suppliers": [{"supplier": n, "orders": o, "on_time": f"{ot} of {k} on time" if k else "on-time not recorded"} for _, _, n, o, k, ot in ranked[:6]],
                "used": [max(per_o[n].values(), key=lambda x: x["date"])["rec_id"] for _, _, n, *_ in ranked[:6]]}  # fmt: skip
    if intent == "compare":
        per: dict[str, list[dict]] = {}
        for x in rows:
            if x["rate"] is not None:
                per.setdefault(x["supplier"], []).append(x)
        if not per:
            return {"intent": intent, "empty": True, "scope": scope, "used": []}
        ranked = sorted(
            ((sum(x["rate"] for x in v) / len(v), n, v) for n, v in per.items()), key=lambda t: t[0]
        )
        def on_time(v: list[dict]) -> str:
            seen = {x["order_id"]: x["on_time"] for x in v if x["on_time"] is not None}
            return f"{sum(1 for t in seen.values() if t)} of {len(seen)} on time" if seen else "on-time not recorded"

        return {"intent": intent, "scope": scope, "unit": ranked[0][2][0]["unit"],
                "ranking": [{"supplier": n, "avg_rate": inr(a), "orders": len({x["order_id"] for x in v}), "on_time": on_time(v)} for a, n, v in ranked],
                "note": "average rate paid before GST; only same-item orders are comparable, so check the item",
                "used": [max(v, key=lambda x: x["date"])["rec_id"] for _, _, v in ranked]}  # fmt: skip
    if intent == "count":
        ids = {x["order_id"] for x in rows}
        return {
            "intent": intent,
            "scope": scope,
            "orders": len(ids),
            "used": [x["rec_id"] for x in by_date if x["order_id"] in ids][:5],
        }
    return None


# ---------------------------------------------------------------- wording
def template(f: dict, lang: str) -> str:
    """The fallback sentence, written here, in the question's language."""
    sc = f["scope"]
    if f.get("empty"):
        return {
            "hi": f"{sc} का कोई ऑर्डर रिकॉर्ड में नहीं है।",
            "mr": f"{sc} ची कोणतीही ऑर्डर नोंदीत नाही.",
        }.get(lang, f"No order for {sc} on record.")
    i = f["intent"]
    if i == "latest":
        item = "; ".join(f["lines"])
        return {"hi": f"आखिरी बार {f['date']} को: {item}, {f['supplier']} से, {f['order_total']} (कुल)।",
                "mr": f"शेवटचे {f['date']} रोजी: {item}, {f['supplier']} कडून, {f['order_total']} (एकूण)."}.get(
            lang, f"Last on {f['date']}: {item} from {f['supplier']}, order total {f['order_total']}.")  # fmt: skip
    if i == "total":
        return {"hi": f"{sc} पर कुल {f['total']} ({f['orders']} ऑर्डर, {f['from']} से {f['to']})।",
                "mr": f"{sc} वर एकूण {f['total']} ({f['orders']} ऑर्डर, {f['from']} ते {f['to']})."}.get(
            lang, f"{sc.capitalize()}: {f['total']} over {f['orders']} orders ({f['from']} to {f['to']}), GST and freight included.")  # fmt: skip
    if i == "late":
        if not f["late"]:
            return {"hi": f"कोई देरी नहीं: {f['known']} में से सब समय पर।", "mr": f"उशीर नाही: {f['known']} पैकी सर्व वेळेवर."}.get(
                lang, f"None late: all {f['known']} known deliveries were on time.")  # fmt: skip
        return {"hi": f"{f['late']} ऑर्डर देर से: " + ", ".join(f["late_orders"]) + "।",
                "mr": f"{f['late']} ऑर्डर उशिरा: " + ", ".join(f["late_orders"]) + "."}.get(
            lang, f"{f['late']} of {f['known']} deliveries were late: " + ", ".join(f["late_orders"]) + ".")  # fmt: skip
    if i == "price":
        return {"hi": f"आखिरी भाव {f['latest_rate']}/{f['unit']} ({f['latest_item']}, {f['supplier']}, {f['latest_date']}); सबसे कम {f['lowest_rate']}।",
                "mr": f"शेवटचा दर {f['latest_rate']}/{f['unit']} ({f['latest_item']}, {f['supplier']}, {f['latest_date']}); सर्वात कमी {f['lowest_rate']}."}.get(
            lang, f"Last paid {f['latest_rate']} per {f['unit']} ({f['latest_item']}, {f['supplier']}, {f['latest_date']}); lowest {f['lowest_rate']} ({f['lowest_supplier']}, {f['lowest_date']}), before GST.")  # fmt: skip
    if i == "compare":
        top = f["ranking"][0]
        rest = "; ".join(f"{r['supplier']} {r['avg_rate']}" for r in f["ranking"][1:3])
        if f.get("opinion"):
            facts = "; ".join(f"{r['supplier']}: average {r['avg_rate']} per {f['unit']} before GST, {r['on_time']}" for r in f["ranking"][:4])
            return {"hi": "कौन बेहतर है यह आपका फ़ैसला है। तथ्य: " + facts + "।",
                    "mr": "कोण चांगला हे तुमचा निर्णय आहे. तथ्ये: " + facts + "."}.get(
                lang, "Which is best is your call; here are the facts. " + facts + ".")  # fmt: skip
        return {"hi": f"सबसे सस्ता {top['supplier']}, औसत {top['avg_rate']}/{f['unit']}" + (f"; बाकी: {rest}" if rest else "") + "।",
                "mr": f"सर्वात स्वस्त {top['supplier']}, सरासरी {top['avg_rate']}/{f['unit']}" + (f"; इतर: {rest}" if rest else "") + "."}.get(
            lang, f"Cheapest: {top['supplier']}, average {top['avg_rate']} per {f['unit']} before GST" + (f"; next: {rest}" if rest else "") + ".")  # fmt: skip
    if i == "reliability":
        facts = "; ".join(f"{r['supplier']}: {r['on_time']} ({r['orders']} orders)" for r in f["suppliers"])
        return {"hi": "कौन भरोसेमंद है यह आपका फ़ैसला है। तथ्य: " + facts + "।",
                "mr": "कोण विश्वासार्ह हे तुमचा निर्णय आहे. तथ्ये: " + facts + "."}.get(
            lang, "Who is most reliable is your call; here are the facts. " + facts + ".")  # fmt: skip
    if i == "max":
        item = "; ".join(f["lines"])
        return {"hi": f"सबसे बड़ा ऑर्डर {f['date']} को, {f['supplier']} से: {f['value']} ({item})।",
                "mr": f"सर्वात मोठी ऑर्डर {f['date']} रोजी, {f['supplier']} कडून: {f['value']} ({item})."}.get(
            lang, f"Biggest single order: {f['value']} on {f['date']} from {f['supplier']} ({item}), {f['note']}.")  # fmt: skip
    if i == "terms":
        def one(r: dict) -> str:
            parts = []
            if r["advance"]:
                parts.append("advance: " + ", ".join(r["advance"]))
            if r["credit"]:
                parts.append("credit: " + ", ".join(r["credit"]))
            if r["other"]:
                parts.append("otherwise: " + ", ".join(r["other"]))
            return f"{r['supplier']} - " + "; ".join(parts)
        return "Payment terms seen on past orders. " + ". ".join(one(r) for r in f["suppliers"]) + "."
    if i == "compare_items":
        lst = "; ".join(f"{r['item']}: {r['supplier']} {r['avg_rate']}/{r['unit']}" for r in f["items"])
        return "Cheapest supplier per item (average rate paid, before GST): " + lst + "."
    if i == "count":
        return {"hi": f"{sc}: {f['orders']} ऑर्डर।", "mr": f"{sc}: {f['orders']} ऑर्डर."}.get(
            lang, f"{f['orders']} orders for {sc}."
        )
    return ""


def scope_sentence(note: str, lang: str) -> str:
    return {
        "hi": f"(दायरा: {note})",
        "mr": f"(व्याप्ती: {note})",
        "hinglish": f"(Scope: {note})",
    }.get(lang, f"(Scope: {note}.)")


def semantic_scope(phrase: str, world: Path, items: list[dict]):
    """The catalogue's own words did not name it ("steel", "सीमेंट"): ask Gemma which of the catalogue's families the
    phrase means. It sees one family code with example names per line and answers with codes or none; only a code
    that exists in the catalogue is used. Returns (Scope | None, did-you-mean names)."""
    fams: dict[str, list[str]] = {}
    for it in items:
        fams.setdefault(it["sku"].split("-")[0], []).append(it["name"])
    listing = "\n".join(
        f"{f}: " + "; ".join(n[:40] for n in names[:3]) for f, names in fams.items()
    )
    try:
        out = llm.chat_text(
            "A small business owner in India asked about a product. Which of these catalogue families (code: example items) does "
            f'the product "{phrase}" belong to? It may be written in English, Hinglish, Hindi or Marathi. Answer with the family '
            "codes separated by spaces, most likely first. The product must BE one of the family's items, or a common name or translation of one (steel bars = TMT bars; सीमेंट = cement). A different product from the same trade does not count (a granite slab is not a tile, glass is not a tile): answer NONE for it, and for anything not in this catalogue.\n\n"
            f"{listing}\n\nProduct: {phrase}\nCodes:",
            max_tokens=20, deadline_s=4, tag="ask-family", call="ask-family",
        )  # fmt: skip
    except llm.ChatUnavailable:
        return None, []
    codes = [c for c in re.findall(r"[A-Z]+", out.upper()) if c in fams]
    if not codes:
        return None, []
    codes = codes[
        :1
    ]  # the best family only: a wider guess would add things the owner did not ask about
    skus = [i["sku"] for i in items if i["sku"].split("-")[0] in codes]
    names = {i["sku"]: i["name"] for i in items}
    return ask_scope.Scope(skus, f"{phrase} ({'/'.join(codes)})", "semantic match", codes[0]), [
        names[k] for k in skus[:3]
    ]


def which_names(scope, orders: list[dict], items: list[dict]) -> list[str]:
    names = {i["sku"]: i["name"] for i in items}
    seen = {r["sku"] for r in orders}
    return [names[k] for k in scope.skus if k in seen][:6] if scope else []


def decline(kind: str, phrase: str, seen: list[str], lang: str) -> str:
    """Nothing in the history fits what was asked: say so and offer what is there, never a wider answer."""
    have = ", ".join(seen[:6])
    if kind == "unknown":
        return {
            "hi": f"आपकी खरीद में '{phrase}' नहीं दिखता।"
            + (f" आपने ये खरीदा है: {have}।" if have else ""),
            "mr": f"तुमच्या खरेदीत '{phrase}' दिसत नाही."
            + (f" तुम्ही हे घेतले आहे: {have}." if have else ""),
            "hinglish": f"Aapki purchases mein '{phrase}' nahi dikh raha."
            + (f" Aapne ye liya hai: {have}." if have else ""),
        }.get(
            lang,
            f"I don't see {phrase} in your purchases."
            + (f" You have bought: {have}. Did you mean one of these?" if have else ""),
        )
    if kind == "future":
        return {
            "hi": "मेरे पास सिर्फ़ पुराने ऑर्डर का रिकॉर्ड है; आगे का भाव मैं नहीं बता सकता। पिछला भाव पूछिए तो बताता हूँ।",
            "mr": "माझ्याकडे फक्त जुन्या ऑर्डरची नोंद आहे; पुढचा भाव मी सांगू शकत नाही. मागचा भाव विचारा.",
            "hinglish": "Mere paas sirf purane orders ka record hai; aage ka bhav main nahi bata sakta. Pichla bhav puchhiye to bata deta hoon.",
        }.get(lang, "I only have your past orders, so I can't say what a future price will be. I can tell you what you paid before.")
    if kind == "period":
        return {
            "hi": f"मैं '{phrase}' वाली अवधि तय नहीं कर पाया। महीने का नाम या तारीख बताइए।",
            "mr": f"मी '{phrase}' हा कालावधी ठरवू शकलो नाही. महिन्याचे नाव किंवा तारीख सांगा.",
            "hinglish": f"Main '{phrase}' wali period tay nahi kar paya. Mahine ka naam ya date bataiye.",
        }.get(lang, f"I couldn't pin down the period '{phrase}'. Name a month or give dates.")
    if kind == "supplier":
        return {
            "hi": f"'{phrase}' नाम का सप्लायर मुझे रिकॉर्ड में नहीं मिला।" + (f" आपके सप्लायर: {have}।" if have else ""),
            "mr": f"'{phrase}' नावाचा सप्लायर मला नोंदीत सापडला नाही." + (f" तुमचे सप्लायर: {have}." if have else ""),
            "hinglish": f"'{phrase}' naam ka supplier mujhe record mein nahi mila." + (f" Aapke suppliers: {have}." if have else ""),
        }.get(lang, f"I couldn't match the supplier '{phrase}' to your records." + (f" Your suppliers include: {have}." if have else ""))
    if kind == "approx":
        return {
            "hi": "मैं इसे ठीक-ठीक नहीं निकाल सकता; सबसे नज़दीकी रिकॉर्ड ये हैं: " + have,
            "mr": "मी हे अचूक काढू शकत नाही; सर्वात जवळचे रेकॉर्ड हे आहेत: " + have,
            "hinglish": "Main ise exactly nahi nikal sakta; sabse paas ke records ye hain: " + have,
        }.get(lang, "I can't compute that exactly; here are the closest records: " + have)
    if kind == "unbought":
        return {
            "hi": f"{phrase} का कोई ऑर्डर रिकॉर्ड में नहीं है।",
            "mr": f"{phrase} ची कोणतीही ऑर्डर नोंदीत नाही.",
            "hinglish": f"{phrase} ka koi order record mein nahi hai.",
        }.get(lang, f"No order for {phrase} on record.")
    return {  # "which": the scope covers several items that cannot be compared or priced together
        "hi": f"{phrase}: कौन सा? " + have,
        "mr": f"{phrase}: कोणता? " + have,
        "hinglish": f"{phrase}: kaun sa? " + have,
    }.get(lang, f"Which {phrase}? You have bought: {have}.")


_NUM = re.compile(r"\d[\d,]*(?:\.\d+)?")
_CITE = re.compile(r"\[(\d+(?:\s*,\s*\d+)*)\]")


def _allowed(f: dict, recs: list[dict]) -> set[str]:
    out: set[str] = set()
    blob = (
        json.dumps(f, ensure_ascii=False)
        + " "
        + " ".join(json.dumps(r, ensure_ascii=False) for r in recs)
    )
    for n in _NUM.findall(blob):
        out.add(n.replace(",", "").rstrip("."))
    return out


def word(q: str, f: dict, recs: list[dict], lang: str) -> tuple[list[dict], list[dict], str]:
    """Gemma words the computed facts; each sentence is kept only if it cites a record used and every number in it
    is in the facts or those records. Falls back to the template. Returns (sentences, dropped, reader)."""
    t0 = time.time()
    numbered = "\n".join(f"[{i}] {r['text']}" for i, r in enumerate(recs, 1))
    prompt = (
        "You answer a small business owner's question about their purchases. The facts below were computed by code: "
        "use them exactly, never calculate or change a number or a date. Answer FIRST (the date, the sum, the supplier), "
        f"in 1 or 2 complete short sentences (not a list of values), in {LANG_NAME.get(lang, 'the language of the question')}. Write dates and money exactly as in the facts. "
        "End each sentence with the record numbers it rests on, like [1].\n\n"
        f"Facts: {json.dumps({k: v for k, v in f.items() if k != 'used'}, ensure_ascii=False)}\n\nRecords:\n{numbered}\n\n"
        f"Question: {q}\nAnswer:"
    )
    try:
        text = llm.chat_text(prompt, max_tokens=250, deadline_s=6, tag="ask-word", call="ask-word")
    except llm.ChatUnavailable as e:
        llm.log_call(
            "ask-word", llm.GEMMA, t0, "template (Serverless unavailable)", fallback=str(e)[:100]
        )
        return (
            [{"text": template(f, lang), "cites": [r["rec_id"] for r in recs[:1]]}],
            [],
            "template",
        )
    ok_nums = _allowed(f, recs)
    kept, dropped = [], []
    for sent in re.split(r"(?<=[.!?।\]])\s+", text.strip()):
        if not sent.strip():
            continue
        cites = sorted({int(n) for g in _CITE.findall(sent) for n in re.split(r"\s*,\s*", g)})
        body = _CITE.sub("", sent).strip()
        bad = [
            n
            for n in _NUM.findall(body)
            if n.replace(",", "").rstrip(".") not in ok_nums or re.search(r"\.\d", n)
        ]  # paise are never shown
        if len(re.sub(r"[\W\d_]+", "", body)) < 4:
            dropped.append({"text": sent, "why": "no words, only citations or numbers"})
        elif not cites or any(c < 1 or c > len(recs) for c in cites):
            dropped.append({"text": sent, "why": "no valid citation"})
        elif bad:
            dropped.append({"text": sent, "why": f"numbers not in the facts: {bad}"})
        else:
            kept.append({"text": body, "cites": [recs[c - 1]["rec_id"] for c in cites]})
    must = {"latest": f.get("date"), "total": f.get("total"), "price": f.get("latest_rate"), "count": str(f.get("orders")),
            "compare": (f.get("ranking") or [{}])[0].get("supplier"), "late": f.get("late_orders", [""])[0].split(" ", 1)[-1][:6] if f.get("late") else None}.get(f["intent"])  # fmt: skip
    joined = " ".join(k["text"] for k in kept)
    if kept and (not must or must in joined or must.replace(",", "") in joined.replace(",", "")):
        return kept, dropped, "gemma-4-31B-it via SIE Serverless"
    dropped = (
        dropped + [{"text": joined, "why": f"the key figure {must!r} is missing"}]
        if kept
        else dropped
    )
    kept = []
    if kept:
        return kept, dropped, "gemma-4-31B-it via SIE Serverless"
    return (
        [{"text": template(f, lang), "cites": [r["rec_id"] for r in recs[:1]]}],
        dropped,
        "template (model sentence failed the check)",
    )


# ---------------------------------------------------------------- entry point
def answer_facts(
    question: str,
    world: Path,
    today: date | None = None,
    extra_orders: list[dict] | None = None,
    record_text=None,
) -> dict | None:
    """The structured answer, or None when the question is not one of the structured intents (the caller then
    uses retrieval). `record_text(rec_id) -> {"text","meta"}` supplies the records the console shows."""
    today = today or date.today()
    q = question.strip()
    orders = load_orders(world, extra_orders)
    cl = classify(q, today)
    intent, lang = cl["intent"], cl.get("lang") or _lang(q)
    low_q = q.lower()
    asks_opinion = bool(OPINION.search(low_q))
    if asks_opinion and intent in ("compare", "late", "other", "price", "count", "total", "latest"):
        intent = "compare"  # "most reliable", "trust", "best": facts per supplier and the owner's call, not a verdict
    elif re.search(INTENT_WORDS["late"], low_q) and intent in ("count", "latest", "total", "price", "other"):
        intent = "late"  # "how many orders arrived late": the late filter, not all orders
    if intent == "other":
        return None
    items = catalogue_items(world)
    vocab = {
        t for it in items for t in ask_scope.toks(" ".join([it["name"], *it.get("aliases", [])]))
    } | {ask_scope.stem(t) for it in items for t in ask_scope.toks(it["name"])}
    sup = find_supplier(q, orders, vocab, cl.get("supplier"))
    phrase = (cl.get("item") or "").strip() or None
    scope = ask_scope.resolve(ask_scope.translate(_without_supplier(q, orders, sup)), items) if items else None
    if scope is None and sup and phrase and items:
        scope = ask_scope.resolve(phrase, items)
    rng, bad_period = ask_guard.parse_period(q, today)
    if rng is None and bad_period is None:
        rng = period_range(cl.get("period") or _period_words(q), today)
    bought = {r["sku"] for r in orders}
    seen = ask_scope.families_bought(items, bought) if items else []
    base = {
        "question": q,
        "intent": intent,
        "lang": lang,
        "classified_by": cl["reader"],
        "hits": [],
        "dropped": [],
    }

    def declined(kind: str, what: str, reader: str) -> dict:
        txt = decline(
            kind, what, seen if kind != "which" else which_names(scope, orders, items), lang
        )
        return base | {"facts": {"intent": intent, "declined": kind, "scope": what}, "computed": None,
                       "sentences": [{"text": txt, "cites": []}], "reader": reader}  # fmt: skip

    if ask_guard.future_cue(q):
        return declined("future", "", "decline: a forecast, not a record")
    if bad_period:
        return declined("period", bad_period, "decline: the period was not resolved")
    sup_phrase = (cl.get("supplier") or "").strip()
    if (
        sup is None
        and len(sup_phrase) >= 3
        and sup_phrase.lower() not in {"supplier", "suppliers", "vendor", "vendors", "none", "null", "any", "all", "the supplier"}
        and not (phrase and sup_phrase.lower() in phrase.lower())
        and not any(t in vocab for t in ask_scope.toks(sup_phrase))
    ):  # a supplier was named and does not match any: never answer for all of them
        names = sorted({r["supplier"] for r in orders})
        return base | {"facts": {"intent": intent, "declined": "supplier", "scope": sup_phrase}, "computed": None,
                       "sentences": [{"text": decline("supplier", sup_phrase, names[:6], lang), "cites": []}],
                       "reader": "decline: supplier not matched"}  # fmt: skip
    near: list[str] = []
    semantic_used = False
    if (
        scope is None
        and phrase
        and not sup
        and os.environ.get("MOLBHAV_ASK_SEMANTIC", "on") == "on"
    ):
        scope, near = semantic_scope(
            phrase, world, items
        )  # "steel" -> the TMT bars; far from everything -> None
        seen = near or seen
        semantic_used = scope is not None
    if scope is None and phrase and intent != "late" and not sup:
        return declined("unknown", phrase, "decline: the item is not in the catalogue")
    if scope is None and intent in ("latest", "price") and not sup:
        return declined("unknown", phrase or "that", "decline: no item named")
    if scope is not None and intent == "compare" and len(scope.skus) > 1:
        means: dict[str, list[float]] = {}
        for r in orders:
            if r["sku"] in scope.skus and r["rate"]:
                means.setdefault(r["sku"], []).append(float(r["rate"]))
        avg = [sum(v) / len(v) for v in means.values()]
        if (
            len(avg) > 1 and max(avg) / min(avg) > 1.5
        ):  # sizes or grades that differ this much in price cannot be ranked together
            intent = "compare_items"  # items too far apart in price to rank together: one line per item
        else:
            scope.notes.append("compared across " + str(len(means)) + " items of similar price")
    if intent == "compare" and asks_opinion and scope is None:
        intent = "reliability"  # no item named: price across different items means nothing, so on-time and orders only
    rows = select_skus(orders, scope.skus if scope else None, sup, rng)
    sup_name = next((r["supplier"] for r in orders if r["supplier_id"] == sup), None)
    label = (scope.label if scope else "purchases") + (f" from {sup_name}" if sup_name else "")
    if scope is not None and not select_skus(orders, scope.skus, None, None):
        return declined("unbought", label, "decline: never bought")
    if semantic_used and rows:  # the scope came from a model's guess, not the catalogue: records, no figure
        close = sorted(rows, key=lambda r: (r["date"], r["order_id"]), reverse=True)[:3]
        lines = [f"{dmy(r['date'])} {r['supplier']}: {r['qty']:g} {r['unit']} {r['item']}" for r in close]
        return base | {"facts": {"intent": intent, "declined": "approx", "scope": label}, "computed": None,
                       "sentences": [{"text": decline("approx", label, ["; ".join(lines)], lang), "cites": [r["rec_id"] for r in close]}],
                       "hits": [{"rec_id": r["rec_id"], "text": f"Purchase {r['rec_id'][3:]} on {dmy(r['date'])} from {r['supplier']}: {r['qty']:g} {r['unit']} {r['item']}", "meta": {}} for r in close],
                       "reader": "records only: scope came from the model fallback"}  # fmt: skip
    n_orders = len({r["order_id"] for r in rows})
    f = compute(intent, rows, label + (f" ({rng[0]} to {rng[1]})" if rng else ""))
    if f is None:
        return None
    if intent == "compare" and asks_opinion:
        f["opinion"] = True
    f["scope_note"] = (
        f"all {len({r['order_id'] for r in orders})} orders"
        if scope is None and not sup and not rng
        else f"{label}: {n_orders} order{'s' if n_orders != 1 else ''}"
    )
    by_id = {r["rec_id"]: r for r in rows}
    recs = []
    for rid in f["used"]:
        base = by_id.get(rid) or next((r for r in orders if r["rec_id"] == rid), None)
        shown = record_text(rid) if record_text else None
        recs.append({"rec_id": rid, "text": (shown or {}).get("text") or (f"Purchase {rid[3:]} on {dmy(base['date'])} from {base['supplier']}: "
                     f"{base['qty']:g} {base['unit']} {base['item']}, total {inr(base['order_total'])}" if base else rid),
                     "meta": (shown or {}).get("meta") or {}})  # fmt: skip
    sentences, dropped, reader = (
        ([{"text": template(f, lang), "cites": []}], [], "template")
        if f.get("empty") or not recs
        else ([{"text": template(f, lang), "cites": [r["rec_id"] for r in recs[:1]]}], [], "template (code-written list)")
        if intent in ("terms", "compare_items", "reliability", "late") or f.get("opinion")
        else word(q, f, recs, lang)
    )
    if sentences and not f.get("empty"):
        sentences = [*sentences, {"text": scope_sentence(f["scope_note"], lang), "cites": []}]
    return {"question": q, "intent": "compare" if intent == "compare_items" else intent, "lang": lang, "facts": {k: v for k, v in f.items() if k != "used"},
            "sentences": sentences, "dropped": dropped, "computed": {"intent": f["intent"], "scope": f["scope"], **({"total": f.get("total_value"), "orders": f.get("orders")} if intent == "total" else {})},
            "hits": recs, "reader": reader, "classified_by": cl["reader"]}  # fmt: skip
