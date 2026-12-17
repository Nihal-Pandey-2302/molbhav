"""Assemble the screen's view of one run from the agent's SQLite store. Read-only on the agent's
tables; the UI owns only `approvals` and `human_inbound`. Landed costs are recomputed with the
ledger (plain Python), so the formula trail shown is the real one.
"""

from __future__ import annotations

import json
import re
import sqlite3
from dataclasses import asdict, fields
from datetime import datetime, timedelta, timezone
from pathlib import Path

from molbhav.contracts import Buyer, Item, QuoteLine
from molbhav.ledger import landed_cost

UI_SCHEMA = """
create table if not exists approvals(run_id text, ref text, kind text, decision text, ts text,
  by text, primary key(run_id, ref));
create table if not exists human_inbound(id integer primary key, run_id text, thread_id text,
  text text, ts text, consumed integer default 0);
"""
# Live-session tables (agent's FA2 names). Created only in a live session's own run.db, never in a recorded run.
LIVE_SCHEMA = """
create table if not exists sessions(run_id text primary key, status text, phase text, since text, round integer,
  messages integer, elapsed_s real, limit_fired text, error text, stop_requested integer default 0, settings text);
create table if not exists events(id integer primary key autoincrement, ts text, kind text, thread_id text,
  supplier_id text, ref text, body text);
create table if not exists owner_questions(id integer primary key, ts text, kind text, text text, options text,
  answer text, answered_ts text);
create table if not exists owner_actions(id integer primary key autoincrement, ts text, kind text, supplier_id text,
  body text, consumed integer default 0, result text);
"""
MEDIA_ROOTS = ("world", "bench")


def ensure_live(c: sqlite3.Connection) -> None:
    """Create the live tables if missing. The worker's Store owns the schema and the human_inbound migration
    (kind, raw_path); the screen never alters a table, so the two cannot race."""
    c.executescript(LIVE_SCHEMA)
    c.commit()


def connect(db: str | Path) -> sqlite3.Connection:
    c = sqlite3.connect(str(db), check_same_thread=False)
    c.row_factory = sqlite3.Row
    c.executescript(UI_SCHEMA)
    return c


def _rows(c: sqlite3.Connection, table: str, run_id: str) -> list[dict]:
    try:
        return [dict(r) for r in c.execute(f"select * from {table} where run_id=? order by rowid",
                                           (run_id,))]
    except sqlite3.OperationalError:
        return []


def _body(r: dict) -> dict:
    return json.loads(r["body"]) if r.get("body") else {}


def _spans(q: dict) -> list[dict]:
    """The quote line's real spans; the agent also stores markers such as `_unverified` in `spans`."""
    return [v for v in (q.get("spans") or {}).values() if isinstance(v, dict) and "msg_id" in v]


def _build(cls, d: dict):
    names = {f.name for f in fields(cls)}
    return cls(**{k: v for k, v in d.items() if k in names})


def runs(c: sqlite3.Connection) -> list[dict]:
    return [dict(r) for r in c.execute("select run_id, scenario_id, config, updated from runs "
                                       "order by updated desc")]


