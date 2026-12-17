"""Scan app/live runs (run.db) for a PO that disagrees with the accept sent: the approved PO is read from the
`approval_needed` event of the approved ref (and po.json if its po_id matches), the accept is the last `accept` message
actually `sent` (outbound table) to the PO's supplier, evidence from `message_in` events. Uses `judge.po_accept_core`.

molbhav eval po-accept-app --out bench/results/po-accept-app-<date> [--dir <root> ...]"""

from __future__ import annotations

import collections
import glob
import json
import sqlite3
from pathlib import Path

from molbhav.eval.judge import po_accept_core

HOME = Path.home()
DEFAULT = [
    str(HOME / ".cache/molbhav/*/live*"),
    str(HOME / ".cache/molbhav/fh48/**"),
    str(HOME / ".cache/molbhav/trial-*/**"),
    str(HOME / ".cache/molbhav/rehearse/**"),
    "world/cache/fw30*/**",
]


def _jl(x):
    try:
        return json.loads(x)
    except (TypeError, ValueError):
        return {}


def _stamp_problems(po: dict, ref: str, outs: dict) -> list[str]:
    """FA51 stamps (po_id, rate, qty, landed_per_unit) on the sent accept to the PO's supplier against the approved PO.
    An accept with no stamps at all is `accept_unstamped` (a run from before FA51), a wrong stamp is a mismatch."""
    mine = [d for d in outs.values() if d.get("supplier_id") == po.get("supplier_id")]
    if not mine:
        return []
    d = mine[-1]
    if not any(k in d for k in ("po_id", "rate", "qty", "landed_per_unit")):
        return ["accept_unstamped: the sent accept carries no po_id/rate/qty/landed stamps"]
    ln = (po.get("lines") or [{}])[0]
    want = {
        "po_id": ref,
        "rate": ln.get("supplier_rate", ln.get("rate")),
        "qty": ln.get("qty"),
        "landed_per_unit": ln.get("landed_per_unit"),
    }
    out = []
    for k, w in want.items():
        g = d.get(k)
        if k == "rate" and isinstance(g, str):  # the stamp may be formatted text ("1,234.50")
            try:
                g = float(g.replace(",", ""))
            except ValueError:
                pass
        ok = (
            g == w
            if isinstance(w, str) or w is None or g is None
            else (isinstance(g, (int, float)) and abs(float(g) - float(w)) <= 0.011)
        )
        if not ok:
            out.append(f"accept_stamp_mismatch: {k} stamped {g!r}, approved PO has {w!r}")
    return out


def _resend_problems(c: sqlite3.Connection) -> list[str]:
    """A withdrawn accept must never be sent: no `withdrawn` outbound row with a sent copy (messages table or a
    message_out event with status sent), and no out_id sent twice (a resume re-sending)."""
    out = []
    wd = {r[0] for r in c.execute("select out_id from outbound where status='withdrawn'")}
    sent_n = collections.Counter(
        r[0] for r in c.execute("select msg_id from messages where direction='out'")
    )
    ev_n: collections.Counter = collections.Counter()
    for (b,) in c.execute("select body from events where kind='message_out'"):
        d = _jl(b)
        if d.get("status") == "sent" and d.get("out_id"):
            ev_n[d["out_id"]] += 1
    for oid in sorted(wd):
        if sent_n[oid] or ev_n[oid]:
            out.append(f"withdrawn_accept_sent: {oid} is withdrawn but a sent copy exists")
    for oid, n in sent_n.items():
        if n > 1:
            out.append(f"message_sent_twice: {oid} x{n} (messages table)")
    return out


