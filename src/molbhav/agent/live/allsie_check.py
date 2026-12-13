"""FA24: one scripted session on engine=all-sie that exercises what the owner sees, and a check of each
piece. The frontier backend is never built (settings engine=all-sie), so a leak shows as a failure here.

    python -m molbhav.agent.live.allsie_check --out DIR [--timeout 600]

Checks: owner summary, PO document, "why this price" on counter/accept decisions, owner actions (limit
change, message, stop a supplier), a basket fixture, owner-request parsing, the candidate ask."""

from __future__ import annotations

import argparse
import json
import sqlite3
import threading
import time
from datetime import UTC, datetime
from pathlib import Path


def _wait(root: Path, rid: str, timeout: float) -> str | None:
    from molbhav.store import Store

    t0, status = time.time(), None
    while time.time() - t0 < timeout:
        time.sleep(2)
        try:
            s = Store(root / rid / "run.db", rid, live=True)
            status = (s.session() or {}).get("status")
            s.close()
        except sqlite3.Error:
            continue
        if status in ("done", "stopped", "error"):
            break
    return status


def _events(root: Path, rid: str) -> list[dict]:
    from molbhav.store import Store

    s = Store(root / rid / "run.db", rid, live=True)
    ev = s.events_since(0)
    s.close()
    return ev


def _act(root: Path, rid: str, kind: str, sid: str | None, body: dict) -> int:
    c = sqlite3.connect(str(root / rid / "run.db"), timeout=30)
    cur = c.execute("insert into owner_actions(ts, kind, supplier_id, body) values(?,?,?,?)",
                    (datetime.now(UTC).isoformat(), kind, sid, json.dumps(body, ensure_ascii=False)))
    c.commit()
    n = cur.lastrowid
    c.close()
    return n


def _results(root: Path, rid: str) -> list[dict]:
    c = sqlite3.connect(str(root / rid / "run.db"), timeout=30)
    rows = [{"id": r[0], "kind": r[1], "result": json.loads(r[2]) if r[2] else None}
            for r in c.execute("select id, kind, result from owner_actions order by id")]
    c.close()
    return rows


def single(root: Path, timeout: float) -> dict:
    from molbhav.agent.live import start
    from molbhav.agent.live.basket_eval import _approver
    from molbhav.agent.live.load import DEFAULT_REQUEST

    req = json.loads(json.dumps(DEFAULT_REQUEST))
    req["settings"] = {"engine": "all-sie", "approve": "ask", "approval_timeout_s": 600, "sim": "scripted"}
    rid = f"fa24-single-{time.strftime('%H%M%S')}"
    start(req, root, rid)
    stop, decided = threading.Event(), []
    threading.Thread(target=_approver, args=(root, rid, stop, decided), daemon=True).start()
    acted = False
    t0, status = time.time(), None
    while time.time() - t0 < timeout:
        time.sleep(2)
        ev = _events(root, rid)
        if not acted and sum(e["kind"] == "message_out" for e in ev) >= 3:  # mid-run owner actions
            _act(root, rid, "set_limit", None, {"key": "max_rounds", "value": 4})
            _act(root, rid, "message", "S04", {"text": "Please ask if the rate holds for 3 days."})
            _act(root, rid, "stop_thread", "S02", {})
            acted = True
        from molbhav.store import Store

        s = Store(root / rid / "run.db", rid, live=True)
        status = (s.session() or {}).get("status")
        s.close()
        if status in ("done", "stopped", "error"):
            break
    stop.set()
    d = root / rid
    ev = _events(root, rid)
    summary = json.loads((d / "summary.json").read_text()) if (d / "summary.json").exists() else {}
    decisions = [e for e in ev if e["kind"] == "decision"]
    priced = [e for e in decisions if (e["body"] or {}).get("action") in ("counter", "accept")]
    kinds = sorted({e["kind"] for e in ev})
    po_docs = sorted(p.name for p in d.glob("po*"))
    acts = _results(root, rid)
    leaks = [e for e in ev if e["kind"] == "notice" and e["ref"] in ("api_fallback",)]
    return {
        "run_id": rid, "status": status, "acted": acted, "event_kinds": kinds,
        "owner_summary": bool(summary.get("owner_summary")) if isinstance(summary, dict) else False,
        "summary_keys": sorted(summary) if isinstance(summary, dict) else [],
        "po_files": po_docs, "po_supplier": (summary.get("po") or {}).get("supplier_id"),
        "priced_decisions": len(priced),
        "with_why": sum(bool((e["body"] or {}).get("why")) for e in priced),
        "owner_actions": acts, "api_fallback_notices": len(leaks),
        "frontier_calls": _frontier_calls(d),
    }