def view(c: sqlite3.Connection, run_id: str, buyer: dict, catalogue: list[dict],
         run_dir: Path | None = None) -> dict:
    run = c.execute("select * from runs where run_id=?", (run_id,)).fetchone()
    if run is None:
        return {"error": f"no run {run_id}"}
    state = json.loads(run["state"]) if run["state"] else {}
    items = {i["sku"]: _build(Item, i) for i in catalogue}
    b = _build(Buyer, buyer)
    msgs = _rows(c, "messages", run_id)
    quotes = [(_body(r), r["thread_id"]) for r in _rows(c, "quote_lines", run_id)]
    decisions = [_body(r) | {"id": r["id"]} for r in _rows(c, "decisions", run_id)]
    outbound = {r["out_id"]: _body(r) | {"status": r["status"]} for r in _rows(c, "outbound", run_id)}
    approvals = {r["ref"]: r for r in _rows(c, "approvals", run_id)}

    lines_by_msg: dict[str, list[dict]] = {}
    table: list[dict] = []
    for q, tid in quotes:
        item = items.get(q.get("sku") or "")
        lc = None
        if item:
            lc = asdict(landed_cost(_build(QuoteLine, q), b, item))
        row = {"quote_line_id": q["quote_line_id"], "supplier_id": q["supplier_id"], "thread_id": tid,
               "raw_item": q["raw_item"], "sku": q.get("sku"), "match_score": q.get("match_score"),
               "match_margin": q.get("match_margin"), "landed": lc}
        table.append(row)
        row["_q"] = q
        for sp in _spans(q):
            lines_by_msg.setdefault(sp["msg_id"], [])
            if row not in lines_by_msg[sp["msg_id"]]:
                lines_by_msg[sp["msg_id"]].append(row)

    FIELDS = ("raw_item", "sku", "match_score", "rate", "rate_unit", "qty", "qty_unit", "gst_included",
              "gst_rate", "freight", "freight_amount", "loading_amount", "advance_pct", "credit_days",
              "delivery_date", "valid_until", "extracted_by", "match_margin")
    _bands(table, items)
    fields_by_msg: dict[str, list[dict]] = {}
    filled = _filled_by_rules(c)
    for q, _tid in quotes:
        mid = next((sp["msg_id"] for sp in _spans(q)), None)
        if mid is None:
            mid = q["quote_line_id"].rsplit("-q", 1)[0]
        fields_by_msg.setdefault(mid, []).append(
            {k: q.get(k) for k in FIELDS} | {"unverified": (q.get("spans") or {}).get("_unverified", []),
                                               # agent's marker: a value read with look-alike characters (SS,400)
                                               "confusable": ((q.get("spans") or {}).get("_confusable") or {}).get("fields", []),
                                               "spans": {f: sp for f, sp in (q.get("spans") or {}).items()
                                                         if isinstance(sp, dict) and "msg_id" in sp},  # FS16
                                               "filled_by_rules": q.get("filled_by_rules")
                                               or filled.get(q["quote_line_id"], [])})
    dropped_by_msg: dict[str, list[str]] = {}
    read_errors: dict[str, str] = {}
    for r in _rows(c, "audit", run_id):
        a = _body(r)
        if a.get("tool") == "intake_failed":  # the input could not be read at all
            read_errors[a["args"].get("msg_id")] = (a.get("result_digest") or a.get("policy_reason") or "")[:240]
        if a.get("tool") == "grounding":
            dropped_by_msg.setdefault(a["args"].get("msg_id"), []).extend(
                x.split(":", 1)[-1] for x in a["args"].get("dropped", []))

    threads: dict[str, dict] = {}
    for tid, th in (state.get("threads") or {}).items():
        threads[tid] = {"thread_id": tid, "supplier_id": th.get("supplier_id"),
                        "status": th.get("status"), "messages": []}
    flags, stopped_at, received, screen_only = _live_marks(c)
    seen_in: set[str] = set()
    for r in msgs:
        m = _body(r)
        if r["direction"] == "in" and m.get("msg_id"):
            if m["msg_id"] in seen_in:
                continue  # the agent can log one inbound twice (rehearsal 4); the owner sees it once
            seen_in.add(m["msg_id"])
        t = threads.setdefault(r["thread_id"], {"thread_id": r["thread_id"],
                                                "supplier_id": m.get("supplier_id"),
                                                "status": None, "messages": []})
        m["direction"] = r["direction"]
        m.setdefault("ts", r["ts"])
        if not m.get("ts"):
            m["ts"] = r["ts"]
        mid = m.get("msg_id") or m.get("out_id")
        m["quote_lines"] = lines_by_msg.get(mid, [])
        m["typed_fields"] = fields_by_msg.get(mid, [])
        m["dropped_fields"] = dropped_by_msg.get(mid, [])
        m["read_error"] = read_errors.get(mid)
        if r["direction"] == "in":
            f = flags.get((m.get("supplier_id") or t["supplier_id"], (m.get("raw_text") or "").strip()))
            if f:
                m["flagged"] = f
            st = stopped_at.get(m.get("supplier_id") or t["supplier_id"])
            if st and received.get(m.get("msg_id") or "", "") > st:
                m["after_stop"] = True
            if m.get("msg_id") in screen_only:
                m["screen_only"] = True
        t["messages"].append(m)
    for d in decisions:
        if d["thread_id"] in threads:
            threads[d["thread_id"]].setdefault("decisions", []).append(d)

    pending = [o for o in outbound.values()
               if o["status"] in ("awaiting_approval", "approved", "rejected") or o.get("needs_approval")]
    pos = list(state.get("pos") or [])
    po_file = run_dir / "po.json" if run_dir else None
    if not pos and po_file and po_file.exists():  # the agent's runner writes the PO beside run.db
        pos = [json.loads(po_file.read_text())]
    # The agent gates on the PO ref only: approving the PO releases its accept message. So the
    # owner sees one card per PO (with the message that will go out), and message cards only
    # appear, read-only, when no PO exists.
    inbox = []
    withdrawn = _withdrawn_pos(c)
    asked_at = _approval_ids(c)
    for po in pos:
        why = next((d["reason"] for d in reversed(decisions) if d.get("action") == "accept_pending_approval"
                    and str(d.get("thread_id", "")).endswith(str(po.get("supplier_id")))), None)
        msg = next((o for o in pending if o.get("supplier_id") == po.get("supplier_id")
                    and o.get("purpose") == "accept"), None)
        status = "withdrawn" if po["po_id"] in withdrawn else po.get("status")
        inbox.append({"kind": "po", "ref": po["po_id"], "po": po, "status": status,
                      "message": msg["text"] if msg else None, "why": why,
                      # a withdrawn order was never sent, whatever was clicked on it later
                      "decision": None if status == "withdrawn" else approvals.get(po["po_id"], {}).get("decision")})
        ab = _approval_body(c, po["po_id"])
        sup_ = None if status == "withdrawn" else po_superseded(c, po, asked_at.get(po["po_id"], 0))
        if sup_ and inbox[-1]["decision"] and _fa51_superseded(c, po) is None:
            sup_ = None  # decided before a newer offer came: the console's own check does not reopen it
        if sup_ and _fa51_superseded(c, po) is not None:
            inbox[-1]["decision"] = None  # FA51 voided an approval given to a stale version: it was not used
        inbox[-1] |= {"shown": po_lines_shown(po), "superseded": sup_, "blocked": po_blocked(c, po),
                      "valid_until": ab.get("valid_until"), "valid_until_unknown": bool(ab.get("valid_until_unknown")),
                      "version": ab.get("version"),
                      "supersedes": ab.get("supersedes") or [], "accept": ab.get("accept"),
                      "accept_matches": accept_check(po, ab),
                      "replaces_pending": ab.get("replaces_pending")}  # FA64b: the owner's Take replaced another order
    if not pos:
        for o in pending:
            inbox.append({"kind": "message", "ref": o["out_id"], "thread_id": o["thread_id"],
                          "text": o["text"], "claims": o.get("claims", []), "status": o["status"],
                          "decision": None})
    audit = [_body(r) for r in _rows(c, "audit", run_id)]
    blocked = []
    seen: set[tuple] = set()  # the agent records a blocked draft in `outbound` and again in the run state
    for o in outbound.values():
        if o["status"] != "blocked":
            continue
        # the agent stores blocked drafts as {step, thread, attempt, text, failures}, not as a message
        seen.add((o.get("step"), o.get("thread"), o.get("attempt")))
        blocked.append({"text": o.get("text") or "(draft discarded before sending)", "thread_id": o.get("thread_id") or o.get("thread"),
                        "claims": o.get("claims") or [{"text": f, "supported": False}
                                                      for f in o.get("failures", [])]})
    for b_ in state.get("blocked") or []:  # drafts the claim check refused, kept in the run state
        if b_.get("step") is not None and (b_.get("step"), b_.get("thread"), b_.get("attempt")) in seen:
            continue  # the same draft, already listed from `outbound`
        blocked.append({"text": b_.get("text") or "(draft discarded before sending)", "thread_id": b_.get("thread"),
                        "claims": [{"text": f, "supported": False} for f in b_.get("failures", [])]})
    # an order a newer offer replaced, or one withdrawn, no longer speaks for the supplier's price: its row shows the
    # latest quote as read (coord, 390 px review: one state, one badge)
    # and a rejected one (coord, 390 px review): its line no longer speaks for the supplier either
    stale = {i["ref"]: ("rejected" if i.get("blocked") else "price_changed"
                        if i.get("superseded") and not i["superseded"].get("po_id") else "replaced"
                        if i.get("superseded") else "withdrawn" if i.get("status") == "withdrawn" else "rejected")
             for i in inbox if i["kind"] == "po" and (i.get("superseded") or i.get("status") == "withdrawn"
                                                     or i.get("decision") == "reject" or i.get("blocked"))}
    ex = _live_extras(c, run_dir)
    # agent FA57: a figure read while a service was down (a backup reader) is marked on its row, never silently shown
    table = [r | {"degraded": ex["degraded_q"][r.get("quote_line_id")]} if r.get("quote_line_id") in ex["degraded_q"]
             else r for r in table]
    qmap = _quoted(table, items)
    table = _latest(table, pos, stale)
    _lowest_quoted(table, pos, stale, qmap)  # on the rows the page shows: each supplier's latest offer or order
    req = json.loads(run["requirement"]) if run["requirement"] else {}
    out = {"run": {k: run[k] for k in ("run_id", "scenario_id", "config")},
           "threads": list(threads.values()), "table": table, "inbox": inbox,
           "audit": audit, "blocked": blocked, "decisions": decisions,
           "sie": sie_activity(msgs, quotes, run_dir), "per_msg": per_message(audit)}
    out |= {"notices": ex["notices"], "owner_summary": ex["summary"], "changes": ex["changes"],
            "addressed": ex["addressed"], "upstream": ex["upstream"]}
    for t in out["threads"]:
        for m in t["messages"]:
            w = ex["why"].get(m.get("out_id") or "")
            if w:
                m["why"] = w
    for t in out["threads"]:  # a walk stands until the owner reopens the thread
        w = ex["walks"].get(t["thread_id"])
        if w and not ex["resumed"].get(t["thread_id"], "") > w["ts"]:
            t["walked"] = w
    for it in inbox:
        doc = ex["docs"].get(it["ref"])
        if doc:
            it["document"] = doc
        wd = ex["withdrawn"].get(it["ref"])
        if wd and it.get("status") == "withdrawn":
            it["withdrawn"] = wd | {"by": _withdrawn_by(wd["reason"])}
    now = {}  # FA38: the owner's latest target and walk-away, so the order card compares against the limits in force
    for ch in out.get("changes") or []:
        if ch["kind"] == "requirement_changed":
            now |= {k: ch["after"][k] for k in ("target", "walk_away") if (ch.get("after") or {}).get(k) is not None}
    out["story"] = story(out, req, buyer, catalogue, run_dir, now=now)
    rq = (out["story"] or {}).get("request") if isinstance(out.get("story"), dict) else None
    for ch in out.get("changes") or []:  # FA38: the title line shows the request as it stands now
        if ch["kind"] == "requirement_changed" and isinstance(rq, dict) and not rq.get("items"):
            rq.update({k: ch["after"][k] for k in ("qty", "need_by") if k in (ch.get("after") or {})})
    return out


