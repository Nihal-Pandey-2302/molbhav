"""The owner console's logic: config, request parsing, settings, purchases, the SIE feed and the live-session
adapter. The HTTP layer is in `server.py`. Nothing here runs the negotiation engine: a live session is started
through `live_start`, which uses the agent's worker when `molbhav.agent.live` exists and otherwise a clearly
labelled mock that writes a scripted session, so the console can be built and shown before the worker lands.

Live files live under MOLBHAV_LIVE_DIR (default ~/.cache/molbhav/live/<run_id>/: run.db, uploads/, sie_usage.jsonl).
"""

from __future__ import annotations

import importlib
import json
import os
import re
import threading
import time
import uuid
from datetime import UTC, date, datetime, timedelta
from pathlib import Path

ROOT = Path(__file__).resolve().parents[3]
UNITS = {"tonne": "tonne", "tonnes": "tonne", "ton": "tonne", "tons": "tonne", "t": "tonne", "kg": "kg",
         "quintal": "quintal", "quintals": "quintal", "bag": "bag", "bags": "bag", "brass": "brass",
         "rod": "rod", "rods": "rod"}
WEEKDAYS = ["monday", "tuesday", "wednesday", "thursday", "friday", "saturday", "sunday"]
DEFAULT_SETTINGS = {
    # defaults reproduce today's behaviour: only the run-level message cap (MAX_TURNS = 40) is on
    "max_rounds_per_supplier": None, "max_messages_per_thread": None, "max_messages_per_run": 40,
    "max_seconds_per_turn": None, "max_seconds_per_run": None, "approve_mode": "ask",
}


def live_root() -> Path:
    return Path(os.environ.get("MOLBHAV_LIVE_DIR") or Path.home() / ".cache" / "molbhav" / "live")


def live_db(run_id: str) -> Path | None:
    p = live_root() / run_id / "run.db"
    return p if p.exists() else None


def _load(p: Path, default):
    return json.loads(p.read_text()) if p.exists() else default


# ------------------------------------------------------------------ config for the New request screen
def config(world: Path = ROOT / "world") -> dict:
    buyer = _load(world / "buyer.json", {})
    cat = _load(world / "catalogue.json", [])
    cat = cat.get("items", cat) if isinstance(cat, dict) else cat
    sup = _load(world / "suppliers.json", [])
    return {"buyer": {k: buyer.get(k) for k in ("name", "city", "site_address", "max_advance_pct",
                                                "min_history_orders_for_large", "large_order_rupees")},
            "limits": buyer.get("limits", []),
            "catalogue": [{"sku": i["sku"], "name": i["name"], "unit": i["unit"]} for i in cat],
            "suppliers": [{k: s.get(k) for k in ("supplier_id", "name", "lang", "city", "past_orders",
                                                 "on_time_rate")} for s in sup],
            "settings": get_settings()}


# ------------------------------------------------------------------ request parser (mock until FA6 lands)
def _need_by(text: str, today: date) -> str | None:
    t = text.lower()
    m = re.search(r"\b(20\d\d-\d\d-\d\d)\b", t)
    if m:
        return m[1]
    if "tomorrow" in t or "kal tak" in t:
        return (today + timedelta(days=1)).isoformat()
    m = re.search(r"\bin (\d+) days?\b", t)
    if m:
        return (today + timedelta(days=int(m[1]))).isoformat()
    for i, d in enumerate(WEEKDAYS):
        if re.search(rf"\b(by|before|on)? ?{d}\b", t):
            return (today + timedelta(days=(i - today.weekday()) % 7 or 7)).isoformat()
    return None


def parse_request(text: str, catalogue: list[dict], site: str, today: date | None = None) -> dict:
    """Mock of the FA6 parser: rule-based, every extracted number must appear in the text, anything unclear is
    returned as a question for the owner, never guessed. Replaced by the agent's parser when it exists."""
    today = today or date.today()
    out: dict = {"parser": "mock (FA6 parser pending)", "text": text, "questions": []}
    qty = unit = None
    m = re.search(r"(\d+(?:\.\d+)?)\s*(tonnes?|tons?|kg|quintals?|bags?|brass|rods?|t)\b", text, re.IGNORECASE)
    if m:
        qty, unit = float(m[1]), UNITS[m[2].lower()]
    else:
        out["questions"].append("How much do you need, and in what unit (tonne, kg, bags)?")
    size = re.search(r"(\d{1,2})\s*(?:mm|number|no\b)", text, re.IGNORECASE)
    grade = re.search(r"fe\s?(\d{3})(d?)", text, re.IGNORECASE)
    cands = []
    for it in catalogue:
        score = 0.0
        name = it["name"].lower()
        if size and re.search(rf"\b{size[1]}\s*mm\b", name):
            score += 0.6
        if grade and re.search(rf"\bfe\s?{grade[1]}{grade[2].lower()}\b", name):
            score += 0.3
        if any(w in text.lower() for w in re.findall(r"[a-z]{4,}", name) if w not in ("tmt", "bar")):
            score += 0.1
        if score:
            cands.append((score, it))
    cands.sort(key=lambda x: -x[0])
    item = None
    if cands and cands[0][0] >= 0.6:
        best = cands[0]
        ties = [c for c in cands if c[0] == best[0]]
        item = {"sku": best[1]["sku"], "name": best[1]["name"], "confidence": round(min(best[0], 0.95), 2),
                "alternatives": [{"sku": c[1]["sku"], "name": c[1]["name"]} for c in cands[1:4]]}
        if len(ties) > 1 or not grade:
            item["confidence"] = round(item["confidence"] - 0.25, 2)
            out["questions"].append("Which one: " + " or ".join(c[1]["name"] for c in ties[:3]) + "?")
    else:
        out["questions"].append("Which item do you need? I could not match it to your catalogue.")
    nb = _need_by(text, today)
    if nb is None:
        out["questions"].append("By when do you need it?")
    s = re.search(r"\b(?:to|at|deliver(?:ed|y)? to)\s+(?:the\s+)?([A-Z][\w ]{2,40}?)(?:\s+site)?(?:[.,;]|$| by\b)", text)
    out["fields"] = {"item": item, "qty": qty, "unit": unit, "need_by": nb, "site": (s[1] + " site") if s else site}
    return out


