"""Offline claim audit (rule 4) over run.db files, read-only: every claim of every outgoing message against the records in that db.
    uv run python dev/claims-audit/audit.py <dir-or-run.db> ... > dev/claims-audit/out.json
Checks per message_out event: claim text is in the message; quantity = the requirement at that time (or a size in the item name);
date = need-by; own_offer = a rate our own decision on that thread named; competing_price / other cite a quote line whose rate
(or its per-kg/per-tonne equivalent) is the value, from another supplier for competing; every digit in the text (Devanagari and
Arabic digits both) is covered by a claim, the item name, the site or the date; a competitor mentioned with no competing_price claim."""
import contextlib
import json
import re
import sqlite3
import sys
from pathlib import Path

NUM = re.compile(r"\d[\d,]*(?:\.\d+)?")
DEV = str.maketrans("०१२३४५६७८९", "0123456789")
MONTHS = {"dec": 12, "december": 12, "डिसेंबर": 12, "दिसंबर": 12, "दिसम्बर": 12}


def ctx_qty0(ctx, ch):
    return ch['before'].get('qty')


def nums(s):
    out = []
    for m in NUM.findall(str(s or "").translate(DEV)):
        try:
            out.append(float(m.replace(",", "")))
        except ValueError:
            pass
    return out


def context(root):
    """Item names, sites, quantities, need-bys, owner text, decision rates and quote lines from every db / request.json under the run."""
    ctx = {"names": [], "sites": [], "texts": [], "qty": set(), "need": set(), "skus": set(), "offers": {}, "quotes": {}}
    for rf in [root / "request.json", *root.rglob("request.json")]:
        if not rf.exists():
            continue
        r = json.loads(rf.read_text())
        for it in ([r.get("item")] if r.get("item") else []) + list(r.get("items") or []):
            if it:
                ctx["names"].append(it.get("name") or ""); ctx["skus"].add(it.get("sku"))
                if it.get("qty") is not None:
                    ctx["qty"].add(float(it["qty"]))
        if r.get("qty") is not None:
            ctx["qty"].add(float(r["qty"]))
        ctx["sites"].append(r.get("site") or ""); ctx["texts"].append(r.get("text") or ""); ctx["need"].add(r.get("need_by"))
    try:
        from molbhav.world.loaders import load_catalogue

        cat = {i.sku: i for i in load_catalogue()}
        ctx["names"] += [cat[k].name for k in ctx["skus"] if k in cat]
    except Exception as exc:  # noqa: BLE001
        print("catalogue not loaded:", exc, file=sys.stderr)
    for d in [root / "run.db", *root.rglob("run.db")]:
        if not d.exists():
            continue
        c = sqlite3.connect(f"file:{d}?mode=ro", uri=True)
        for (rq_,) in c.execute("select requirement from runs"):
            with contextlib.suppress(Exception):
                ctx["sites"].append(json.loads(rq_).get("site") or "")
        for th, reason in c.execute("select thread_id, reason from decisions"):
            ctx["offers"].setdefault(th, []).extend(nums(reason))
        for qid, sup, b in c.execute("select quote_line_id, supplier_id, body from quote_lines"):
            b = json.loads(b); ctx["quotes"][qid] = (sup, b)
            ctx["offers"].setdefault(b.get("thread_id") or "", []).append(b.get("rate"))
        for th, qid, b in c.execute("select thread_id, quote_line_id, body from quote_lines"):
            ctx["offers"].setdefault(th, []).append(json.loads(b).get("rate"))
        for (b,) in c.execute("select body from events where kind='quote'"):
            b = json.loads(b); ctx["quotes"].setdefault(b["quote_line_id"], (b["supplier_id"], b))
        for (b,) in c.execute("select body from events where kind='message_in'"):
            pass
    return ctx