def _withdrawn_by(reason: str) -> str:
    """Why an order was withdrawn before approval, from agent's reason text (FA38 adds a changed or cancelled request)."""
    r = reason or ""
    return ("switch" if "switched" in r else "change" if "changed the request" in r else "cancel" if "cancelled" in r
            else "owner" if "owner" in r else "supplier")


def _live_extras(c: sqlite3.Connection, run_dir: Path | None) -> dict:
    """Agent outputs carried only in a live session's events: outage notices (FA23), the owner summary at the
    end (FA20), the purchase-order document written on approval (FA19) and the "why this price" record of each
    counter or accept (FA22), tied to the message that decision sent (the next message_out on that thread)."""
    out: dict = {"notices": [], "summary": None, "docs": {}, "why": {}, "walks": {}, "withdrawn": {}, "resumed": {},
                 "changes": [], "addressed": [], "upstream": [], "degraded_q": {}}
    try:
        rows = c.execute("select ts, kind, thread_id, ref, body, supplier_id from events where kind in "
                         "('notice','session_summary','po_document','decision','message_out','supplier_walked',"
                         "'thread_resumed','requirement_changed','supplier_dropped','supplier_added','cancelled',"
                         "'upstream_degraded','upstream_recovered','quote') "
                         "order by id").fetchall()
    except sqlite3.OperationalError:
        return out
    pending: dict[str, dict] = {}
    eps: dict[tuple, dict] = {}  # agent FA57: one outage episode per (service, since), updates merged in
    for ts, kind, tid, ref, body, sid in rows:
        b = json.loads(body or "{}")
        if kind == "quote":
            if b.get("degraded"):
                out["degraded_q"][ref or b.get("quote_line_id")] = b["degraded"]
            continue
        if kind == "upstream_degraded":
            k = (b.get("service"), b.get("since") or ts)
            ep = eps.get(k) or {"service": b.get("service"), "since": b.get("since") or ts, "open": True}
            eps[k] = ep | {f: b[f] for f in ("kind", "retrying", "last_try_at", "attempts", "model", "affects",
                                             "fallback", "waiting_threads", "text") if f in b} | {"ts": ts}
            continue
        if kind == "upstream_recovered":
            k = (b.get("service"), b.get("since"))
            if k not in eps:  # no matching since: the service's newest open episode
                k = next((x for x in reversed(list(eps)) if x[0] == b.get("service") and eps[x]["open"]), k)
            eps[k] = (eps.get(k) or {"service": b.get("service"), "since": b.get("since")}) | {
                "open": False, "recovered_at": b.get("recovered_at") or ts, "duration_s": b.get("duration_s"),
                "resolved_threads": b.get("waiting_threads") or [], "ts": ts}
            continue
        if kind in ("requirement_changed", "supplier_dropped", "supplier_added", "cancelled"):  # FA38: owner changes
            out["changes"].append({"kind": kind, "at": b.get("at") or ts, "supplier_id": sid or None,
                                   "thread_id": tid or None}
                                  | {k: b[k] for k in ("before", "after", "changed", "by", "mode") if k in b})
        elif kind == "notice" and (b.get("code") or ref) == "assistant_addressed":  # FA36b: not an outage notice
            out["addressed"].append({"text": b.get("text") or "", "ts": ts, "thread_id": tid or None,
                                     "supplier_id": sid or None, "msg_id": b.get("detail")})
        elif kind == "notice":
            code = b.get("code") or ref
            out["notices"].append({"code": code, "text": b.get("text") or "", "ts": ts, "msg_id": b.get("detail"),
                                   # FA56b approval_voided: which order, why, and the quote's end date
                                   "po_id": b.get("po_id"), "cause": b.get("cause"), "valid_until": b.get("valid_until"),
                                   # agent basket_partial: which items' accepts went out and why the others did not
                                   "sent": b.get("sent"), "not_sent": b.get("not_sent"), "final": b.get("final"),
                                   "supplier_id": sid or None,
                                   # the competing-rates text is the question that went to the supplier, in their
                                   # language; every other notice is written for the owner
                                   "audience": "supplier" if code in SUPPLIER_FACING else "owner",
                                   # outage notices (FA23) carry no supplier: those are the "backups" box
                                   "backup": not sid and code not in OWNER_NOTICES})
        elif kind == "session_summary":
            out["summary"] = b
        elif kind == "po_document" and run_dir is not None:
            html = Path(run_dir) / (b.get("html") or "po.html")
            out["docs"][ref] = {"path": str(html), "total_words": b.get("total_words"), "total": b.get("total")}
        elif kind == "supplier_walked":  # FA26: the supplier ended the thread; the agent's own line for the owner
            out["walks"][tid or b.get("thread_id") or ""] = {"ts": ts, "text": b.get("text") or "",
                                                              "kind": b.get("kind") or "walked"}
        elif kind == "thread_resumed":
            out["resumed"][tid or ""] = ts
        elif kind == "decision" and b.get("action") == "po_withdrawn" and ref:
            out["withdrawn"][ref] = {"ts": ts, "reason": b.get("reason") or ""}
        elif kind == "decision" and b.get("why"):
            pending[tid or b.get("thread_id") or ""] = b["why"]
        elif kind == "message_out" and (tid or b.get("thread_id")) in pending:
            out["why"][b.get("out_id") or ""] = pending.pop(tid or b.get("thread_id"))
    # FH35: one supplier message raised both notices; the "written to the assistant" banner already says it
    said = {a["msg_id"] for a in out["addressed"] if a["msg_id"]}
    out["notices"] = [n for n in out["notices"] if not (n["code"] == "instruction_ignored" and n["msg_id"] in said)]
    out["upstream"] = sorted(eps.values(), key=lambda e: str(e.get("since") or ""))
    # agent: basket_partial comes once when an item is held back after approval and again at the close only if what
    # went out changed; the owner sees the latest one
    last = max((i for i, n in enumerate(out["notices"]) if n["code"] == "basket_partial"), default=None)
    out["notices"] = [n for i, n in enumerate(out["notices"]) if n["code"] != "basket_partial" or i == last]
    return out


SUPPLIER_FACING = {"competing_quotes"}
OWNER_NOTICES = {"request_refused", "approval_voided", "po_unverifiable", "basket_partial"}  # no supplier, but about the owner's own actions: not outages