def check_db(db: Path) -> tuple[str, list[str], dict]:
    """(status, problems, info); status: checked | no_approved_po | no_accept_sent | error"""
    try:
        c = sqlite3.connect(f"file:{db}?mode=ro", uri=True)
        nb = sum(
            1
            for (b,) in c.execute("select body from events where kind='decision'")
            if _jl(b).get("action") == "po_blocked"
        )
        appr = c.execute(
            "select ref from approvals where kind='po' and decision='approve' order by ts"
        ).fetchall()
        if not appr:
            return "no_approved_po", [], {"blocked": nb}
        ref = appr[-1][0]
        po = None
        for (b,) in c.execute(
            "select body from events where kind='approval_needed' and ref=? order by id", (ref,)
        ):
            po = _jl(b).get("po") or po
        pj = db.parent / "po.json"
        if pj.exists() and _jl(pj.read_text()).get("po_id") == ref:
            po = _jl(pj.read_text())  # the PO as saved after approval
        if not po:
            return "error", ["approved ref has no PO body"], {}
        sent = {r[0] for r in c.execute("select out_id from outbound where status='sent'")}
        outs: dict[str, dict] = {}
        for _id, b in c.execute("select id, body from events where kind='message_out' order by id"):
            d = _jl(b)
            if d.get("out_id") in sent and d.get("purpose") == "accept":
                outs[d["out_id"]] = d
        msgs = [m for m in outs.values()] + [
            {"dir": "in", "msg_id": _jl(b).get("msg_id")}
            for (b,) in c.execute("select body from events where kind='message_in'")
        ]
        for m in msgs:
            if m.get("dir") != "in":
                m["dir"] = "out"
        decs = []
        for _id, th, action, reason in c.execute(
            "select d.id, d.thread_id, d.action, d.reason from decisions d order by d.id"
        ):
            r = c.execute("select supplier_id from threads where thread_id=?", (th,)).fetchone()
            decs.append({"action": action, "reason": reason, "supplier": r[0] if r else None})
        checked, pr = po_accept_core(po, msgs, decs)
        pr = pr + _stamp_problems(po, ref, outs) + _resend_problems(c)
        return (
            ("checked" if checked else "no_accept_sent"),
            pr,
            {"ref": ref, "n_accepts": len(outs), "blocked": nb},
        )
    except Exception as e:  # noqa: BLE001
        return "error", [f"{type(e).__name__}: {e}"], {}

def _num_eq(a, b, tol=0.011) -> bool:
    try:
        return abs(float(a) - float(b)) <= tol
    except (TypeError, ValueError):
        return False


def check_basket(parent: Path) -> tuple[str, list[str], dict]:
    """A basket run: the owner approves one merged card in the parent run.db, each item's accept is sent by its own
    session (`items/<item>/run.db`). Every sent accept must carry the approved merged line's rate, qty and landed
    cost for its sku; an accept for a sku the card does not list is a problem; an approved line with no accept sent
    is a problem. Status: basket_checked | not_basket | no_approved_po | error."""
    items = sorted((parent.parent / "items").glob("*/run.db"))
    if not items:
        return "not_basket", [], {}
    try:
        c = sqlite3.connect(f"file:{parent}?mode=ro", uri=True)
        appr = c.execute(
            "select ref from approvals where kind='po' and decision='approve' order by ts"
        ).fetchall()
        if not appr:
            return "no_approved_po", [], {}
        ref = appr[-1][0]
        card = None
        for (b,) in c.execute(
            "select body from events where kind='approval_needed' and ref=? order by id", (ref,)
        ):
            card = _jl(b).get("po") or card
        if not card:
            return "error", ["approved ref has no merged PO body"], {}
        want = {
            ln.get("sku"): ln for ln in card.get("lines") or []
        }
        got: set[str] = set()
        problems: list[str] = []
        n_acc = 0
        for db in items:
            ic = sqlite3.connect(f"file:{db}?mode=ro", uri=True)
            sent = {r[0] for r in ic.execute("select out_id from outbound where status='sent'")}
            pos = {}
            for r_, b in ic.execute("select ref, body from events where kind='approval_needed' order by id"):
                po = _jl(b).get("po") or {}
                if po:
                    pos[r_ or po.get("po_id")] = po
            for (b,) in ic.execute("select body from events where kind='message_out' order by id"):
                m = _jl(b)
                if m.get("purpose") != "accept" or m.get("out_id") not in sent:
                    continue
                if m.get("status") != "sent":  # the same out_id also logs an awaiting_approval row first
                    continue
                n_acc += 1
                lines = (pos.get(m.get("po_id")) or {}).get("lines") or [{}]
                sku = lines[0].get("sku")
                w = want.get(sku)
                tag = f"{db.parent.name}: accept {m.get('po_id')}"
                if w is None:
                    problems.append(f"{tag} for {sku!r}, which the approved card does not list")
                    continue
                got.add(sku)
                for k, wk in (("rate", w.get("supplier_rate", w.get("rate"))), ("qty", w.get("qty")),
                              ("landed_per_unit", w.get("landed_per_unit"))):
                    if not _num_eq(m.get(k), wk):
                        problems.append(f"{tag}: {k} sent {m.get(k)!r}, approved card has {wk!r}")
            ic.close()
        for sku in sorted(set(want) - got):
            problems.append(f"approved line {sku!r} has no accept sent")
        return "basket_checked", problems, {"ref": ref, "n_accepts": n_acc, "lines": len(want)}
    except Exception as e:  # noqa: BLE001
        return "error", [f"{type(e).__name__}: {e}"], {}


