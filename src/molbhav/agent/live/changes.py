"""FA38: the owner changes their mind while threads are open: limit, date, quantity, drop a supplier, add one, cancel.
Each change applies to every open thread at once, open offers are re-checked against the new numbers (the owner decides
about any offer that now fits; nothing is accepted silently), suppliers hear about a changed quantity or date as a plain
claim-checked correction, a dropped supplier gets one polite close and nothing after, and the owner page shows what
changed and when (`requirement_changed`, `supplier_dropped`, `supplier_added`, `cancelled` events).

Owner action kinds (body): change_requirement {target?, walk_away?, need_by?, qty?}, drop_supplier (supplier_id),
add_supplier {supplier_id, mode?}, cancel {}."""

from __future__ import annotations

import re
from datetime import UTC, datetime

KINDS = ("change_requirement", "drop_supplier", "add_supplier", "cancel")
CLOSE = {
    "en": "Thank you for your time. We are not going ahead with this enquiry for now.",
    "hinglish": "Aapke samay ke liye shukriya. Abhi hum is enquiry par aage nahi badh rahe.",
    "hi": "आपके समय के लिए धन्यवाद। अभी हम इस पूछताछ पर आगे नहीं बढ़ रहे हैं।",
    "mr": "आपल्या वेळेबद्दल धन्यवाद. सध्या आम्ही या चौकशीवर पुढे जात नाही.",
}
CORRECTION = {
    "en": "Correction to our enquiry: we now need {qty} by {date}. Please confirm your rate for this.",
    "hinglish": "Sudhaar: ab humein {date} tak {qty} chahiye. Is ke liye rate confirm kar dijiye.",
    "hi": "सुधार: अब हमें {date} तक {qty} चाहिए। कृपया इसके लिए रेट कन्फर्म करें।",
    "mr": "दुरुस्ती: आता आम्हाला {date} पर्यंत {qty} हवे आहे. कृपया यासाठी दर कळवा.",
}
ACTIVE_NOT = {"stopped_by_owner", "walked", "declined", "held"}


def _live(s, th) -> bool:
    return th.status not in ACTIVE_NOT and not s.thread_blocked(th.thread_id)


def _say(s, th, key: str, text: str, claims=None, purpose: str = "other") -> bool:
    """One fixed message through the claim check and the guard, once per thread and key."""
    from molbhav.contracts import OutboundMessage
    from molbhav.negotiate.claims import check

    k = (th.thread_id, key)
    if k in s.told or s.thread_blocked(th.thread_id):
        return False
    s.told.add(k)
    out = OutboundMessage(out_id=f"{th.thread_id}-{key}-{s.state.step}", thread_id=th.thread_id, supplier_id=th.supplier_id,
                          lang=s._text_lang(text, th.lang), text=text, purpose=purpose,  # type: ignore[arg-type]
                          claims=[c for c in (claims or [])])
    rep = check(out, th, s.state, s.plan.world)
    out.claim_check_ok = rep.ok
    if not rep.ok:
        s.audit("claim_check_blocked", {"thread": th.thread_id, "failures": rep.failures[:3]}, "; ".join(rep.failures)[:200], "deny")
        return False
    if s.svc.guard is not None:
        model, verdict, score = s.svc.guard(text, th.lang)
        out.guard_model, out.guard_verdict, out.guard_score = model, verdict, score  # type: ignore[assignment]
        if verdict != "pass":
            return False
    s.deliver([out])
    return True


def _close(s, th) -> None:
    _say(s, th, "owner-close", CLOSE.get(th.lang) or CLOSE["en"])


def _correct(s, th) -> None:
    from molbhav.negotiate import human

    req = s.state.requirement
    qty, date = human.qty_text(req.qty, req.unit, th.lang), human.date_text(req.need_by or "", th.lang)
    if not date:
        return
    text = (CORRECTION.get(th.lang) or CORRECTION["en"]).format(qty=qty, date=date)
    claims = [{"text": qty, "kind": "quantity", "value": req.qty, "record_id": f"limit:{req.sku}"},
              {"text": date, "kind": "date", "value": req.need_by, "record_id": f"limit:{req.sku}"}]
    _say(s, th, f"owner-correction-{req.qty:g}-{req.need_by}", text, claims)


def apply(s, r: dict) -> None:
    kind, body = r["kind"], r.get("body") or {}
    if kind == "change_requirement":
        return _change(s, r, body)
    if kind == "cancel":
        return _cancel(s, r)
    sid = r.get("supplier_id") or body.get("supplier_id")
    if kind == "drop_supplier":
        return _drop(s, r, sid)
    if kind == "add_supplier":
        return _add(s, r, sid, body.get("mode") or "sim")
    s._owner_done(r, False, f"unknown change {kind}")