def _live_marks(c: sqlite3.Connection) -> tuple[dict, dict, dict, set]:
    """From a live session's events: inbound messages the agent flagged (keyed by supplier and text, the event carries
    no msg_id), when the owner stopped each supplier, when each inbound arrived (a message's own ts is the
    sender's clock), and the inbounds only the fixed patterns screened (agent FA42b: detector_mode "patterns_only",
    the Gemma instruction check was unavailable for that message). Empty for recorded runs, which have no events."""
    flags: dict[tuple, dict] = {}
    stopped: dict[str, str] = {}
    received: dict[str, str] = {}
    screen_only: set[str] = set()
    try:
        rows = c.execute("select ts, kind, supplier_id, body from events "
                         "where kind in ('flagged','thread_stopped','message_in')").fetchall()
    except sqlite3.OperationalError:
        return flags, stopped, received, screen_only
    for ts, kind, sid, body in rows:
        b = json.loads(body or "{}")
        if kind == "flagged":
            flags[(sid, (b.get("text") or "").strip())] = {"hits": b.get("hits") or [], "by": b.get("model")}
        elif kind == "message_in":
            received.setdefault(b.get("msg_id") or "", ts)
            if b.get("detector_mode") == "patterns_only":
                screen_only.add(b.get("msg_id") or "")
        else:
            stopped.setdefault(sid, ts)
    return flags, stopped, received, screen_only


def _quoted(table: list[dict], items: dict) -> dict[str, float | None]:
    """Each offer's quoted rate before GST, in the item's unit, for the ranking: the ledger's own base for a priced
    line, else the band's rate_ex_gst (both plain Python; the page does no arithmetic). Returns quote line id -> rate."""
    for r in table:
        lc = r.get("landed") or {}
        v = lc.get("base") if lc.get("complete") else (r.get("band") or {}).get("rate_ex_gst")
        r["quoted_ex_gst"] = v or None
        it = items.get(r.get("sku") or "")
        r["quoted_unit"] = str(getattr(it, "unit", "") or "") or None
    return {r["quote_line_id"]: r["quoted_ex_gst"] for r in table}


def _lowest_quoted(table: list[dict], pos: list[dict], stale: dict, qmap: dict) -> None:
    """After `_latest`: a row an order overrides shows the quoted rate of the order's own quote line (none if that line
    isn't on record), and `lowest_quoted` marks eval's headline pick among the priced rows of each item: the offer an
    owner would take on the quoted rate alone."""
    for po in pos:
        if po.get("po_id") in stale:
            continue
        for ln in po.get("lines") or []:
            qid = (ln.get("quote") or {}).get("quote_line_id") or ln.get("quote_line_id")
            for r in table:
                if r.get("accepted") and r["supplier_id"] == po["supplier_id"] and r.get("sku") == ln.get("sku"):
                    r["quoted_ex_gst"] = qmap.get(qid) if qid else None
    try:
        from molbhav.eval.judge import headline_pick  # eval's definition, not a copy
    except ImportError:
        return
    by_sku: dict[str, dict[str, float]] = {}
    for i, r in enumerate(table):
        if r.get("quoted_ex_gst") and (r.get("landed") or {}).get("complete"):
            by_sku.setdefault(r.get("sku") or "", {})[f"{r['supplier_id']}#{i}"] = r["quoted_ex_gst"]
    picks = {headline_pick(rates) for rates in by_sku.values() if len(rates) > 1}
    for i, r in enumerate(table):
        if f"{r['supplier_id']}#{i}" in picks:
            r["lowest_quoted"] = True


def _bands(table: list[dict], items: dict) -> None:
    """sie's FS11 fair-price band on each offer row: the owner's past purchases of the item plus the quotes in this
    negotiation; the anomaly check uses the band without the line's own point (a line never judges itself). Plain Python in molbhav.match.band; no band under 3 points.
    Sets row["band"] = {n, median, lo, hi, unit, rate_ex_gst, position, anomaly} and drops the scratch key."""
    try:
        from molbhav.match import band as B
        from molbhav.world.loaders import load_history
        history = load_history()
    except Exception:  # noqa: BLE001  # no band module or no history: the cards just show no band
        for r in table:
            r.pop("_q", None)
        return
    pts: dict[str, tuple[str, float]] = {}
    for r in table:
        q, item = r["_q"], items.get(r.get("sku") or "")
        if item and q.get("rate") and q.get("rate_unit"):
            v = B.to_item_unit(float(q["rate"]), q["rate_unit"], item)
            if v:
                pts[r["quote_line_id"]] = ("quote:" + r["quote_line_id"],
                                           B.ex_gst(v, q.get("gst_included"), q.get("gst_rate"), item))
    sku_of = {r["quote_line_id"]: r.get("sku") for r in table}
    for r in table:
        q, item = r.pop("_q"), items.get(r.get("sku") or "")
        if not item:
            continue
        same = {k: p for k, p in pts.items() if sku_of.get(k) == r.get("sku")}
        band = B.build_band(item, history, list(same.values()))  # the one band the owner sees for this item
        if band is None:
            continue
        mine = pts.get(r["quote_line_id"])
        judge = B.build_band(item, history, [p for k, p in same.items() if k != r["quote_line_id"]])
        an = None
        try:  # a line never judges itself: check it against the band without its own point
            an = B.check_quote(_build(QuoteLine, q), item, judge)
        except Exception:  # noqa: BLE001
            an = None
        v = mine[1] if mine else None
        r["band"] = {"n": band.n, "median": band.median, "lo": band.lo, "hi": band.hi, "unit": band.unit,
                     "rate_ex_gst": round(v, 2) if v else None,
                     "position": None if v is None else ("below" if v < band.lo else "above" if v > band.hi else "inside"),
                     "anomaly": None if an is None else {"kind": an.kind, "suggested_text": an.suggested_text,
                                                         "evidence": an.evidence}}


def _withdrawn_pos(c: sqlite3.Connection) -> set[str]:
    """POs the agent withdrew (the owner stopped that supplier while its PO waited): the event is the record,
    even if the worker's saved state still says awaiting_approval. A withdrawn PO never shows Approve."""
    try:
        rows = c.execute("select ref, body from events where kind='decision'").fetchall()
    except sqlite3.OperationalError:
        return set()
    out = set()
    for ref, b in rows:
        try:
            if json.loads(b).get("action") == "po_withdrawn" and ref:
                out.add(ref)
        except (TypeError, json.JSONDecodeError):
            continue
    return out


def _filled_by_rules(c: sqlite3.Connection) -> dict[str, list[dict]]:
    """A live session's `quote` events say which fields sie's rules reader restored after the model left them
    out (agent's fill_missing). The store's quote table doesn't keep that, so it is read from the events."""
    try:
        rows = c.execute("select body from events where kind='quote'").fetchall()
    except sqlite3.OperationalError:  # a recorded run without an events table
        return {}
    out: dict[str, list[dict]] = {}
    for (b,) in rows:
        try:
            q = json.loads(b)
        except (TypeError, json.JSONDecodeError):
            continue
        if q.get("filled_by_rules") and q.get("quote_line_id"):
            out[q["quote_line_id"]] = q["filled_by_rules"]
    return out