def audit_db(path, ctx):
    c = sqlite3.connect(f"file:{path}?mode=ro", uri=True)
    item_name = " ".join(ctx["names"])
    site = " ".join(ctx["sites"] + ctx["texts"])
    qty, need = None, next(iter(ctx["need"] - {None}), None)
    changes = [(e[0], json.loads(e[1])) for e in c.execute("select id, body from events where kind='requirement_changed' order by id")]
    ql, offers = ctx["quotes"], ctx["offers"]
    findings, n_msgs, n_claims = [], 0, 0
    for eid, body in c.execute("select id, body from events where kind='message_out' order by id"):
        e = json.loads(body)
        n_msgs += 1
        q_now, need_now = ctx["qty"], need
        for cid, ch in changes:
            if cid < eid:
                q_now = {ch["after"].get("qty", 0)} | (ctx["qty"] - {ctx_qty0(ctx, ch)}); need_now = ch["after"].get("need_by", need_now)
        text, claims = e.get("text") or "", e.get("claims") or []
        tag = {"event": eid, "out_id": e.get("out_id"), "supplier": e.get("supplier_id"), "lang": e.get("lang"), "purpose": e.get("purpose"),
               "status": e.get("status"), "text": text[:160]}

        def bad(msg, t=tag):
            findings.append({**t, "problem": msg})

        accounted = nums(item_name) + nums(site)
        for cl in claims:
            n_claims += 1
            kind, val, rec, ct = cl.get("kind"), cl.get("value"), cl.get("record_id"), cl.get("text", "")
            if ct and ct not in text:
                bad(f"claim text not in message: {ct!r}")
            if cl.get("supported") is not True:
                bad(f"{kind} claim {val} flagged unsupported on the event")
            v = nums(val)[0] if nums(val) else None
            if kind == "quantity" and not (ct and ct.lower() in item_name.lower()):
                if v is None or not any(abs(v - float(x)) <= 0.01 for x in q_now):
                    bad(f"quantity {val} is not the requirement {q_now}")
            elif kind == "date" and val not in ctx["need"] | {need_now}:
                bad(f"date {val} is not the need-by {need_now}")
            elif kind == "own_offer":
                if v is None or not any(abs(v - x) <= 1.0 for x in offers.get(e.get("thread_id"), []) if x is not None):
                    bad(f"own_offer {val} is in no decision of ours on this thread (rates named: {sorted({x for x in offers.get(e.get('thread_id'), []) if x is not None})[:6]})")
                if rec and rec != f"limit:{rec.split(':')[-1]}" or (rec and rec.split(":")[-1] not in ctx["skus"]):
                    bad(f"own_offer cites {rec}")
            elif kind in ("competing_price", "other") and rec:
                row = ql.get(rec)
                if row is None:
                    bad(f"{kind} {val} cites {rec}, not a quote line in this db")
                else:
                    sup, qb = row
                    r = qb.get("rate")
                    ok = v is not None and r is not None and any(abs(v - r * f) <= 0.5 for f in (1, 1000, 0.001))
                    if not ok:
                        bad(f"{kind} {val} cites {rec} whose rate is {r} {qb.get('rate_unit')}")
                    if kind == "competing_price" and sup == e.get("supplier_id"):
                        bad(f"competing price cites the addressee's own line {rec}")
            elif kind == "competing_price":
                bad(f"competing_price {val} has no record_id")
            accounted += nums(val) + nums(ct)
            if kind == "date" and isinstance(val, str):
                accounted += nums(val)
        for n in nums(text):
            if not any(abs(n - a) <= 0.01 for a in accounted):
                bad(f"number {n:g} in the text is not backed by any claim")
        if re.search(r"another (supplier|quote|buyer)|aur quote|dusra|दुसऱ|दूसरे|इतर|दुसरा", text, re.I) and not any(cl.get("kind") == "competing_price" for cl in claims):
            bad("mentions a competitor with no competing_price claim")
    return {"db": str(path), "messages": n_msgs, "claims": n_claims, "by_lang": {}, "findings": findings}


def main(argv):
    out = []
    for a in argv:
        p = Path(a).expanduser()
        roots = [p] if (p / "run.db").exists() else sorted({d.parent for d in p.rglob("run.db") if "items" not in d.parts})
        for root in roots:
            ctx = context(root)
            out += [audit_db(d, ctx) for d in [root / "run.db"] + sorted(root.rglob("items/*/run.db"))]
    for r in out:
        langs = {}
        # per-language message counts for the report
        c = sqlite3.connect(f"file:{r['db']}?mode=ro", uri=True)
        for (b,) in c.execute("select body from events where kind='message_out'"):
            l = json.loads(b).get("lang")
            langs[l] = langs.get(l, 0) + 1
        r["by_lang"] = langs
    print(json.dumps(out, indent=1, ensure_ascii=False))


if __name__ == "__main__":
    main(sys.argv[1:])