def _frontier_calls(d: Path) -> int:
    n = 0
    for name in ("spend.jsonl",):
        p = d / name
        if p.exists():
            n += sum('"claude' in line or "anthropic" in line.lower() for line in p.read_text().splitlines())
    return n


def basket(root: Path, timeout: float, only: str) -> dict:
    from molbhav.agent.live import start
    from molbhav.agent.live.basket_eval import EXP, SCEN, _approver, request_for, score

    d = next(SCEN.glob(f"basket-{only}*"))
    spec = json.loads((d / "scenario.json").read_text())
    exp = json.loads((EXP / f"{d.name}.json").read_text())
    rid = f"fa24-bk{only}-{time.strftime('%H%M%S')}"
    start(request_for(spec, {"engine": "all-sie"}), root, rid)
    stop, decided = threading.Event(), []
    threading.Thread(target=_approver, args=(root, rid, stop, decided), daemon=True).start()
    status = _wait(root, rid, timeout)
    stop.set()
    try:
        summary = json.loads((root / rid / "summary.json").read_text())
    except (OSError, ValueError):
        summary = {}
    return {"run_id": rid, "status": status, "scenario": d.name, "decided": decided,
            "score": score(spec, exp, summary) if summary else None,
            "owner_summary": bool(summary.get("owner_summary"))}


def owner_requests(limit: int) -> dict:
    """The owner parser on all-sie: Gemma, not the frontier model."""
    import os
    import tempfile

    os.environ["MOLBHAV_OWNER_DB"] = str(Path(tempfile.mkdtemp(prefix="fa24-owner-")) / "owner.db")
    from molbhav.agent.live import owner_eval
    from molbhav.agent.live.plan import default_parser

    D = owner_eval.D
    parser = default_parser({"engine": "all-sie", "effort": "low"}, "fa24-owner")
    rows = json.loads((D / "labels.json").read_text())[:limit]
    res = []
    for r in rows:
        p = parser(r["text"], r["today"])
        res.append(owner_eval.score(r, p, r["text"]))
    return {"n": len(res), "ok": sum(x["ok"] for x in res),
            "failed": [{k: x[k] for k in ("msg_id", "lang", "kind", "text", "questions")}
                       for x in res if not x["ok"]]}


def main() -> int:
    ap = argparse.ArgumentParser()
    ap.add_argument("--out", required=True)
    ap.add_argument("--timeout", type=float, default=600)
    ap.add_argument("--basket", default="01")
    ap.add_argument("--owner-limit", type=int, default=20)
    ap.add_argument("--only", default="", help="comma list of: single,basket,owner")
    a = ap.parse_args()
    out = Path(a.out)
    root = out / "root"
    root.mkdir(parents=True, exist_ok=True)
    want = [x for x in a.only.split(",") if x] or ["single", "basket", "owner"]
    rep: dict = {}
    if "single" in want:
        rep["single"] = single(root, a.timeout)
    if "basket" in want:
        rep["basket"] = basket(root, a.timeout, a.basket)
    if "owner" in want:
        rep["owner_requests"] = owner_requests(a.owner_limit)
    (out / "report.json").write_text(json.dumps(rep, indent=1, ensure_ascii=False, default=str))
    print(json.dumps(rep, indent=1, ensure_ascii=False, default=str)[:4000])
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