def per_message(audit: list[dict]) -> dict:
    """What the audit log holds about each inbound message: phase timings, the grounding report, the inbound
    screen's verdict, and any SIE detail the agent recorded. Keyed by msg_id; only stored fields."""
    out: dict[str, dict] = {}
    for a in audit:
        args = a.get("args") or {}
        mid = args.get("msg_id")
        if not mid:
            continue
        slot = out.setdefault(mid, {})
        tool = a.get("tool")
        if tool == "timings":
            slot["timings"] = {k: v for k, v in args.items() if isinstance(v, (int, float))}
        elif tool == "grounding":
            slot["grounding"] = {k: args.get(k) for k in ("dropped", "filled_from_sie", "disagreements", "mode",
                                                          "image_read") if k in args}
        elif tool in ("inbound_screen", "screen"):
            slot["screen"] = {"verdict": args.get("verdict") or a.get("policy"), "reason": args.get("reason")
                              or a.get("policy_reason"), "score": args.get("score"), "model": args.get("model")}
        elif tool in ("sie_detail", "sie"):
            slot.setdefault("sie", {}).update(args)
    return out


def landed_words(per: float | None, unit: str, line: dict) -> str:
    """'₹66,375 a tonne delivered' only when the landed price holds everything; a lower bound (freight at actual, amount
    not known) says so instead of 'delivered'."""
    lb = bool(line.get("lower_bound")) or any("lower bound" in str(t) for t in line.get("trail") or [])
    return f"{inr(per)} per {unit} + freight at actual" if lb else f"{inr(per)} per {unit} delivered"


def inr(x: float | None) -> str:
    """Rupees in Indian grouping, whole rupees: 122658 -> ₹1,22,658."""
    if x is None:
        return "—"
    n = round(float(x))
    sign, n = ("-" if n < 0 else ""), abs(n)
    s = str(n)
    if len(s) > 3:
        head, tail = s[:-3], s[-3:]
        parts = []
        while len(head) > 2:
            parts.insert(0, head[-2:])
            head = head[:-2]
        if head:
            parts.insert(0, head)
        s = ",".join(parts) + "," + tail
    return f"{sign}₹{s}"


def terms_words(advance_pct: float | None, credit_days: int | None) -> str:
    adv, cr = float(advance_pct or 0), int(credit_days or 0)
    if adv <= 0 and cr <= 0:
        return "Pay on delivery"
    parts = []
    if adv > 0:
        parts.append(f"{adv:g}% advance")
    if cr > 0:
        parts.append(f"{cr} days credit")
    return ", ".join(parts)


def story(v: dict, req: dict, buyer: dict, catalogue: list[dict], run_dir: Path | None, now: dict | None = None) -> dict:
    """Plain-words lines for the owner, every figure taken from stored fields and every difference computed here
    (plain Python), never by a model and never typed. A line that cannot be computed is left out."""
    names = {i["sku"]: i["name"] for i in catalogue}
    sku = req.get("sku") or (req.get("item") or {}).get("sku")  # a recorded Requirement, or a live request
    request = {"item": names.get(sku, sku), "qty": req.get("qty"), "unit": req.get("unit"),
               "site": req.get("site"), "need_by": req.get("need_by")}
    lim = next((x for x in buyer.get("limits", []) if x.get("sku") == sku), {})
    live_req = _load_json(run_dir / "request.json") if run_dir else {}
    target = (live_req.get("limits") or {}).get("target") or lim.get("target")
    walk = (live_req.get("limits") or {}).get("walk_away") or lim.get("walk_away")
    target, walk = (now or {}).get("target", target), (now or {}).get("walk_away", walk)
    out: dict = {"request": request, "target": target, "walk_away": walk, "po": {}, "asked": {}}
    firsts = [r["first_total"] for r in v["table"] if r.get("first_total") is not None]
    for it in v["inbox"]:
        if it["kind"] != "po":
            continue
        po = it["po"]
        ln = (po.get("lines") or [{}])[0]
        per = ln.get("landed_per_unit")
        unit = ln.get("unit") or request["unit"] or "unit"
        why = landed_words(per, unit, ln)
        if per is not None and target is not None:
            diff = round(float(target) - float(per))
            why += (f", {inr(diff)} under your target of {inr(target)}" if diff > 0 else
                    f", exactly your target of {inr(target)}" if diff == 0 else
                    f", {inr(-diff)} over your target of {inr(target)} but inside your walk-away of {inr(walk)}"
                    if walk is not None and per <= walk else f", {inr(-diff)} over your target of {inr(target)}")
        line = None
        th = next((t for t in v["threads"] if t["supplier_id"] == po.get("supplier_id")), None)
        if firsts and per is not None:
            lo, hi = min(firsts), max(firsts)
            span = inr(lo) if round(lo) == round(hi) else f"{inr(lo)} to {inr(hi)}"
            line = f"First quotes {span} per {unit}; agreed {inr(per)}"
            if th:
                line += f" after {len(th['messages'])} messages with this supplier"
            line += "."
        out["po"][it["ref"]] = {"why": why + ".", "terms": terms_words(po.get("advance_pct"), po.get("credit_days")),
                                "bargain": line, "per_unit": per, "unit": unit}
    for t in v["threads"]:
        ask = next((d for d in reversed(t.get("decisions") or []) if d.get("action") == "ask"), None)
        if ask:
            what = re.sub(r"^needed before pricing:\s*", "", ask.get("reason") or "").strip()
            when = next((m.get("ts") for m in reversed(t["messages"]) if m.get("direction") == "out"
                         and m.get("purpose") == "ask"), None)
            out["asked"][t["supplier_id"]] = {"what": what, "ts": when}
    return out


def _load_json(p: Path) -> dict:
    try:
        return json.loads(p.read_text()) if p.exists() else {}
    except (OSError, json.JSONDecodeError):
        return {}


def sie_activity(msgs: list[dict], quotes: list[tuple[dict, str]], run_dir: Path | None) -> dict:
    """What SIE did in this run: messages read by an SIE reader, replies intent-scored, quote lines
    match-scored, outgoing messages guard-checked. From the run's transcript.jsonl once the run has finished
    (run.json beside it), the same file eval's sie-usage report counts; while a run is live, from the store."""
    from molbhav.ui.demo import _jl, sie_counts

    tr_path = run_dir / "transcript.jsonl" if run_dir else None
    if tr_path and tr_path.exists() and (run_dir / "run.json").exists():
        return sie_counts(_jl(tr_path)) | {"source": "transcript.jsonl"}
    tr = [_body(r) | {"dir": r["direction"]} for r in msgs] + [q | {"dir": "quote"} for q, _ in quotes]
    return sie_counts(tr) | {"source": "store"}


