"""FA12: a basket (two or more items) in one live session.

Each item runs as its own child session under `<run>/items/` (own state, threads, limits, claim
checks and guard), side by side in this process. The parent mirrors the children's events into its
own feed (tagged with the item), and once every child that found a deal waits for approval it raises
ONE purchase order per chosen supplier: the lines of every item bought from that supplier, summed
in code. The owner's decision on a merged order is written to each child, which then releases (or
withdraws) its own accept and writes its own history. Suppliers must be simulated (no human page)
and the setting `basket` must be on.

Request: {"items": [{"sku", "qty", "unit", "limits": {"target", "walk_away"}?}, ...], "need_by",
          "site", "suppliers": {"S04": "sim", ...}, "settings": {"basket": true, ...}}
"""

from __future__ import annotations

import json
import sqlite3
import threading
import time
from datetime import UTC, datetime
from pathlib import Path

from molbhav.agent.live.session import LiveSession
from molbhav.agent.live.settings import merge
from molbhav.store import Store


def _now() -> str:
    return datetime.now(UTC).isoformat(timespec="seconds")


class BasketSession:
    def __init__(self, run_dir: Path, request: dict, poll_s: float = 0.3):
        self.dir = Path(run_dir)
        self.run_id = self.dir.name
        self.request = request
        self.settings = merge(request.get("settings"))
        self.poll_s = poll_s
        self.store = Store(self.dir / "run.db", self.run_id, live=True)
        self.children: list[dict] = []
        self.merged: dict[str, dict] = {}  # supplier_id -> merged PO waiting for the owner
        self.t0 = time.time()

    # ---------------------------------------------------------------- setup
    def _child_request(self, item: dict) -> dict:
        from molbhav.sim.supplier import sellers_of

        r = self.request
        sellers = set(sellers_of(item["sku"]))  # a supplier only answers for what it stocks
        sups = {s: m for s, m in (r.get("suppliers") or {}).items() if s in sellers} or {s: "sim" for s in sorted(sellers)}
        child = {"item": {"sku": item["sku"]}, "qty": item["qty"], "unit": item["unit"],
                 "need_by": r.get("need_by"), "site": r.get("site"), "suppliers": sups,
                 "settings": {**(r.get("settings") or {}), "basket": False, "approve": "ask",
                              "approval_timeout_s": float(self.settings["approval_timeout_s"])}}
        if item.get("limits"):
            child["limits"] = {**(r.get("limits") or {}), **item["limits"]}
        elif r.get("limits"):
            child["limits"] = {k: v for k, v in r["limits"].items()
                               if k in ("max_advance_pct", "large_order_rupees", "min_history_orders_for_large")}
        return child

    def _start_children(self) -> None:
        for n, item in enumerate(self.request["items"], 1):
            cdir = self.dir / "items" / f"{self.run_id}-i{n}"
            cdir.mkdir(parents=True, exist_ok=True)
            req = self._child_request(item)
            (cdir / "request.json").write_text(json.dumps(req, indent=2, ensure_ascii=False))
            sess = LiveSession(cdir, req)
            ch = {"n": n, "sku": item["sku"], "dir": cdir, "run_id": cdir.name, "session": sess,
                  "seen": 0, "po": None, "status": None, "error": ""}

            def go(c=ch) -> None:
                try:
                    c["status"] = c["session"].run()
                except Exception as exc:  # noqa: BLE001  # one item failing never takes the others down
                    c["status"], c["error"] = "error", f"{type(exc).__name__}: {exc}"[:300]

            ch["thread"] = threading.Thread(target=go, name=f"item-{n}", daemon=True)
            self.children.append(ch)
        for ch in self.children:
            ch["thread"].start()

    # ---------------------------------------------------------------- mirroring
    def _mirror(self) -> None:
        for ch in self.children:
            try:
                s = Store(ch["dir"] / "run.db", ch["run_id"], live=True)
                evs = s.events_since(ch["seen"])
                s.close()
            except sqlite3.Error:
                continue
            for e in evs:
                ch["seen"] = e["id"]
                body = {**e["body"], "item": ch["sku"]}
                if e["kind"] == "approval_needed":
                    ch["po"] = e["body"]["po"]
                    ch["alternatives"] = e["body"].get("alternatives", [])
                    continue  # the parent raises the merged order instead
                self.store.emit(e["kind"], e["thread_id"], e["supplier_id"], e["ref"], body)

    def _child_status(self, ch: dict) -> str | None:
        try:
            s = Store(ch["dir"] / "run.db", ch["run_id"], live=True)
            st = (s.session() or {}).get("status")
            s.close()
            return st
        except sqlite3.Error:
            return None

    # ---------------------------------------------------------------- merged purchase orders
    def _merge(self) -> list[dict]:
        by: dict[str, list[dict]] = {}
        for ch in self.children:
            if ch["po"]:
                by.setdefault(ch["po"]["supplier_id"], []).append(ch)
        out = []
        for sid, chs in by.items():
            pos = [c["po"] for c in chs]
            lines = [ln for p in pos for ln in p["lines"]]
            po = {"po_id": f"{self.run_id}-po-{sid}", "supplier_id": sid, "lines": lines,
                  "total": round(sum(p["total"] for p in pos), 2),  # summed here, in code
                  "advance_pct": max(p.get("advance_pct") or 0.0 for p in pos),
                  "credit_days": next((p["credit_days"] for p in pos if p.get("credit_days") is not None), None),
                  "delivery_date": max((p["delivery_date"] for p in pos if p.get("delivery_date")), default=None),
                  "status": "awaiting_approval", "items": [c["sku"] for c in chs],
                  "child_pos": {c["sku"]: p["po_id"] for c, p in zip(chs, pos, strict=True)}}
            out.append({"po": po, "children": chs})
        return out

    def _decide_children(self, entry: dict, decision: str) -> None:
        for ch in entry["children"]:
            c = sqlite3.connect(str(ch["dir"] / "run.db"), timeout=30)
            with c:
                c.execute("insert or ignore into approvals values(?,?,?,?,?,?)",
                          (ch["run_id"], ch["po"]["po_id"], "po", decision, _now(), "human"))
            c.close()

    # ---------------------------------------------------------------- run
    def run(self) -> str:
        bad = [s for s, m in (self.request.get("suppliers") or {}).items() if m == "human"]
        if bad or len(self.request.get("items") or []) < 2:
            self.store.set_session(status="error", error="a basket needs two or more items and simulated "
                                   "suppliers (no human supplier page)")
            return "error"
        self.store.set_session(status="running", phase="starting", settings=json.dumps(self.settings),
                               since=_now())
        self._start_children()
        raised, decided = False, {}
        try:
            while True:
                self._mirror()
                self.store.set_session(
                    messages=sum(c["session"].sent_total for c in self.children),
                    round=sum(c["session"].turns for c in self.children),
                    elapsed_s=round(time.time() - self.t0, 1))
                if self.store.stop_requested():
                    for ch in self.children:
                        s = Store(ch["dir"] / "run.db", ch["run_id"], live=True)
                        s.set_session(stop_requested=1)
                        s.close()
                states = [self._child_status(c) for c in self.children]
                alive = [c for c in self.children if c["thread"].is_alive()]
                waiting = [c for c, st in zip(self.children, states, strict=True)
                           if st == "waiting_owner" and c["po"]]
                if not raised and alive and len(waiting) + sum(
                        1 for c, st in zip(self.children, states, strict=True)
                        if not c["thread"].is_alive()) == len(self.children):
                    self._raise_merged()
                    raised = True
                for sid, entry in list(self.merged.items()):
                    d = self.store.approval(entry["po"]["po_id"])
                    if d in ("approve", "reject") and sid not in decided:
                        decided[sid] = d
                        entry["po"]["status"] = "approved" if d == "approve" else "rejected"
                        self._decide_children(entry, d)
                        self.store.emit("decision", "", sid, entry["po"]["po_id"],
                                        {"action": f"po_{entry['po']['status']}", "reason": "owner decision",
                                         "items": entry["po"]["items"]})
                if not alive:
                    break
                if raised and len(decided) == len(self.merged):
                    for ch in alive:
                        ch["thread"].join(timeout=1)
                time.sleep(self.poll_s)
        finally:
            for ch in self.children:
                ch["thread"].join(timeout=30)
            self._mirror()
        return self._close(decided)

    def _raise_merged(self) -> None:
        for entry in self._merge():
            po = entry["po"]
            self.merged[po["supplier_id"]] = entry
            self.store.set_session(status="running", phase="approval")
            self.store.emit("approval_needed", "", po["supplier_id"], po["po_id"], {
                "po": po, "alternatives": [], "items": po["items"],
                "split": len({c["po"]["supplier_id"] for c in self.children if c["po"]}) > 1})

    def _last_reason(self, ch: dict) -> str:
        """Why an item has no order: the last decision recorded for it."""
        try:
            s = Store(ch["dir"] / "run.db", ch["run_id"], live=True)
            ds = [e["body"] for e in s.events_since(0) if e["kind"] == "decision"]
            s.close()
        except sqlite3.Error:
            return ""
        return f"{ds[-1].get('action')}: {ds[-1].get('reason')}" if ds else "no decision"

    def _close(self, decided: dict) -> str:
        results = [{"sku": c["sku"], "status": c["status"], "error": c["error"],
                    "supplier": (c["po"] or {}).get("supplier_id"), "po": (c["po"] or {}).get("po_id"),
                    "outcome": None if c["po"] else self._last_reason(c)} for c in self.children]
        summary = {"run_id": self.run_id, "basket": True, "items": results,
                   "orders": [{**e["po"], "decision": decided.get(s)} for s, e in self.merged.items()],
                   "split": len(self.merged) > 1,
                   "total": round(sum(e["po"]["total"] for e in self.merged.values()), 2),
                   "wall_s": round(time.time() - self.t0, 2)}
        (self.dir / "summary.json").write_text(json.dumps(summary, indent=2, ensure_ascii=False))
        errs = [r for r in results if r["status"] == "error"]
        status = "error" if errs and len(errs) == len(results) else "done"
        self.store.set_session(status=status, phase="closed", error=errs[0]["error"] if errs else "")
        self.store.close()
        return status
