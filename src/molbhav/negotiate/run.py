"""Runner: wires world + intake + match + simulator around `step`, applies the approval gate, and
writes the run outputs."""

from __future__ import annotations

import json
import time
from dataclasses import asdict
from datetime import UTC, datetime
from pathlib import Path

from molbhav.contracts import (
    AuditEvent,
    InboundMessage,
    PurchaseOrder,
    RunResult,
)
from molbhav.ledger import landed_cost
from molbhav.negotiate import timing
from molbhav.negotiate.engine import Services, all_terminal, attach_candidates, step
from molbhav.negotiate.frontier_intake import cascade_counts, cascade_events
from molbhav.negotiate.state import Event, Requirement, State
from molbhav.store import Store

MAX_TURNS = 40


def _git(*args: str) -> str:
    import subprocess
    from pathlib import Path

    try:
        return subprocess.run(["git", *args], cwd=Path(__file__).resolve().parents[3],
                              capture_output=True, text=True, timeout=20, check=False).stdout.strip()
    except (OSError, subprocess.SubprocessError):
        return ""


def delivery_status(stated: str | None, need_by: str | None, today: str) -> dict:
    """FA40b: what the approval card shows. `confirmed_by_supplier`: "yes" only when they named a date that is not
    in the past and not after need-by; "not_yet_stated" when they named none; "they_said" with the date otherwise."""
    if not stated:
        return {"confirmed_by_supplier": "not_yet_stated", "stated": None, "need_by": need_by,
                "text": f"delivery by {need_by}: not yet confirmed by the supplier" if need_by else "no delivery date"}
    ok = stated >= today and (not need_by or stated <= need_by)
    return {"confirmed_by_supplier": "yes" if ok else "they_said", "stated": stated, "need_by": need_by,
            "text": (f"delivery confirmed by the supplier: {stated}" if ok else f"they said {stated}, need-by is {need_by}")}


def _now() -> str:
    return datetime.now(UTC).isoformat(timespec="seconds")