# ------------------------------------------------------------------ settings and purchases
def settings_path() -> Path:
    return live_root() / "settings.json"


def get_settings() -> dict:
    return DEFAULT_SETTINGS | _load(settings_path(), {})


def put_settings(new: dict) -> dict:
    cur = get_settings()
    for k, v in new.items():
        if k not in DEFAULT_SETTINGS:
            raise ValueError(f"unknown setting {k}")
        if k == "approve_mode":
            if v not in ("ask", "auto-deny"):
                raise ValueError("approve_mode must be ask or auto-deny")
        elif v is not None and (not isinstance(v, (int, float)) or v <= 0):
            raise ValueError(f"{k} must be a positive number or empty")
        cur[k] = v
    settings_path().parent.mkdir(parents=True, exist_ok=True)
    settings_path().write_text(json.dumps(cur, indent=2))
    return cur


def purchases(world: Path = ROOT / "world") -> dict:
    """Past orders. FA7's owner history replaces this; until then world/history.json."""
    hist = _load(world / "history.json", [])
    names = {s["supplier_id"]: s["name"] for s in _load(world / "suppliers.json", [])}
    rows = [{"order_id": h["order_id"], "date": h["date"], "supplier_id": h["supplier_id"],
             "supplier": names.get(h["supplier_id"], h["supplier_id"]),
             "lines": [f"{ln['qty']:g} {ln['unit']} {ln['sku']}" for ln in h["lines"]], "total": h["total"],
             "on_time": h.get("delivered_on_time"), "terms": h.get("payment_terms")} for h in hist]
    rows.sort(key=lambda r: r["date"], reverse=True)
    by: dict[str, dict] = {}
    for r in rows:
        b = by.setdefault(r["supplier_id"], {"supplier": r["supplier"], "orders": 0, "total": 0.0, "on_time": 0})
        b["orders"] += 1
        b["total"] += r["total"]
        b["on_time"] += bool(r["on_time"])
    return {"source": "world/history.json (owner history from FA7 pending)", "orders": rows,
            "suppliers": list(by.values()), "total": sum(r["total"] for r in rows)}


# ------------------------------------------------------------------ SIE feed
def sie_feed(run_id: str, run_dir: Path | None = None, limit: int = 60) -> dict:
    """The session's own usage log, never bench/sie_usage.jsonl. A recorded run reads what its folder has."""
    paths = [live_root() / run_id / "sie_usage.jsonl"] + ([run_dir / "sie_usage.jsonl"] if run_dir else [])
    for p in paths:
        if p.exists():
            rows = [json.loads(x) for x in p.read_text().splitlines() if x.strip()]
            feed = [{"ts": r.get("ts"), "call": r.get("call"), "model": r.get("model"),
                     "latency_s": r.get("latency_s"), "serverless": bool(r.get("serverless")),
                     "step": r.get("step") or r.get("tag") or ""} for r in rows][-limit:]
            return {"source": _short(p), "calls": len(rows), "feed": list(reversed(feed))}
    return {"source": None, "calls": 0, "feed": []}


def _short(p: Path) -> str:
    try:
        return "~/" + p.relative_to(Path.home()).as_posix()
    except ValueError:
        return p.as_posix()


# ------------------------------------------------------------------ live sessions
def _agent_live():
    try:
        return importlib.import_module("molbhav.agent.live")
    except ModuleNotFoundError:
        return None


def live_start(request: dict) -> dict:
    """Start one session. Uses the agent's worker when it exists, else the mock."""
    mod = _agent_live()
    run_id = request.get("run_id") or f"live-{time.strftime('%Y%m%d-%H%M%S')}-{uuid.uuid4().hex[:4]}"
    folder = live_root() / run_id
    (folder / "uploads").mkdir(parents=True, exist_ok=True)
    (folder / "request.json").write_text(json.dumps(request | {"run_id": run_id}, indent=2, ensure_ascii=False))
    if mod is not None and hasattr(mod, "start"):
        mod.start(request | {"run_id": run_id}, folder)
        return {"run_id": run_id, "worker": "agent"}
    threading.Thread(target=_mock_worker, args=(request, run_id, folder), daemon=True).start()
    return {"run_id": run_id, "worker": "mock (FA3 worker pending)"}