def _latest(table: list[dict], pos: list[dict], stale: dict | None = None) -> list[dict]:
    """One row per (supplier, sku): the latest quote, with the first quote's total for comparison,
    and the accepted PO line (the agent's authoritative figure) overriding the stored quote line, unless that PO is
    in `stale` (ref -> "price_changed" or "withdrawn"): then the latest quote stands as read, and a replaced order
    marks its row price_changed."""
    stale = stale or {}
    out: dict[tuple, dict] = {}
    for r in table:
        if r["sku"] is None and not r["raw_item"]:
            continue  # an empty reading, nothing to show
        key = (r["supplier_id"], r["sku"] or r["raw_item"])
        first = out[key]["first_total"] if key in out else (
            r["landed"]["total"] if r["landed"] and r["landed"]["complete"] else None)
        out[key] = r | {"first_total": first}
    for po in pos:
        if po.get("po_id") in stale:
            for ln in po.get("lines") or []:
                key = (po["supplier_id"], ln["sku"])
                if key in out and stale[po["po_id"]] == "price_changed":
                    out[key] = out[key] | {"price_changed": True}
            continue
        for ln in po.get("lines") or []:
            key = (po["supplier_id"], ln["sku"])
            base = out.get(key, {"supplier_id": po["supplier_id"], "thread_id": None, "raw_item": "",
                                 "sku": ln["sku"], "match_score": None, "match_margin": None,
                                 "first_total": None, "quote_line_id": f"{po['po_id']}-line"})
            if base.get("band") and base.get("quote_line_id") != ((ln.get("quote") or {}).get("quote_line_id")
                                                                  or ln.get("quote_line_id")):
                base = base | {"band": None}  # the band placed another quote, not this order's price
            out[key] = base | {"landed": {
                "quote_line_id": base["quote_line_id"], "sku": ln["sku"], "unit": ln.get("unit"),
                "total": ln["landed_per_unit"], "complete": ln.get("complete", True), "missing": [],
                "trail": ln.get("trail", []), "trail_rows": ln.get("trail_rows", []), "lower_bound": bool(ln.get("lower_bound")),
                "basis_not_firm": bool(ln.get("basis_not_firm"))}, "accepted": True}
    return list(out.values())


def po_lines_shown(po: dict) -> list[dict]:
    """What the approval card states for each line: the supplier's rate and the landed cost per unit, from the PO
    version being approved (never recomputed here)."""
    return [{"sku": ln.get("sku"), "rate": ln.get("supplier_rate", ln.get("rate")), "rate_unit": ln.get("rate_unit"),
             "landed_per_unit": ln.get("landed_per_unit"), "unit": ln.get("unit"),
             "quote_line_id": (ln.get("quote") or {}).get("quote_line_id")} for ln in po.get("lines") or []]


def po_superseded(c: sqlite3.Connection, po: dict, after_id: int) -> dict | None:
    """A PO waiting for approval is out of date when a later accept for the same supplier rests on a different quote
    (14 Dec rehearsal: po1 at 58,950 was approved while the accept that went out said 58,600). Agent's FA51 binds
    approvals to PO versions; until then, and as a second check after it, the console reads it from the events.
    Returns the newer offer {quote_line_id, rate, rate_unit} or None."""
    fa51 = _fa51_superseded(c, po)
    if fa51 is not None:
        return fa51
    if _approval_body(c, po.get("po_id") or "").get("version"):
        # FA51 binds approvals to a version and voids stale orders itself: its marks are the authority. The check below
        # (written before FA51) flagged the 14 Dec 19:16 rehearsal's valid po1 when the supplier repeated the same rate
        # as a new quote line, hid Approve, and the storyboard ran out of time.
        return None
    sup = po.get("supplier_id")
    mine = {x["quote_line_id"] for x in po_lines_shown(po) if x["quote_line_id"]}
    if not sup or not mine:
        return None
    try:
        rows = c.execute("select body from events where kind='decision' and supplier_id=? and id>? order by id",
                         (sup, after_id)).fetchall()
    except sqlite3.OperationalError:
        return None
    newer = None
    for (body,) in rows:
        b = json.loads(body or "{}")
        ids = set(b.get("quote_line_ids") or [])
        if b.get("action") == "accept_pending_approval" and ids and not ids & mine:
            newer = min(ids)
    if newer is None:
        return None
    out = {"quote_line_id": newer, "rate": None, "rate_unit": None}
    q = _quote_body(c, newer)
    out |= {"rate": q.get("rate"), "rate_unit": q.get("rate_unit")}
    shown = (po_lines_shown(po) or [{}])[0]
    if (out["rate"] is not None and shown.get("rate") is not None and abs(float(out["rate"]) - float(shown["rate"])) < 0.005
            and (out["rate_unit"] or shown.get("rate_unit")) == (shown.get("rate_unit") or out["rate_unit"])):
        return None  # the same rate repeated in a newer message is not a price change
    return out


def _quote_body(c: sqlite3.Connection, qid: str) -> dict:
    """A quote line by id: from this run's database, else (a basket) from its item sessions' databases, where the
    quote lines live. Rehearsal 2026-12-15: the basket's parent run.db has no quote_lines, so a supplier repeating the
    same rate read as a price change and Approve on the merged card was refused."""
    def one(conn: sqlite3.Connection) -> dict:
        try:
            row = conn.execute("select body from quote_lines where quote_line_id=?", (qid,)).fetchone()
            return json.loads(row[0]) if row and row[0] else {}
        except (sqlite3.OperationalError, ValueError):
            return {}
    q = one(c)
    if q:
        return q
    try:
        main = next((r[2] for r in c.execute("pragma database_list") if r[1] == "main"), "")
    except sqlite3.Error:
        main = ""
    for db in sorted((Path(main).parent / "items").glob("*/run.db")) if main else []:
        try:
            ic = sqlite3.connect(f"file:{db}?mode=ro", uri=True, timeout=2)
        except sqlite3.Error:
            continue
        try:
            q = one(ic)
        finally:
            ic.close()
        if q:
            return q
    return {}


def _fa51_superseded(c: sqlite3.Connection, po: dict) -> dict | None:
    """Agent's FA51 marks a voided order three ways: state.pos status "superseded", a decision event
    {action: po_superseded}, and once the replacement exists a decision event on the old po_id with superseded_by.
    Returns {quote_line_id, rate, rate_unit, po_id, supplier_id} of the replacement (Nones until it exists), else
    None when this order is not voided."""
    pid = po.get("po_id")
    marked, by = po.get("status") == "superseded", po.get("superseded_by")
    try:
        for ref, body in c.execute("select ref, body from events where kind='decision' order by id"):
            b = json.loads(body or "{}")
            if b.get("action") == "po_superseded" and pid and pid in (ref, b.get("po_id"), b.get("ref")):
                marked, by = True, b.get("superseded_by") or by
    except (sqlite3.OperationalError, ValueError):
        pass
    if not marked and not by:
        return None
    out = {"quote_line_id": None, "rate": None, "rate_unit": None, "po_id": by, "supplier_id": None}
    new = _po_for(c, by) if by else {}
    if new:
        ln = (po_lines_shown(new) or [{}])[0]
        out |= {"quote_line_id": ln.get("quote_line_id"), "rate": ln.get("rate"), "rate_unit": ln.get("rate_unit"),
                "supplier_id": new.get("supplier_id")}
    return out


BLOCKED_STATUS = {"blocked", "invariant_failed"}
BLOCKED_ACTIONS = {"po_blocked", "po_invariant_failed"}