def run_scenario(scenario_id: str, world, req: Requirement, sims: dict, intake, matcher, drafter,
                 out_dir: Path, run_id: str, config: str = "full", approve: str = "auto-deny",
                 today: str = "2026-12-02", store: Store | None = None, guard=None,
                 resume: bool = False, approval_timeout_s: float = 900,
                 owner_message: str | None = None, step_fn=None,
                 read_only: bool = False, settings: dict | None = None) -> RunResult:
    t0 = time.time()
    out_dir.mkdir(parents=True, exist_ok=True)
    store = store or Store(out_dir / "run.db", run_id)
    store.start_run(scenario_id, config, asdict(req))
    svc = Services(world, drafter, guard)
    step_fn = step_fn or step
    saved = store.load_state() if resume else None
    state = State.from_dict(saved) if saved else State(run_id, scenario_id, today, req, settings=dict(settings or {}))
    res = RunResult(run_id, scenario_id, config)  # type: ignore[arg-type]
    transcript = (out_dir / "transcript.jsonl").open("a")
    queue: list = []
    first_logged: set = set()
    turn_timings: list[dict] = []
    pending: dict[str, object] = {}  # thread_id -> accept message waiting for the owner

    def audit(tool, args, digest="", policy="allow", reason="", actor="agent"):
        store.audit(AuditEvent(_now(), state.step, actor, tool, args, policy, reason, digest))  # type: ignore[arg-type]

    def log_in(m):
        store.add_inbound(m)
        transcript.write(json.dumps({"dir": "in", **asdict(m)}, ensure_ascii=False) + "\n")

    def deliver(outs):
        for o in outs:
            if o.needs_approval:  # commits money: waits for the owner, never sent unattended
                o.sent = False
                pending[o.thread_id] = o
                store.add_outbound(o, "awaiting_approval", _now())
                audit("request_approval", {"out_id": o.out_id, "purpose": o.purpose},
                      f"message to {o.supplier_id} awaits owner approval", "allow",
                      "commits money")
            else:
                o.sent = True
                store.add_outbound(o, "sent", _now())
                queue.append(o)
            transcript.write(json.dumps({"dir": "out", **asdict(o)}, ensure_ascii=False) + "\n")
        for b in state.blocked[len(blocked_seen):]:
            store.add_outbound_blocked(b)
            audit("claim_check_blocked", {"thread": b["thread"], "attempt": b["attempt"]},
                  b["failures"][0], "deny", "unsupported claim or guard block")
        blocked_seen.extend(state.blocked[len(blocked_seen):])

    blocked_seen: list = list(state.blocked)
    try:
        if not state.threads:
            if owner_message:
                audit("owner_message", {"text": owner_message}, "noted; the claim check still applies",
                      actor="human")
            state, d, outs = step_fn(state, Event("start"), svc)
            store.add_decision(d)
            audit("decision", {"thread": d.thread_id, "action": d.action, "rules": d.rules},
                  d.reason)
            res.holds += d.action == "hold"
            deliver(outs)
        turns = 0
        def pressure():  # scripted suppliers keep writing even when the agent has gone quiet
            return [(sid, s) for sid, s in sims.items()
                    if hasattr(s, "has_more") and s.has_more() and not state.done]

        while (queue and not all_terminal(state) or pressure()) and turns < MAX_TURNS:
            turns += 1
            if queue and not all_terminal(state):
                o = queue.pop(0)
                if o.purpose == "decline":
                    continue
                tid, sid = o.thread_id, o.supplier_id
            else:
                sid, _s = pressure()[0]
                o, tid = None, next(t.thread_id for t in state.threads.values()
                                    if t.supplier_id == sid)
            timing.begin_turn()
            human = store.take_human_inbound(tid)
            t_wait = time.perf_counter()
            if human:  # a judge is playing this supplier: the simulator stays silent
                m = InboundMessage(f"{tid}-h{turns}", tid, sid,
                                   human[0]["ts"] or _now(), "text", raw_text=human[0]["text"],
                                   text=human[0]["text"], read_by="as_is")
            elif o is None:
                m = sims[sid].next_turn(tid, _now())
                if m is None:
                    continue
            else:
                m = sims[o.supplier_id].reply(o, _now())
                if m is None:
                    continue
            if not human:
                timing.add("wait_supplier", time.perf_counter() - t_wait)
            th_ = state.threads.get(m.thread_id)
            if hasattr(intake, "negotiating") and th_ is not None:
                # sie's intent model reads a reply as a counter once we have asked for less
                intake.negotiating = bool(th_.counters or th_.offer)
            try:
                m = intake.read(m)
                if read_only:
                    lines = []
                else:
                    with timing.timed("extract"):
                        lines = intake.extract(m)
            except Exception as exc:  # noqa: BLE001  # an unreadable input is asked about, not fatal
                audit("intake_failed", {"msg_id": m.msg_id, "kind": m.kind}, f"{type(exc).__name__}: "
                      f"{exc}"[:300], "deny", "could not read the message; asking the supplier")
                lines = []
            for ln in lines:
                if ln.sku is None:
                    with timing.timed("match"):
                        mr = matcher.match(ln.raw_item or (m.text or m.raw_text or ""),
                                           world.catalogue)
                    ln.sku, ln.match_score, ln.match_margin = mr.sku, mr.score, mr.margin
                    if (settings or {}).get("candidate_ask"):
                        attach_candidates(ln, mr, world)
                store.add_quote_line(ln, m.thread_id)
            log_in(m)
            for tool, args, digest, policy in cascade_events(intake, m.msg_id):
                audit(tool, args, digest, policy)
            rep = getattr(intake, "report", {}).get(m.msg_id)
            if rep and (rep["dropped"] or rep["disagreements"] or rep["errors"]):
                audit("grounding", {"msg_id": m.msg_id, **rep},
                      f"{len(rep['dropped'])} ungrounded value(s) dropped, "
                      f"{len(rep['disagreements'])} disagreement(s) with sie",
                      "deny" if rep["dropped"] else "allow", "value not found in the message text")
            for ln in lines:  # eval reads these: the typed line plus the ledger's landed cost
                it = world.catalogue.get(ln.sku) if ln.sku else None
                lc = landed_cost(ln, world.buyer, it, today) if it else None
                transcript.write(json.dumps(
                    {"dir": "quote", **asdict(ln), "msg_id": m.msg_id,
                     "landed_per_unit": lc.total if lc and lc.complete else None,
                     "landed_missing": lc.missing if lc else ["sku"]}, ensure_ascii=False) + "\n")
            with timing.exclusive("decide"):
                state, d, outs = step_fn(state, Event("reply", m, lines), svc)
            for t in state.threads.values():  # the supplier's first complete (merged) quote
                if t.first_total is not None and t.supplier_id not in first_logged:
                    first_logged.add(t.supplier_id)
                    transcript.write(json.dumps(
                        {"dir": "first_quote", "supplier_id": t.supplier_id, "msg_id": m.msg_id,
                         "landed_per_unit": t.first_total}) + "\n")
            store.add_decision(d)
            audit("decision", {"thread": d.thread_id, "action": d.action, "rules": d.rules,
                               "quote_lines": d.quote_line_ids}, d.reason,
                  "allow" if d.action not in ("hold", "decline") else "deny", d.reason)
            tm = timing.end_turn()
            turn_timings.append(tm)
            audit("timings", {"thread": d.thread_id, "msg_id": m.msg_id, "kind": m.kind, **tm},
                  f"turn {sum(v for k, v in tm.items() if k != 'wait_supplier'):.2f}s "
                  f"(waiting for the supplier {tm.get('wait_supplier', 0):.2f}s)")
            res.rounds += 1
            res.asks += d.action == "ask"
            res.holds += d.action == "hold"
            deliver(outs)
            store.save_state(state.to_dict())
        if not state.done:
            from molbhav.negotiate.engine import finalize

            state, d, outs = finalize(state, svc)
            if d is not None:
                store.add_decision(d)
                audit("decision", {"thread": d.thread_id, "action": d.action, "rules": d.rules},
                      d.reason)
                deliver(outs)
    except Exception as exc:  # noqa: BLE001  # a failed run is a result, not a crash
        res.error = f"{type(exc).__name__}: {exc}"
        audit("error", {}, res.error, "deny")
    finally:
        transcript.close()

    po = _finish(state, world, req, res, approve, store, pending, out_dir, audit, today,
                 approval_timeout_s)
    res.wall_s = round(time.time() - t0, 2)
    # best first quote among suppliers the owner's rules allowed: a held stranger's price is not
    # one we could have taken
    firsts = [t.first_total for t in state.threads.values()
              if t.first_total and t.status != "held" and not t.lower_bound]
    # same basis as landed_total: the whole requirement (all of req.qty), GST included
    item = world.catalogue[req.sku]
    qty_iu = req.qty * (1 if req.unit == item.unit else item.to_unit[req.unit])
    res.best_first_quote_total = round(min(firsts) * qty_iu, 2) if firsts else None
    alts = state.pos[0].get("alternatives", []) if state.pos else []
    if po:
        state.pos = [{**asdict(po), "alternatives": alts}]
    store.save_state(state.to_dict())
    store.export_audit_jsonl(out_dir / "audit.jsonl")
    run_d = asdict(res)
    run_d["timings"] = timing.summarize(turn_timings)
    run_d.update(cascade_counts([{"tool": r.get("tool"), "args": r.get("args")} for r in
                                 map(json.loads, (out_dir / "audit.jsonl").read_text().splitlines())]))
    run_d.update(code_commit=_git("rev-parse", "HEAD"),
                 code_dirty=bool(_git("status", "--porcelain", "--", "src", "tests")))
    (out_dir / "run.json").write_text(json.dumps(run_d, indent=2, sort_keys=True))
    if po:
        (out_dir / "po.json").write_text(
            json.dumps({**asdict(po), "alternatives": alts}, indent=2, ensure_ascii=False))
    (out_dir / "decisions.jsonl").write_text(
        "\n".join(json.dumps(x, ensure_ascii=False) for x in state.log) + "\n")
    store.close()
    return res