# ---------------------------------------------------------------------------------------- requirement
def _change(s, r: dict, body: dict) -> None:
    req = s.state.requirement
    lim = s.plan.world.limits(req.sku)
    today = datetime.now(UTC).date().isoformat()
    new = {"target": lim.target, "walk_away": lim.walk_away, "need_by": req.need_by, "qty": req.qty}
    for k in ("target", "walk_away", "qty"):
        if body.get(k) is not None:
            v = body[k]
            if not isinstance(v, int | float) or isinstance(v, bool) or v <= 0:
                return s._owner_done(r, False, f"{k} must be a positive number")
            new[k] = float(v)
    if body.get("need_by") is not None:
        d = str(body["need_by"])
        if not re.fullmatch(r"\d{4}-\d{2}-\d{2}", d) or d < today:
            return s._owner_done(r, False, "need_by must be a date from today on (YYYY-MM-DD)")
        new["need_by"] = d
    if new["target"] > new["walk_away"]:
        return s._owner_done(r, False, "the target cannot be above the walk-away limit")
    if new["qty"] > 100000:
        return s._owner_done(r, False, "that quantity is not plausible: confirm it before sending")
    changed = [k for k in new if new[k] != {"target": lim.target, "walk_away": lim.walk_away, "need_by": req.need_by,
                                            "qty": req.qty}[k]]
    if not changed:
        return s._owner_done(r, True, "nothing changed")
    before = {"target": lim.target, "walk_away": lim.walk_away, "need_by": req.need_by, "qty": req.qty}
    with s.lock:
        for d in s.plan.world.buyer.limits:
            if d["sku"] == req.sku:
                d["target"], d["walk_away"], d["need_by"] = new["target"], new["walk_away"], new["need_by"]
        req.qty, req.need_by = new["qty"], new["need_by"]
        s.store.emit("requirement_changed", "", "", "", {"before": before, "after": new, "changed": changed,
                                                         "by": "owner", "at": datetime.now(UTC).isoformat(timespec="seconds")})
        s.audit("requirement_changed", {"changed": changed, "before": before, "after": new}, "owner changed the request",
                "allow", "owner", "owner")
        notes = _recheck(s, changed)
        if "qty" in changed or "need_by" in changed:
            for th in s.state.threads.values():
                if _live(s, th):
                    _correct(s, th)
        s.store.save_state(s.state.to_dict())
    s._owner_done(r, True, "applied to every open thread: " + "; ".join(notes or ["no open offer was affected"]))


def _recheck(s, changed: list[str]) -> list[str]:
    """Every standing offer against the new numbers. Over walk-away: not accepted (an open order is withdrawn). Now inside
    after being out: the owner is asked, never accepted silently. Our own standing offer above the new walk-away is dropped."""
    from molbhav.ledger import landed_cost

    notes: list[str] = []
    req = s.state.requirement
    lim = s.plan.world.limits(req.sku)
    item = s.plan.world.catalogue[req.sku]
    stale = "qty" in changed or "need_by" in changed
    po = s.po_open["po"] if s.po_open else None
    if po is not None and po.status == "awaiting_approval":
        cur = (po.lines[0] or {}).get("landed_per_unit") if po.lines else None
        if stale or cur is None or cur > lim.walk_away + 1e-9:
            s._withdraw_po_for(po.supplier_id, "the owner changed the request: the order is no longer valid")
            th = s.state.threads.get(f"{s.run_id}-{po.supplier_id}")
            if th is not None:
                th.status = "quoted"
            notes.append("the open order was withdrawn")
    for th in s.state.threads.values():
        if th.offer is not None and th.offer.landed > lim.walk_away + 1e-9:
            th.offer = None  # our standing offer is above the new walk-away: never cited again
            notes.append(f"{th.supplier_id}: our old offer dropped")
        if th.quote is None or s.thread_blocked(th.thread_id):
            continue
        lc = landed_cost(th.quote, s.plan.world.buyer, item, s.state.today, allow_actual_freight=th.lower_bound)
        if not lc.complete or th.lower_bound:
            continue
        if th.status == "deal_ready" and (lc.total > lim.walk_away + 1e-9 or stale):
            th.status = "quoted"
            s._drop_pending(th.thread_id)
            notes.append(f"{th.supplier_id}: no longer accepted")
        elif th.status in ("declined", "handed_to_owner", "quoted", "standby", "asked", "countered") and lc.total <= lim.walk_away + 1e-9 \
                and not stale and ("fits", th.thread_id, lim.walk_away) not in s.told and "walk_away" in changed \
                and th.thread_id not in s.pending:  # an accept on their newer quote is already waiting: never ask about an older price
            s.told.add(("fits", th.thread_id, lim.walk_away))
            _ask_fits(s, th, lc, lim)
            notes.append(f"{th.supplier_id}: now inside your limit, you decide")
    return notes