def po_blocked(c: sqlite3.Connection, po: dict) -> dict | None:
    """An order the agent's checks stopped (FA52: an invariant failed, or a stale approval was refused): shown as
    blocked, with the agent's reason, never dropped from the screen. Returns {reason} or None."""
    pid = po.get("po_id")
    hit = po.get("status") in BLOCKED_STATUS
    reason = po.get("blocked_reason") or po.get("reason")
    try:
        for ref, body in c.execute("select ref, body from events where kind='decision' order by id"):
            b = json.loads(body or "{}")
            if b.get("action") in BLOCKED_ACTIONS and pid and pid in (ref, b.get("po_id"), b.get("ref")):
                hit, reason = True, b.get("reason") or reason
    except (sqlite3.OperationalError, ValueError):
        pass
    return {"reason": reason} if hit else None


def _approval_body(c: sqlite3.Connection, ref: str) -> dict:
    """FA51's approval_needed body for this PO: version, supersedes and the accept it releases."""
    try:
        row = c.execute("select body from events where kind='approval_needed' and ref=? order by id desc limit 1",
                        (ref,)).fetchone()
        return json.loads(row[0] or "{}") if row else {}
    except (sqlite3.OperationalError, ValueError):
        return {}


def accept_check(po: dict, body: dict) -> bool | None:
    """Does the order's rate equal the rate in the accept that approving it releases? (14 Dec rehearsal: po1 said
    58,950, the accept 58,600.) None when the approval event carries no accept to check against."""
    acc = body.get("accept") or {}
    rates = [x["rate"] for x in po_lines_shown(po) if x.get("rate") is not None]
    if acc.get("rate") is None or not rates:
        return None
    return all(abs(float(r) - float(acc["rate"])) < 0.005 for r in rates)


def _approval_ids(c: sqlite3.Connection) -> dict:
    """PO ref -> the id of the event that asked the owner to approve it (newer accepts are looked for after it)."""
    try:
        return {ref: i for i, ref in c.execute("select id, ref from events where kind='approval_needed' order by id")}
    except sqlite3.OperationalError:
        return {}


def _po_for(c: sqlite3.Connection, ref: str) -> dict:
    """The PO version the owner is approving: the approval event's own copy, else the session's saved state."""
    try:
        row = c.execute("select body from events where kind='approval_needed' and ref=? order by id desc limit 1",
                        (ref,)).fetchone()
        po = (json.loads(row[0] or "{}").get("po") or {}) if row else {}
        if po:
            return po
    except (sqlite3.OperationalError, ValueError):
        pass  # no events table (a recorded run): the saved state below
    try:
        for (st,) in c.execute("select state from runs where state is not null"):
            for p in (json.loads(st or "{}").get("pos") or []):
                if p.get("po_id") == ref:
                    return p
    except (sqlite3.OperationalError, ValueError):
        pass
    return {}


IST = timezone(timedelta(hours=5, minutes=30))


class NotRaised(ValueError):
    """The ref names no card the owner has been shown (sie FS49: a future po id must not be pre-approved). HTTP 404."""


class AlreadyDecided(ValueError):
    """Another tab decided this card first; the stored decision stands (sie FS49). HTTP 409."""

    def __init__(self, msg: str, decision: str):
        super().__init__(msg)
        self.decision = decision


def _raised_po(c: sqlite3.Connection, ref: str) -> dict:
    """The order card `ref` as raised: its approval event, the session state, or the po.json the runner writes beside
    run.db. {} when no such card was raised."""
    po = _po_for(c, ref)
    if po:
        return po
    try:
        db = next((r[2] for r in c.execute("pragma database_list") if r[1] == "main"), "")
        f = Path(db).parent / "po.json" if db else None
        if f and f.exists():
            p = json.loads(f.read_text())
            if p.get("po_id") == ref:
                return p
    except (sqlite3.OperationalError, ValueError, OSError):
        pass
    return {}


def _ist_hm(ts: str) -> str:
    try:
        return datetime.fromisoformat(ts).astimezone(IST).strftime("%H:%M")
    except (TypeError, ValueError):
        return str(ts)


def decide(c: sqlite3.Connection, run_id: str, ref: str, kind: str, decision: str, ts: str) -> None:
    if decision not in ("approve", "reject"):
        raise ValueError("decision must be approve or reject")
    if kind == "po" and not _raised_po(c, ref):
        raise NotRaised(f"No order {ref} has been shown to approve or reject.")
    if kind == "message":
        try:
            known = c.execute("select 1 from outbound where out_id=?", (ref,)).fetchone()
        except sqlite3.OperationalError:
            known = None
        if not known:
            raise NotRaised(f"No message {ref} is waiting for a decision.")
    if decision == "approve" and kind == "po":  # never approve a price the agent is no longer sending
        po = _po_for(c, ref)
        if po and po_superseded(c, po, _approval_ids(c).get(ref, 0)):
            raise ValueError("Price changed: a newer offer replaced this order. Please approve again when it is shown.")
        if po and po_blocked(c, po):
            raise ValueError("This order was stopped by the agent's checks, so it cannot be approved.")
        if po and accept_check(po, _approval_body(c, ref)) is False:
            raise ValueError("This order's rate is not the rate in the message that approving it would send, so it "
                             "cannot be approved.")
    c.execute("insert or ignore into approvals values(?,?,?,?,?,?)",
              (run_id, ref, kind, decision, ts, "human"))
    c.commit()
    row = c.execute("select decision, ts from approvals where run_id=? and ref=?", (run_id, ref)).fetchone()
    if row and row[0] != decision:  # the first decision stands: say which, never appear to have done the opposite
        raise AlreadyDecided(f"Already {'approved' if row[0] == 'approve' else 'rejected'} at {_ist_hm(row[1])}"
                             f"{' IST' if _ist_hm(row[1]) != str(row[1]) else ''}, in another tab. That decision stands.",
                             row[0])


def say(c: sqlite3.Connection, run_id: str, thread_id: str, text: str, ts: str, kind: str = "text",
        raw_path: str | None = None) -> None:
    """A person answering as a supplier. `kind` is text, photo, voice or pdf; `raw_path` a file under uploads/."""
    if kind == "text" and not text.strip():
        raise ValueError("empty message")
    if kind != "text" and not raw_path:
        raise ValueError("an upload needs a file")
    cols = {r[1] for r in c.execute("pragma table_info(human_inbound)")}
    if "kind" in cols:
        c.execute("insert into human_inbound(run_id, thread_id, text, ts, kind, raw_path) values(?,?,?,?,?,?)",
                  (run_id, thread_id, text, ts, kind, raw_path))
    else:
        c.execute("insert into human_inbound(run_id, thread_id, text, ts) values(?,?,?,?)",
                  (run_id, thread_id, text, ts))
    c.commit()


def media_path(raw: str, repo_root: Path, extra_roots: tuple[Path, ...] = ()) -> Path | None:
    """Resolve a message's raw_path; only files under world/, bench/ or an explicit extra root."""
    p = (repo_root / raw).resolve() if not Path(raw).is_absolute() else Path(raw).resolve()
    if not p.is_file():  # a run made in a since-removed git worktree: the same file inside this repo
        rel = re.sub(r"^.*?/bench/cache/wt-[0-9a-f]+/", "", raw)
        if rel != raw:
            p = (repo_root / rel).resolve()
    roots = [(repo_root / r).resolve() for r in MEDIA_ROOTS] + [Path(r).resolve() for r in extra_roots]
    return p if p.is_file() and any(p.is_relative_to(b) for b in roots) else None