def _finish(state: State, world, req, res: RunResult, approve, store: Store, pending, out_dir,
            audit, today, timeout_s, po_n: int = 1) -> PurchaseOrder | None:
    if not state.po_supplier:
        return None
    th = next(t for t in state.threads.values() if t.supplier_id == state.po_supplier)
    item = world.catalogue[req.sku]
    lc = landed_cost(th.quote, world.buyer, item, today, allow_actual_freight=th.lower_bound)
    claimed = next((x["claimed_landed_per_unit"] for x in reversed(state.log)
                    if "claimed_landed_per_unit" in x), None)
    qty_iu = req.qty * (1 if req.unit == item.unit else item.to_unit[req.unit])
    po = PurchaseOrder(
        po_id=f"{state.run_id}-po{po_n}", supplier_id=th.supplier_id,
        lines=[{"sku": req.sku, "qty": req.qty, "unit": req.unit, "rate": lc.base, "supplier_rate": th.quote.rate,
                "rate_unit": th.quote.rate_unit, "landed_per_unit": lc.total,
                "landed_total": round(lc.total * qty_iu, 2), "trail": lc.trail, "trail_rows": getattr(lc, "trail_rows", []),
                "complete": lc.complete, "lower_bound": th.lower_bound, "freight_allowance": th.freight_allowance, "basis_not_firm": not th.basis_firm,
                "claimed_landed_per_unit": claimed,
                "deliver_by": req.need_by,  # FA40b: the buyer's term; "Deliver by <need-by>" on every order
                "delivery": delivery_status(th.quote.delivery_date, req.need_by, today),
                "quote": asdict(th.quote)}],
        total=round(lc.total * qty_iu, 2), advance_pct=th.quote.advance_pct or 0.0,
        credit_days=th.quote.credit_days, delivery_date=th.quote.delivery_date,
        status="awaiting_approval")
    from molbhav.negotiate.engine import alternatives

    alts = alternatives(state, th)
    res.deal, res.supplier_id, res.landed_total = True, th.supplier_id, po.total
    res.approvals_requested += 1
    audit("request_approval", {"po": po.po_id, "total": po.total, "mode": approve},
          f"PO awaiting owner approval ({approve})", "allow", "commits money")
    msg = pending.get(th.thread_id)
    state.pos = [{**asdict(po), "alternatives": alts}]
    store.save_state(state.to_dict())
    if approve == "ask":
        refs = [po.po_id] + ([msg.out_id] if msg else [])
        decision = store.wait_approval(po.po_id, timeout_s)
        if decision == "approve":
            po.status = "approved"
            audit("approve_po", {"po": po.po_id}, "approved by the owner", actor="human")
            if msg:
                msg.sent, msg.approved_by = True, "human"
                store.add_outbound(msg, "sent", _now())
        else:
            po.status = "rejected"
            res.deal = False
            audit("approve_po", {"po": po.po_id, "refs": refs},
                  "rejected by the owner" if decision else "approval timed out", "deny",
                  "owner did not approve", actor="human")
            if msg:
                store.add_outbound(msg, "rejected", _now())
    return po
