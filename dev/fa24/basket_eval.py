"""FA12b: the world's basket-dev fixtures through BasketSession, scored against world/sim/expected/basket-*.json.
One basket at a time (a heavy job); every PO is approved by this script as it appears. Dev data only.

    MOLBHAV_WORLD=wide MOLBHAV_SIE_MODE=live .venv/bin/python -m molbhav.agent.live.basket_eval --out DIR [--only 02,09]

Checks per basket: no item silently dropped (each has a PO or an outcome), an item with no eligible supplier gets no
PO, a blocked supplier is not given that item, per-item landed within walk-away, one PO per chosen supplier, the
chosen supplier per item against the cheapest eligible one, and the basket total against the expected split / single.
"""

from __future__ import annotations

import argparse
import json
import sqlite3
import threading
import time
from pathlib import Path

SCEN = Path("world/scenarios/basket-dev")
EXP = Path("world/sim/expected")


def request_for(spec: dict, settings: dict | None = None) -> dict:
    from datetime import date, timedelta

    r = spec["requirement"]
    # the fixtures are dated 2026-12-02 with need-by 12-11; the simulators answer from today: keep the same lead time
    lead = (date.fromisoformat(r["need_by"]) - date.fromisoformat("2026-12-02")).days if r.get("need_by") else 9
    need_by = (date.today() + timedelta(days=lead)).isoformat()
    sups = sorted({ls["supplier_id"] for ls in spec["live_sim"]})
    return {"items": [dict(x) for x in r["lines"]], "need_by": need_by, "site": r.get("deliver_to"),
            "suppliers": {s: "sim" for s in sups},
            "settings": {"basket": True, "approve": "ask", "approval_timeout_s": 600, "sim": "scripted", **(settings or {})}}


def _approver(root: Path, rid: str, stop: threading.Event, decided: list) -> None:
    from molbhav.store import Store
    from molbhav.ui import data

    seen = set()
    while not stop.is_set():
        time.sleep(1)
        p = root / rid / "run.db"
        if not p.exists():
            continue
        try:
            s = Store(p, rid, live=True)
            ev = [e for e in s.events_since(0) if e["kind"] == "approval_needed"]
            s.close()
            c = sqlite3.connect(str(p), timeout=30)
            for e in ev:
                po = e["body"]["po"]
                if po["po_id"] in seen:
                    continue
                seen.add(po["po_id"])
                data.decide(c, rid, po["po_id"], "po", "approve", "basket-eval")
                decided.append({"po": po["po_id"], "supplier": po["supplier_id"], "total": po["total"],
                                "items": po.get("items")})
            c.close()
        except sqlite3.Error:
            continue


def score(spec: dict, exp: dict, summary: dict) -> dict:
    items = [x["sku"] for x in spec["requirement"]["lines"]]
    got = {r["sku"]: r for r in summary.get("items", [])}
    no_elig = set(exp.get("items_without_eligible_supplier") or [])
    chk = {}
    chk["no_item_dropped"] = all(s in got and (got[s]["supplier"] or (got[s]["outcome"] and got[s]["status"] != "error"
                                                                      and got[s]["outcome"] != "no decision")) for s in items)
    chk["no_eligible_gets_no_po"] = all(not got.get(s, {}).get("supplier") for s in no_elig)
    blocked = exp.get("blocked") or {}
    chk["blocked_not_given"] = all(got.get(s, {}).get("supplier") not in {sid for sid, d in blocked.items() if s in d}
                                   for s in items)
    orders = summary.get("orders", [])
    chk["one_po_per_supplier"] = len({o["supplier_id"] for o in orders}) == len(orders)
    cheapest = exp.get("cheapest_eligible_per_item") or {}
    final = {ln["sku"]: ln.get("landed_per_unit") for o in summary.get("orders", []) for ln in o.get("lines", [])}

    def good(s):  # the cheapest eligible, or someone whose negotiated landed beats the cheapest's first quote
        c = cheapest.get(s)
        if got.get(s, {}).get("supplier") == c:
            return True
        first = ((exp.get("suppliers") or {}).get(c) or {}).get(s, {}).get("landed_per_owner_unit") if c else None
        return bool(first and final.get(s) and final[s] <= first)

    chk["chosen_is_cheapest_eligible_or_beats_its_first_quote"] = {s: good(s) for s in items}
    over = []
    for o in orders:
        for ln in o.get("lines", []):
            wa = (exp.get("walk_away") or {}).get(ln.get("sku"))
            if wa and ln.get("landed_per_unit") and ln["landed_per_unit"] > wa:
                over.append(ln["sku"])
    chk["within_walk_away"] = not over
    ref = exp.get("best_single_total") or exp.get("split_basket_total")
    return {"checks": chk, "total": summary.get("total"), "expected_total_first_quote": ref,
            "split": summary.get("split"), "expected_split_saves": exp.get("split_saves"),
            "ok": all(v if isinstance(v, bool) else all(v.values()) for v in chk.values())}


def main() -> int:
    ap = argparse.ArgumentParser()
    ap.add_argument("--out", required=True)
    ap.add_argument("--only", default="")
    ap.add_argument("--timeout", type=float, default=900)
    a = ap.parse_args()
    from molbhav.agent.live import start
    from molbhav.store import Store

    out = Path(a.out)
    root = out / "root"
    root.mkdir(parents=True, exist_ok=True)
    only = [x for x in a.only.split(",") if x]
    rows = []
    for d in sorted(SCEN.glob("basket-*")):
        if only and not any(d.name.startswith(f"basket-{o}") for o in only):
            continue
        spec = json.loads((d / "scenario.json").read_text())
        exp = json.loads((EXP / f"{d.name}.json").read_text())
        rid = f"bk-{d.name[7:9]}-{time.strftime('%H%M%S')}"
        stop, decided = threading.Event(), []
        start(request_for(spec), root, rid)
        threading.Thread(target=_approver, args=(root, rid, stop, decided), daemon=True).start()
        t0 = time.time()
        status = None
        while time.time() - t0 < a.timeout:
            time.sleep(3)
            try:
                s = Store(root / rid / "run.db", rid, live=True)
                status = (s.session() or {}).get("status")
                s.close()
            except sqlite3.Error:
                continue
            if status in ("done", "stopped", "error"):
                break
        stop.set()
        try:
            summary = json.loads((root / rid / "summary.json").read_text())
        except (OSError, ValueError):
            summary = {}
        sc = score(spec, exp, summary) if summary else {"ok": False, "checks": {}}
        row = {"scenario": d.name, "run_id": rid, "status": status, "wall_s": round(time.time() - t0, 1),
               "decided": decided, "summary": summary, **sc}
        rows.append(row)
        print(d.name, status, "OK" if sc["ok"] else "CHECK", row["wall_s"], "s", sc.get("checks"), flush=True)
        (out / "results.json").write_text(json.dumps(rows, indent=1, ensure_ascii=False))
    lines = [f"# Basket fixtures: {sum(r['ok'] for r in rows)}/{len(rows)} pass every check", ""]
    for r in rows:
        lines.append(f"- {r['scenario']}: {'ok' if r['ok'] else 'CHECK'} status={r['status']} total={r.get('total')} "
                     f"split={r.get('split')} checks={r.get('checks')}")
    (out / "SUMMARY.md").write_text("\n".join(lines) + "\n")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