def is_basket(run_dir: Path | None) -> bool:
    return bool(run_dir) and (Path(run_dir) / "items").is_dir()


def basket_view(c: sqlite3.Connection, run_id: str, buyer: dict, catalogue: list[dict], run_dir: Path) -> dict:
    """Agent FA12: one request with several items runs one child session per item under <run>/items/<run>-iN/;
    the parent run.db holds the mirrored events, the merged orders (one per supplier) and the owner's approvals.
    The owner sees every item's offers and conversations, and one approval card per supplier. Split against a
    single supplier is computed here, in code, from the latest landed price per unit of each item."""
    names = {i["sku"]: i["name"] for i in catalogue}
    out: dict = {"basket": True, "items": [], "threads": [], "table": [], "decisions": [], "audit": [],
                 "blocked": [], "per_msg": {}, "inbox": [], "story": {"request": {}, "po": {}, "asked": {}}}
    kids = []
    for p in (run_dir / "items").glob(f"{run_id}-i*"):
        tail = p.name.rsplit("-i", 1)[-1]
        if tail.isdigit() and (p / "run.db").exists():
            kids.append((int(tail), p))
    per_item: dict[str, dict[str, float]] = {}  # sku -> supplier -> latest complete landed per unit
    for n, cdir in sorted(kids):
        creq = _load_json(cdir / "request.json")
        sku = (creq.get("item") or {}).get("sku") or creq.get("sku")
        cc = connect(cdir / "run.db")
        try:
            try:
                v = view(cc, cdir.name, buyer, catalogue, cdir)
            except sqlite3.OperationalError:
                v = {"error": "not started yet"}
            try:
                st = cc.execute("select status from sessions where run_id=?", (cdir.name,)).fetchone()
            except sqlite3.OperationalError:
                st = None
        finally:
            cc.close()
        it = {"n": n, "sku": sku, "name": names.get(sku, sku), "qty": creq.get("qty"), "unit": creq.get("unit"),
              "run_id": cdir.name, "status": st[0] if st else None}
        if v.get("error"):
            out["items"].append(it | {"error": v["error"]})
            continue
        s = v.get("story") or {}
        it |= {"target": s.get("target"), "walk_away": s.get("walk_away")}
        out["items"].append(it)
        for t in v["threads"]:
            t["item"] = sku
        for r in v["table"]:
            r["item"] = sku
            lc = r.get("landed") or {}
            if lc.get("complete") and lc.get("total") is not None:
                per_item.setdefault(sku, {})[r["supplier_id"]] = float(lc["total"])
        for k in ("threads", "table", "decisions", "audit", "blocked"):
            out[k].extend(v.get(k) or [])
        out["per_msg"].update(v.get("per_msg") or {})
        for sid, a in (s.get("asked") or {}).items():
            out["story"]["asked"][f"{sid}:{sku}"] = a
        if not out["story"]["request"]:
            out["story"]["request"] = {k: s.get("request", {}).get(k) for k in ("site", "need_by")}
    out["story"]["request"]["items"] = [{"item": i["name"], "qty": i["qty"], "unit": i["unit"]} for i in out["items"]]
    qty = {i["sku"]: float(i["qty"] or 0) for i in out["items"]}
    target = {i["sku"]: i.get("target") for i in out["items"]}

    # the merged orders the parent raised, with the owner's decision on each
    decided = {}
    try:
        for ref, dec in c.execute("select ref, decision from approvals where run_id=?", (run_id,)):
            decided[ref] = dec
        evs = c.execute("select id, ref, body from events where kind='approval_needed' order by id").fetchall()
    except sqlite3.OperationalError:
        evs = []
    split = False
    for ev_id, ref, body in evs:
        b = json.loads(body or "{}")
        po = b.get("po") or {}
        split = split or bool(b.get("split"))
        dec = decided.get(ref or po.get("po_id"))
        sup_ = _fa51_superseded(c, po) or (None if dec else po_superseded(c, po, ev_id))
        out["inbox"].append({"kind": "po", "ref": ref or po.get("po_id"), "po": po, "status": po.get("status"),
                             "message": None, "why": None, "decision": None if sup_ else dec,
                             "shown": po_lines_shown(po), "superseded": sup_, "blocked": po_blocked(c, po),
                             "version": b.get("version"),
                             "supersedes": b.get("supersedes") or [], "accept": b.get("accept"),
                             "accept_matches": accept_check(po, b),
                             "valid_until": b.get("valid_until"),
                             "valid_until_unknown": bool(b.get("valid_until_unknown")),
                             # FA55: items of the basket this merged order does not cover (no valid offer yet)
                             "missing": b.get("missing") or po.get("missing") or [],
                             # FA64b: the owner's Take replaced another pending order; agent's own text, figures computed in code
                             "replaces_pending": b.get("replaces_pending")})
        lines = []
        for ln in po.get("lines") or []:
            per, sk = ln.get("landed_per_unit"), ln.get("sku")
            w = f"{names.get(sk, sk)}: {landed_words(per, ln.get('unit') or 'unit', ln)}"
            tg = target.get(sk)
            if per is not None and tg is not None:
                d = round(float(tg) - float(per))
                w += f", {inr(d)} under your target" if d > 0 else (", on your target" if d == 0 else f", {inr(-d)} over your target")
            lines.append(w)
        out["story"]["po"][ref or po.get("po_id")] = {"why": "; ".join(lines) + ".", "per_unit": None,
                                                     "terms": terms_words(po.get("advance_pct"), po.get("credit_days")),
                                                     "bargain": None}
    # split against the best single supplier, from the latest complete landed prices (plain Python)
    choice = {sk: min(sups.items(), key=lambda kv: kv[1]) for sk, sups in per_item.items() if sups}
    cmp: dict = {"split": split, "complete": len(choice) == len(qty) and bool(qty)}
    if cmp["complete"]:
        cmp["split_total"] = round(sum(per * qty[sk] for sk, (_sid, per) in choice.items()), 2)
        cmp["by_item"] = {sk: sid for sk, (sid, _per) in choice.items()}
        singles = {sid: round(sum(per_item[sk][sid] * qty[sk] for sk in qty), 2)
                   for sid in set.intersection(*(set(per_item.get(sk, {})) for sk in qty))}
        if singles:
            best = min(singles, key=singles.get)
            cmp |= {"single_supplier": best, "single_total": singles[best],
                    "saving": round(singles[best] - cmp["split_total"], 2)}
    out["compare"] = cmp
    # agent FA20/FA19: at the end, five plain lines per item and each item's purchase-order document
    osum_all = _load_json(run_dir / "summary.json").get("owner_summary") or {}
    osum = osum_all.get("items") or []
    if osum:
        out["owner_summary"] = {"lang": osum_all.get("lang") or osum[0].get("lang"), "items": [{"item": names.get(x.get("sku"), x.get("sku")), "lines": x.get("lines") or [],
                                           "document": str(run_dir / x["document"]) if x.get("document") else None}
                                          for x in osum]}
    # the parent's own notices (approval_voided on a merged card, agent's basket_partial at close)
    ex = _live_extras(c, run_dir)
    out["notices"], out["upstream"] = ex["notices"], ex["upstream"]
    return out