def _ask_fits(s, th, lc, lim) -> None:
    name = s.plan.world.suppliers[th.supplier_id].name
    facts = {"supplier_id": th.supplier_id, "supplier": name, "thread_id": th.thread_id,
             "landed_per_unit": round(lc.total, 2), "unit": lc.unit, "walk_away": lim.walk_away, "target": lim.target,
             "quote_line_id": th.quote.quote_line_id, "trail": lc.trail, "trail_rows": getattr(lc, "trail_rows", []), "lower_bound": False,
             "choices": [{"id": "accept", "label": f"Take {name}'s price"}, {"id": "leave", "label": "Leave it"}]}
    text = (f"With your new limit (₹{round(lim.walk_away):,}), {name}'s price of ₹{round(lc.total):,} per {lc.unit} landed "
            "now fits. Take it? Nothing is accepted until you say so.")
    qid = s.store.ask_owner("limit_changed_offer", text, {"facts": facts})
    s.hold_questions[qid] = {"kind": "limit_changed_offer", "sid": th.supplier_id, "thread": th.thread_id,
                             "qline": th.quote.quote_line_id}
    s.store.emit("owner_question", th.thread_id, th.supplier_id, str(qid),
                 {"id": qid, "text": text, "kind": "limit_changed_offer", "facts": facts})


# ---------------------------------------------------------------------------------------- suppliers
def _drop(s, r: dict, sid: str | None) -> None:
    th = s.state.threads.get(f"{s.run_id}-{sid}") if sid else None
    if th is None:
        return s._owner_done(r, False, f"no thread for {sid}")
    with s.lock:
        if th.status != "stopped_by_owner":
            _close(s, th)  # one polite close, then nothing after
        s.store.emit("supplier_dropped", th.thread_id, sid, "", {"by": "owner",
                     "at": datetime.now(UTC).isoformat(timespec="seconds")})
    s._apply_owner_action({**r, "kind": "stop_thread"})


def _add(s, r: dict, sid: str | None, mode: str) -> None:
    from molbhav.negotiate.engine import add_supplier
    from molbhav.world.loaders import load_suppliers

    tid = f"{s.run_id}-{sid}"
    if not sid or tid in s.state.threads:
        return s._owner_done(r, False, f"{sid} is already in this run" if sid else "which supplier?")
    sup = next((x for x in load_suppliers() if x.supplier_id == sid), None)
    if sup is None:
        return s._owner_done(r, False, f"{sid} is not in the supplier directory")
    with s.lock:
        pl = s.plan
        pl.world.suppliers[sid] = sup
        pl.modes[sid] = mode
        if s.settings.get("engine") == "stub":
            from molbhav.agent.live.plan import Human
            from molbhav.negotiate.stubs import StubSupplier

            reg = getattr(pl.intake, "registry", {})
            pl.sims[sid] = Human() if mode == "human" else StubSupplier(
                sid, floor=52000.0 + 1500 * len(pl.sims), qty=float(s.state.requirement.qty), registry=reg)
        elif mode == "human":
            from molbhav.agent.live.plan import Human

            pl.sims[sid] = Human()
        else:
            from molbhav.world.runtime import live_sims

            got = live_sims(s.state.requirement.sku, modes={sid: s.settings.get("sim", "haiku")},
                            backend=s.settings.get("sim", "haiku"), mix=float(s.settings.get("sim_mix", 0.25)),
                            run_id=s.run_id, supplier_ids=[sid], cast=s.settings.get("cast"), persist_dir=s.dir)
            pl.sims.update(got["sims"])
        hints = getattr(getattr(pl.intake, "_inner", pl.intake), "lang_hints", None)
        if isinstance(hints, dict):
            hints[sid] = sup.lang
        outs = add_supplier(s.state, s.svc, sid)
        s.store.emit("supplier_added", tid, sid, "", {"by": "owner", "mode": mode,
                     "at": datetime.now(UTC).isoformat(timespec="seconds")})
        s.deliver(outs)
        s.store.save_state(s.state.to_dict())
    s._owner_done(r, True, f"{sup.name} added: the same enquiry was sent")


def _cancel(s, r: dict) -> None:
    with s.lock:
        po = s.po_open["po"] if s.po_open else None
        if po is not None and po.status == "awaiting_approval":
            s._withdraw_po_for(po.supplier_id, "the owner cancelled the request")
        for tid_ in list(s.pending):
            s._drop_pending(tid_)
        for th in list(s.state.threads.values()):
            if _live(s, th):
                _close(s, th)
        s.cancelled = True
        rows = s.store.db.execute("select id from owner_questions where answer is null or answer=''").fetchall()
        s.store.db.execute("update owner_questions set answer='cancelled_by_owner' where answer is null or answer=''")
        s.store.db.commit()
        s.hold_questions.clear()
        for (qid,) in rows:  # an open question must not outlive the request
            s.store.emit("owner_question_closed", "", "", str(qid), {"id": qid, "reason": "cancelled by you"})
        s.store.emit("cancelled", "", "", "", {"by": "owner", "at": datetime.now(UTC).isoformat(timespec="seconds")})
        s.audit("cancelled", {}, "the owner cancelled the request: every open supplier was closed politely", "allow", "owner", "owner")
        s.store.set_session(stop_requested=1)
    s._owner_done(r, True, "cancelled: open suppliers were told politely, nothing more is sent")