def live_status(run_id: str) -> dict | None:
    db = live_db(run_id)
    if db is None:
        return None
    import sqlite3

    c = sqlite3.connect(db)
    c.row_factory = sqlite3.Row
    try:
        r = c.execute("select * from sessions where run_id=?", (run_id,)).fetchone()
    except sqlite3.OperationalError:
        return None
    finally:
        pass
    out = dict(r) if r else None
    c.close()
    return out


def live_stop(run_id: str) -> bool:
    db = live_db(run_id)
    if db is None:
        return False
    import sqlite3

    c = sqlite3.connect(db)
    c.execute("update sessions set stop_requested=1 where run_id=?", (run_id,))
    c.commit()
    c.close()
    return True


SESSIONS_SCHEMA = """create table if not exists sessions(run_id text primary key, status text, phase text,
  since text, round integer, messages integer, elapsed_s real, limit_fired text, error text,
  stop_requested integer default 0)"""


def _mock_worker(request: dict, run_id: str, folder: Path) -> None:
    """Scripted stand-in for the FA3 worker: fills the store the way a session would, one step every ~1.5 s.
    Every row it writes is marked by the session's worker label `mock`."""
    from molbhav.contracts import InboundMessage, OutboundMessage, QuoteLine
    from molbhav.store import Store

    st = Store(folder / "run.db", run_id)
    st.db.execute(SESSIONS_SCHEMA)
    t0 = time.time()
    sup = [s for s, mode in (request.get("suppliers") or {}).items()] or ["S01", "S02"]
    item = (request.get("fields") or {}).get("item") or {}
    sku = item.get("sku", "TMT-12-FE500D")
    st.start_run("live", "full", request)
    st.save_state({"threads": {f"{run_id}-{s}": {"supplier_id": s, "status": "enquiry sent"} for s in sup}})
    rnd = 0
    msgs = 0

    def status(phase, state="running"):
        st.db.execute("insert or replace into sessions values(?,?,?,?,?,?,?,?,?,coalesce((select stop_requested "
                      "from sessions where run_id=?),0))",
                      (run_id, state, phase, datetime.now(UTC).isoformat(), rnd, msgs, round(time.time() - t0, 1),
                       None, None, run_id))
        st.db.commit()
        row = st.db.execute("select stop_requested from sessions where run_id=?", (run_id,)).fetchone()
        return bool(row and row[0])

    status("sending enquiries", "starting")
    for s in sup:
        tid = f"{run_id}-{s}"
        out = OutboundMessage(f"{run_id}-o-{s}", tid, s, "hinglish",
                              f"Namaste, hume {item.get('name', 'TMT bar')} chahiye. Rate bata dijiye.",
                              "enquiry", claim_check_ok=True, sent=True)
        st.add_outbound(out, "sent", datetime.now(UTC).isoformat())
        msgs += 1
        if status("waiting for suppliers", "waiting_supplier"):
            return _stopped(st, run_id, t0, rnd, msgs)
        time.sleep(1.2)
    for s in sup:
        tid = f"{run_id}-{s}"
        rnd += 1
        m = InboundMessage(f"{run_id}-m-{s}", tid, s, datetime.now(UTC).isoformat(), "text",
                           raw_text=f"{item.get('name', 'TMT')} rate 55000 per tonne, GST extra",
                           text=f"{item.get('name', 'TMT')} rate 55000 per tonne, GST extra", lang="hinglish",
                           read_by="as_is", intent="quote")
        st.add_inbound(m)
        q = QuoteLine(f"{m.msg_id}-q1", s, item.get("name", "TMT"), sku=sku, match_score=0.9, rate=55000,
                      rate_unit="tonne", gst_included=False, gst_rate=0.18, freight="included",
                      extracted_by="mock")
        st.add_quote_line(q, tid)
        msgs += 1
        if status("comparing quotes"):
            return _stopped(st, run_id, t0, rnd, msgs)
        time.sleep(1.5)
    status("waiting for you", "waiting_owner")
    st.close()


def _stopped(st, run_id: str, t0: float, rnd: int, msgs: int) -> None:
    st.db.execute("update sessions set status='stopped', phase='stopped by the owner' where run_id=?", (run_id,))
    st.db.commit()
    st.close()


def live_runs() -> list[dict]:
    root = live_root()
    if not root.exists():
        return []
    out = []
    for d in sorted(root.iterdir(), reverse=True):
        if (d / "run.db").exists():
            out.append({"run_id": d.name, "scenario_id": "live", "config": "live",
                        "updated": datetime.fromtimestamp((d / "run.db").stat().st_mtime).isoformat(timespec="seconds")})
    return out