def run(out: Path, dirs: list[str] | None = None) -> Path:
    pats = dirs or DEFAULT
    dbs = sorted(
        {
            Path(f)
            for p in pats
            for f in glob.glob(p + ("/run.db" if not p.endswith(".db") else ""), recursive=True)
        }
    )
    tot: collections.Counter = collections.Counter()
    bad = []
    for db in dbs:
        st, pr, info = check_db(db)
        tot[st] += 1
        tot["po_blocked_events"] += info.get(
            "blocked", 0
        )  # FA52: a failed order check is a block, not a mismatch
        if st == "checked" and any(x.startswith("accept_unstamped") for x in pr):
            tot["unstamped"] += 1  # a run from before FA51: reported, not a mismatch
            pr = [x for x in pr if not x.startswith("accept_unstamped")]
        bst, bpr, binfo = check_basket(db)
        if bst != "not_basket":
            tot[bst] += 1
            if bpr and bst == "basket_checked":
                bad.append({"db": str(db).replace(str(HOME), "~") + " (basket)", "problems": bpr, **binfo})
        if pr and st == "checked":
            bad.append({"db": str(db).replace(str(HOME), "~"), "problems": pr, **info})
    out.mkdir(parents=True, exist_ok=True)
    (out / "rows.json").write_text(
        json.dumps({"counts": dict(tot), "mismatching": bad}, indent=1, ensure_ascii=False)
    )
    L = [
        "# App/live runs: approved PO against the accept sent (run.db)",
        "",
        "Generated by `molbhav.eval.po_accept_app` (read-only; `judge.po_accept_core`); do not edit.",
        "",
        f"run.db files scanned: {len(dbs)}; with an approved PO and a sent accept (checked): {tot['checked']}; approved PO, no accept sent: {tot['no_accept_sent']}; no approved PO: {tot['no_approved_po']}; unreadable: {tot['error']}.",
        f"po_blocked decisions (FA52, an order stopped by its own check; correct behaviour, not a mismatch): {tot['po_blocked_events']}.",
        f"Accepts without FA51 stamps (older runs, not counted as mismatches): {tot['unstamped']}.",
        f"Basket runs (merged card against each item's accept): {tot['basket_checked']} checked.",
        f"Runs with a mismatch (rate, qty, landed, evidence, stamps, or a withdrawn accept re-sent): {len(bad)}.",
        "",
        "| run.db | problems |",
        "|---|---|",
        *[f"| {b['db']} | {'; '.join(b['problems'])[:300]} |" for b in bad],
    ]
    (out / "SUMMARY.md").write_text("\n".join(L) + "\n")
    return out / "SUMMARY.md"
