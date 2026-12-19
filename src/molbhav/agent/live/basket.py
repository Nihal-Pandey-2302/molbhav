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
        self.qmap: dict[int, tuple[dict, int]] = {}  # our question id -> (child, the child's question id)
        self.t0 = time.time()
        self._voided: dict[str, list[str]] = {}  # supplier -> merged order ids voided, not yet linked to their replacement
        self._vn: dict[str, int] = {}

    # ---------------------------------------------------------------- setup
    def _child_request(self, item: dict) -> dict:
        from molbhav.world.runtime import live_sims

        r = self.request  # a supplier only answers for what it stocks: the world runtime says who that is
        sellers = set(live_sims(item["sku"], backend="scripted", run_id=self.run_id)["supplier_ids"])
        sups = {s: m for s, m in (r.get("suppliers") or {}).items() if s in sellers} or {s: "sim" for s in sorted(sellers)}
        child = {"item": {"sku": item["sku"]}, "qty": item["qty"], "unit": item["unit"], "text": r.get("text"),
                 "need_by": r.get("need_by"), "site": r.get("site"), "suppliers": sups,
                 "settings": {**(r.get("settings") or {}), "basket": False, "approve": "ask",
                              "approval_timeout_s": float(self.settings["approval_timeout_s"])}}
        if item.get("limits"):
            child["limits"] = {**(r.get("limits") or {}), **item["limits"]}
        elif r.get("limits"):
            child["limits"] = {k: v for k, v in r["limits"].items()
                               if k in ("max_advance_pct", "large_order_rupees", "min_history_orders_for_large")}
        return child

    def _start_children(self, resume: bool = False) -> None:
        for n, item in enumerate(self.request["items"], 1):
            cdir = self.dir / "items" / f"{self.run_id}-i{n}"
            cdir.mkdir(parents=True, exist_ok=True)
            if resume and (cdir / "request.json").exists():  # the same request the item started with
                req = json.loads((cdir / "request.json").read_text())
            else:
                req = self._child_request(item)
                (cdir / "request.json").write_text(json.dumps(req, indent=2, ensure_ascii=False))
            sess = LiveSession(cdir, req)
            ch = {"n": n, "sku": item["sku"], "dir": cdir, "run_id": cdir.name, "session": sess,
                  "seen": 0, "po": None, "status": None, "error": ""}

            def go(c=ch) -> None:
                try:
                    sess_ = c["session"]
                    c["status"] = sess_.resume() if resume and sess_.resumable() else sess_.run()
                except Exception as exc:  # noqa: BLE001  # one item failing never takes the others down
                    c["status"], c["error"] = "error", f"{type(exc).__name__}: {exc}"[:300]

            if resume and self._child_status(ch) in ("done", "stopped", "error"):
                ch["status"] = self._child_status(ch)  # it finished before the crash: nothing to restart

                def go(c=ch) -> None:
                    return None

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
                    self._child_changed(ch["po"]["supplier_id"])
                    continue  # the parent raises the merged order instead
                if e["kind"] == "decision" and e["body"].get("action") in ("po_superseded", "po_blocked", "po_withdrawn"):  # noqa: SIM102
                    if ch["po"] and ch["po"].get("po_id") == e["body"].get("po_id", e["ref"]):
                        sid = ch["po"]["supplier_id"]
                        ch["po"] = None  # that order is gone: the merged card built on it is voided, a new one waits for the replacement
                        self._child_changed(sid)
                if e["kind"] == "owner_question":  # the owner answers here; the answer goes down to the item session
                    b = e["body"]
                    pid = self.store.ask_owner(b.get("kind", "hold_decision"), b.get("text", ""),
                                               {"facts": b.get("facts", {})})
                    self.qmap[pid] = (ch, int(b["id"]))
                    self.store.emit("owner_question", e["thread_id"], e["supplier_id"], str(pid),
                                    {**body, "id": pid})
                    continue
                self.store.emit(e["kind"], e["thread_id"], e["supplier_id"], e["ref"], body)

    def _child_db(self, ch: dict) -> sqlite3.Connection:
        return sqlite3.connect(str(ch["dir"] / "run.db"), timeout=30)

    def _forward_answers(self) -> None:
        """An answer to a question we re-asked goes into the item session that asked it."""
        for pid, (ch, cq) in list(self.qmap.items()):
            ans = self.store.owner_answer(pid)
            if not ans:
                continue
            self.qmap.pop(pid)
            c = self._child_db(ch)
            with c:
                c.execute("update owner_questions set answer=? where id=?", (ans, cq))
            c.close()

    def _item_children_of(self, sid: str) -> list[dict]:
        return [c for c in self.children if sid in (c["session"].request.get("suppliers") or {})]

    def _forward_owner_actions(self) -> None:
        """The owner acts on the basket session; each action reaches the item sessions it concerns: a message goes to
        the first item thread of that supplier (once), stop/resume to all of them, a limit to every item."""
        for r in self.store.take_owner_actions():
            body = json.dumps(r.get("body") or {}, ensure_ascii=False)
            sid = r.get("supplier_id")
            targets = self.children if r["kind"] == "set_limit" else self._item_children_of(sid or "")
            if r["kind"] == "message":
                targets = targets[:1]
            if not targets:
                self.store.finish_owner_action(r["id"], {"ok": False, "text": f"no item session asks {sid}"})
                continue
            for ch in targets:
                c = self._child_db(ch)
                with c:
                    c.execute("insert into owner_actions(ts, kind, supplier_id, body) values(?,?,?,?)",
                              (r["ts"], r["kind"], sid, body))
                c.close()
            self.store.finish_owner_action(r["id"], {"ok": True, "text": f"passed to {len(targets)} item session(s)"})

    def _forward_human(self) -> None:
        """A person playing a supplier answers on the basket's page; each reply goes to the item thread it was for."""
        for ch in self.children:
            for sid, mode in (ch["session"].request.get("suppliers") or {}).items():
                if mode != "human":
                    continue
                for h in self.store.take_human_inbound(f"{ch['run_id']}-{sid}"):
                    c = self._child_db(ch)
                    with c:
                        c.execute("insert into human_inbound(run_id, thread_id, text, ts, kind, raw_path) "
                                  "values(?,?,?,?,?,?)", (ch["run_id"], f"{ch['run_id']}-{sid}", h["text"], h["ts"],
                                                          h["kind"], h["raw_path"]))
                    c.close()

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
            n = self._vn.get(sid, 0)
            po = {"po_id": f"{self.run_id}-po-{sid}" + (f"-v{n + 1}" if n else ""), "supplier_id": sid, "lines": lines,
                  "total": round(sum(p["total"] for p in pos), 2),  # summed here, in code
                  "advance_pct": max(p.get("advance_pct") or 0.0 for p in pos),
                  "credit_days": next((p["credit_days"] for p in pos if p.get("credit_days") is not None), None),
                  "delivery_date": max((p["delivery_date"] for p in pos if p.get("delivery_date")), default=None),
                  "status": "awaiting_approval", "items": [c["sku"] for c in chs],
                  "child_pos": {c["run_id"]: p["po_id"] for c, p in zip(chs, pos, strict=True)}}
            out.append({"po": po, "children": chs})
        return out

    def _child_changed(self, sid: str) -> None:
        """An item's order changed after the merged card was raised: the card is void (no Approve works on it)."""
        entry = self.merged.get(sid)
        if entry is None or entry["po"].get("status") != "awaiting_approval":
            return
        self._void_merged(sid, "an item's order changed after the card was shown")

    def _void_merged(self, sid: str, why: str) -> None:
        entry = self.merged.pop(sid, None)
        if entry is None:
            return
        old = entry["po"]["po_id"]
        entry["po"]["status"] = "superseded"
        self._voided.setdefault(sid, []).append(old)
        self._revoke = True
        self.store.emit("decision", "", sid, old, {"action": "po_superseded", "po_id": old, "reason": why})
        self.store.emit("notice", "", sid, "", {"code": "approval_voided", "text": "An item's price changed after you were shown "
                        "the order, so it was withdrawn. A new order card follows: please approve it again."})

    def _decide_children(self, entry: dict, decision: str) -> bool:
        cp = entry["po"].get("child_pos") or {}
        if decision == "approve" and any(not ch["po"] or ch["po"]["po_id"] not in cp.values() for ch in entry["children"]):
            return False  # the card no longer matches the item orders: nothing is released
        for ch in entry["children"]:
            c = sqlite3.connect(str(ch["dir"] / "run.db"), timeout=30)
            with c:
                c.execute("insert or ignore into approvals values(?,?,?,?,?,?)",
                          (ch["run_id"], ch["po"]["po_id"], "po", decision, _now(), "human"))
            c.close()
        return True

    # ---------------------------------------------------------------- FA31: resume after a crash
    def _checkpoint(self, raised: bool, decided: dict) -> None:
        """What the parent holds outside the item sessions: how far each item's events are mirrored, each item's
        order, the merged orders, which of our questions go to which item question, what the owner decided."""
        body = {"seen": {str(c["n"]): c["seen"] for c in self.children},
                "po": {str(c["n"]): c["po"] for c in self.children if c["po"]},
                "alternatives": {str(c["n"]): c.get("alternatives", []) for c in self.children if c["po"]},
                "merged": {sid: e["po"] for sid, e in self.merged.items()},
                "qmap": {str(pid): [ch["n"], cq] for pid, (ch, cq) in self.qmap.items()},
                "raised": raised, "decided": decided, "revoke": bool(getattr(self, "_revoke", False)), "partial_sig": getattr(self, "_partial_sig", None), "vn": dict(self._vn), "voided": {k: list(v) for k, v in self._voided.items()}}
        if body != getattr(self, "_ckpt", None):
            self._ckpt = body
            self.store.put_checkpoint(body)

    def resumable(self) -> bool:
        return bool(self.store.get_checkpoint())

    def _restore(self) -> tuple[bool, dict]:
        ck = self.store.get_checkpoint() or {}
        by_n = {str(c["n"]): c for c in self.children}
        for n, ch in by_n.items():
            ch["seen"] = int((ck.get("seen") or {}).get(n, 0))
            ch["po"] = (ck.get("po") or {}).get(n)
            ch["alternatives"] = (ck.get("alternatives") or {}).get(n, [])
        for pid, (n, cq) in (ck.get("qmap") or {}).items():
            if int(pid) not in self.qmap and self.store.owner_answer(int(pid)) is None and n in {str(k) for k in by_n} or str(n) in by_n and self.store.owner_answer(int(pid)):
                self.qmap[int(pid)] = (by_n[str(n)], int(cq))
        for sid, po in (ck.get("merged") or {}).items():
            chs = [c for c in self.children if c["po"] and c["po"]["supplier_id"] == sid]
            self.merged[sid] = {"po": po, "children": chs}
        self._vn = {k: int(v) for k, v in (ck.get("vn") or {}).items()}  # a re-raised card never gets an id a stored approval could match
        self._voided = {k: list(v) for k, v in (ck.get("voided") or {}).items()}
        self._revoke = bool(ck.get("revoke"))
        self._partial_sig = ck.get("partial_sig")  # a restart does not say the same partial release again  # a card voided before the crash is still owed a replacement
        self._ckpt = ck
        return bool(ck.get("raised")), dict(ck.get("decided") or {})

    def resume(self) -> str:
        """Pick the basket up again: each item session resumes from its own run.db, the parent from its checkpoint."""
        if not self.resumable():
            return self.run()
        self._start_children(resume=True)
        raised, decided = self._restore()
        self.store.emit("resumed", "", "", "", {"items": len(self.children), "raised": raised})
        self.store.set_session(status="running", phase="resumed")
        return self._run_loop(raised, decided)

    # ---------------------------------------------------------------- run
    def run(self) -> str:
        if len(self.request.get("items") or []) < 2:
            self.store.set_session(status="error", error="a basket needs two or more items")
            return "error"
        self.store.set_session(status="running", phase="starting", settings=json.dumps(self.settings),
                               since=_now())
        self._start_children()
        return self._run_loop(False, {})

    def _run_loop(self, raised: bool, decided: dict) -> str:
        try:
            while True:
                self._checkpoint(raised, decided)
                self._mirror()
                self._forward_owner_actions()
                self._forward_answers()
                self._forward_human()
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
                    self._raise_merged(decided)
                    raised = True
                elif raised and getattr(self, "_revoke", False) and alive and len(waiting) + sum(
                        1 for c in self.children if not c["thread"].is_alive()) == len(self.children):
                    self._revoke = False
                    self._raise_merged(decided)
                for sid, entry in list(self.merged.items()):
                    d = self.store.approval(entry["po"]["po_id"])
                    if d in ("approve", "reject") and sid not in decided:
                        if not self._decide_children(entry, d):
                            self._void_merged(sid, "the approval was for another version of the order")
                            continue
                        decided[sid] = d
                        entry["po"]["status"] = "approved" if d == "approve" else "rejected"
                        self.store.emit("decision", "", sid, entry["po"]["po_id"],
                                        {"action": f"po_{entry['po']['status']}", "reason": "owner decision",
                                         "items": entry["po"]["items"]})
                if decided:
                    self._partial_notice(decided)  # an item held back after the approval is told at once, not at the close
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

    def _raise_merged(self, decided: dict | None = None) -> None:
        for entry in self._merge():
            po = entry["po"]
            if po["supplier_id"] in self.merged or po["supplier_id"] in (decided or {}):
                continue  # already on the owner's screen (or decided): only a voided card is raised again
            sid = po["supplier_id"]
            replaced = self._voided.pop(sid, [])
            if replaced:
                self._vn[sid] = self._vn.get(sid, 0) + 1
                po["po_id"] = f"{self.run_id}-po-{sid}-v{self._vn[sid]}"
            self.merged[po["supplier_id"]] = entry
            self.store.set_session(status="running", phase="approval")
            self.store.emit("approval_needed", "", po["supplier_id"], po["po_id"], {
                "po": po, "alternatives": [], "items": po["items"], "supersedes": replaced,
                "missing": [c["sku"] for c in self.children if not c["po"]],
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

    def _owner_summary(self) -> dict | None:
        """Each item's own checked summary (written by its session) and its order document, in one place."""
        items = []
        for c in self.children:
            try:
                sm = json.loads((c["dir"] / "summary.json").read_text()).get("owner_summary")
            except (OSError, ValueError):
                sm = None
            doc = "po.html" if (c["dir"] / "po.html").exists() else None
            if sm or doc:
                items.append({"sku": c["sku"], "lang": (sm or {}).get("lang"), "lines": (sm or {}).get("lines", []),
                              "document": f"items/{c['dir'].name}/{doc}" if doc else None})
        return {"items": items} if items else None

    PARTIAL_TEXT = {  # noqa: RUF012
        "en": ("Sent {k} of {n}{sent}. {held} not sent: its price or terms changed after you approved, or its acceptance was "
               "withdrawn. Approve it again if the deal still stands."),
        "hinglish": ("{n} mein se {k} bhej diye{sent}. {held} nahi gaya: approve ke baad iska rate ya terms badal gaye, ya acceptance "
                     "wapas liya gaya. Deal ab bhi theek lage to dobara approve kijiye."),
        "hi": ("{n} में से {k} भेजे गए{sent}। {held} नहीं भेजा गया: आपकी मंज़ूरी के बाद इसका रेट या शर्तें बदल गईं, या स्वीकृति वापस ली गई। "
               "सौदा अब भी ठीक लगे तो दोबारा मंज़ूरी दें।"),
        "mr": ("{n} पैकी {k} पाठवले{sent}. {held} पाठवले नाही: तुमच्या मंजुरीनंतर त्याचा दर किंवा अटी बदलल्या, किंवा स्वीकृती मागे घेतली. "
               "व्यवहार अजूनही योग्य वाटत असेल तर पुन्हा मंजुरी द्या."),
    }

    def _display(self, sku: str) -> str:
        try:
            return self.children[0]["session"].plan.world.catalogue[sku].name
        except (KeyError, AttributeError, IndexError):
            return sku

    def _partial_notice(self, decided: dict, final: bool = False) -> None:
        """The owner approved the basket but some items' accepts did not go out (an item's price moved after the approval, its
        acceptance was withdrawn, ...): one plain line with a cause per item, emitted as soon as an item is held back (so the owner
        can approve it again while the supplier is still there) and again at close only if something changed."""
        if not any(d == "approve" for d in decided.values()):
            return
        sent, not_sent = [], []
        for c in self.children:
            try:
                st = Store(c["dir"] / "run.db", c["run_id"], live=True)
                ev = st.events_since(0)
                st.close()
            except sqlite3.Error:
                continue
            went = any(e["kind"] == "message_out" and e["body"].get("purpose") == "accept" and e["body"].get("status") == "sent" for e in ev)
            if went:
                sent.append(c["sku"])
                continue
            causes = [e["body"].get("cause") for e in ev if e["kind"] == "notice" and e["body"].get("code") == "approval_voided"]
            if causes or final:  # before the close an item that has not gone out and has no voided approval is still being released
                not_sent.append({"sku": c["sku"], "cause": causes[-1] if causes else "not_released"})
        if not not_sent:
            return
        sig = json.dumps([sent, not_sent], sort_keys=True)
        if sig == getattr(self, "_partial_sig", None):
            return
        self._partial_sig = sig
        from molbhav.agent.live.session import LiveSession  # noqa: F401

        try:
            lang = self.children[0]["session"].owner_lang()
        except (AttributeError, IndexError):
            lang = "en"
        tpl = self.PARTIAL_TEXT.get(lang, self.PARTIAL_TEXT["en"])
        names = lambda xs: ", ".join(self._display(x) for x in xs)
        self.store.emit("notice", "", "", "", {
            "code": "basket_partial", "cause": "partial_release", "sent": sent, "not_sent": not_sent, "final": final,
            "sent_names": [self._display(x) for x in sent], "not_sent_names": [self._display(n["sku"]) for n in not_sent],
            "text": tpl.format(k=len(sent), n=len(sent) + len(not_sent), sent=(": " + names(sent)) if sent else "",
                               held=names([n["sku"] for n in not_sent]))})

    def _close(self, decided: dict) -> str:
        self._partial_notice(decided, final=True)
        results = [{"sku": c["sku"], "status": c["status"], "error": c["error"],
                    "supplier": (c["po"] or {}).get("supplier_id"), "po": (c["po"] or {}).get("po_id"),
                    "outcome": None if c["po"] else self._last_reason(c)} for c in self.children]
        summary = {"run_id": self.run_id, "basket": True, "items": results,
                   "orders": [{**e["po"], "decision": decided.get(s)} for s, e in self.merged.items()],
                   "split": len(self.merged) > 1,
                   "total": round(sum(e["po"]["total"] for e in self.merged.values()), 2),
                   "owner_summary": self._owner_summary(),
                   "wall_s": round(time.time() - self.t0, 2)}
        (self.dir / "summary.json").write_text(json.dumps(summary, indent=2, ensure_ascii=False))
        errs = [r for r in results if r["status"] == "error"]
        status = "error" if errs and len(errs) == len(results) else "done"
        self.store.set_session(status=status, phase="closed", error=errs[0]["error"] if errs else "")
        self.store.close()
        return status
