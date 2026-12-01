"""Runner: wires world + intake + match + simulator around `step`, writes the run outputs."""

from __future__ import annotations

import json
import time
from dataclasses import asdict
from datetime import UTC, datetime
from pathlib import Path

from molbhav.contracts import (
    AuditEvent,
    InboundMessage,
    LandedCost,
    PurchaseOrder,
    RunResult,
)
from molbhav.ledger import landed_cost
from molbhav.negotiate.engine import Services, all_terminal, step
from molbhav.negotiate.state import Event, Requirement, State
from molbhav.store import Store

MAX_TURNS = 40


def _now() -> str:
    return datetime.now(UTC).isoformat(timespec="seconds")


def run_scenario(scenario_id: str, world, req: Requirement, sims: dict, intake, matcher, drafter,
                 out_dir: Path, run_id: str, config: str = "full", approve: str = "auto-deny",
                 today: str = "2026-12-02", store: Store | None = None,
                 approver=None, resume: bool = False) -> RunResult:
    t0 = time.time()
    out_dir.mkdir(parents=True, exist_ok=True)
    store = store or Store(out_dir / "run.db", run_id)
    store.start_run(scenario_id, config, asdict(req))
    svc = Services(world, drafter)
    state = State.from_dict(store.load_state()) if resume and store.load_state() else State(
        run_id, scenario_id, today, req)
    res = RunResult(run_id, scenario_id, config)  # type: ignore[arg-type]
    transcript = (out_dir / "transcript.jsonl").open("a")
    queue: list = []

    def audit(tool, args, digest="", policy="allow", reason="", actor="agent"):
        store.audit(AuditEvent(_now(), state.step, actor, tool, args, policy, reason, digest))  # type: ignore[arg-type]

    def deliver(outs):
        for o in outs:
            if o.needs_approval:
                res.approvals_requested += 1
            store.add_outbound(o, "sent", _now())
            transcript.write(json.dumps({"dir": "out", **asdict(o)}, ensure_ascii=False) + "\n")
            queue.append(o)

    try:
        if not state.threads:
            state, d, outs = step(state, Event("start"), svc)
            store.add_decision(d)
            audit("start", {"suppliers": req.supplier_ids}, d.reason)
            deliver(outs)
        turns = 0
        while queue and not all_terminal(state) and turns < MAX_TURNS:
            turns += 1
            o = queue.pop(0)
            if o.purpose in ("decline",):
                continue
            m: InboundMessage = sims[o.supplier_id].reply(o, _now())
            m = intake.read(m)
            lines = intake.extract(m)
            for ln in lines:
                if ln.sku is None:
                    mr = matcher.match(ln.raw_item, world.catalogue)
                    ln.sku, ln.match_score, ln.match_margin = mr.sku, mr.score, mr.margin
                store.add_quote_line(ln, m.thread_id)
            store.add_inbound(m)
            transcript.write(json.dumps({"dir": "in", **asdict(m)}, ensure_ascii=False) + "\n")
            state, d, outs = step(state, Event("reply", m, lines), svc)
            store.add_decision(d)
            audit("decide", {"thread": d.thread_id, "action": d.action, "rules": d.rules},
                  d.reason)
            res.rounds += 1
            res.asks += d.action == "ask"
            res.holds += d.action == "hold"
            deliver(outs)
            store.save_state(state.to_dict())
    except Exception as exc:  # noqa: BLE001  # a failed run is a result, not a crash
        res.error = f"{type(exc).__name__}: {exc}"
        audit("error", {}, res.error, "deny")
    finally:
        transcript.close()

    res.unsupported_claims = 0  # blocked drafts never reach a supplier: only sent messages count
    if state.blocked:
        audit("claim_check_blocked", {"drafts": len(state.blocked)}, state.blocked[-1]["failures"][0],
              "deny", "unsupported claim")
    po = _finish(state, world, req, res, approve, approver, out_dir, audit, today)
    res.wall_s = round(time.time() - t0, 2)
    firsts = [t.first_total for t in state.threads.values() if t.first_total]
    res.best_first_quote_total = min(firsts) if firsts else None
    store.save_state(state.to_dict())
    store.export_audit_jsonl(out_dir / "audit.jsonl")
    (out_dir / "run.json").write_text(json.dumps(asdict(res), indent=2, sort_keys=True))
    if po:
        (out_dir / "po.json").write_text(json.dumps(asdict(po), indent=2, ensure_ascii=False))
    (out_dir / "decisions.jsonl").write_text(
        "\n".join(json.dumps(x, ensure_ascii=False) for x in state.log) + "\n")
    store.close()
    return res


def _finish(state: State, world, req, res: RunResult, approve, approver, out_dir, audit,
            today) -> PurchaseOrder | None:
    if not state.po_supplier:
        return None
    th = next(t for t in state.threads.values() if t.supplier_id == state.po_supplier)
    item = world.catalogue[req.sku]
    lc: LandedCost = landed_cost(th.quote, world.buyer, item, today)
    qty_iu = req.qty * (1 if req.unit == item.unit else item.to_unit[req.unit])
    po = PurchaseOrder(
        po_id=f"{state.run_id}-po1", supplier_id=th.supplier_id,
        lines=[{"sku": req.sku, "qty": req.qty, "unit": req.unit, "rate": th.quote.rate,
                "rate_unit": th.quote.rate_unit, "landed_per_unit": lc.total,
                "landed_total": round(lc.total * qty_iu, 2), "trail": lc.trail}],
        total=round(lc.total * qty_iu, 2), advance_pct=th.quote.advance_pct or 0.0,
        credit_days=th.quote.credit_days, delivery_date=th.quote.delivery_date,
        status="awaiting_approval")
    res.deal, res.supplier_id, res.landed_total = True, th.supplier_id, po.total
    audit("request_approval", {"po": po.po_id, "total": po.total},
          f"PO awaiting owner approval ({approve})", "allow", "commits money")
    if approve == "ask" and approver is not None:
        if approver(po):
            po.status = "approved"
            audit("approval", {"po": po.po_id}, "approved by owner", actor="human")
        else:
            po.status = "rejected"
            res.deal = False
            audit("approval", {"po": po.po_id}, "rejected or timed out", "deny", actor="human")
    return po
