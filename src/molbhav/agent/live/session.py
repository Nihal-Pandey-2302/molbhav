"""A live session: one owner's request, several supplier threads side by side, each answered by a
simulator or by a person. The same engine, rules, claim check and guard as the measured runner
(`negotiate.engine.step`); this module only schedules turns, applies limits, waits for the owner
and writes what the console follows (`sessions`, `events`, `owner_questions`, `human_inbound`)."""

from __future__ import annotations

import json
import re
import sqlite3
import threading
import time
from concurrent.futures import ThreadPoolExecutor
from dataclasses import asdict
from datetime import UTC, datetime
from pathlib import Path
from typing import ClassVar

from molbhav.agent.live import changes, directed, status_answer
from molbhav.agent.live import plan as planmod
from molbhav.agent.live.settings import limits_data, merge
from molbhav.contracts import AuditEvent, InboundMessage, RunResult
from molbhav.negotiate import timing
from molbhav.negotiate.engine import Services, all_terminal, finalize, step
from molbhav.negotiate.frontier_intake import cascade_counts, cascade_events
from molbhav.negotiate.state import TERMINAL, Event, State
from molbhav.store import Store


def _now() -> str:
    return datetime.now(UTC).isoformat(timespec="seconds")


from molbhav.negotiate.engine import NO_RANGE_ASK

AWAITING_LINE = {
    "en": "Thank you. Our owner is approving this now; we will confirm to you shortly.",
    "hinglish": "Shukriya. Hamare owner approval de rahe hain, jaldi hi aapko confirm karte hain.",
    "hi": "धन्यवाद। हमारे मालिक अभी मंज़ूरी दे रहे हैं, जल्दी ही आपको पुष्टि करेंगे।",
    "mr": "धन्यवाद. आमचे मालक आत्ता मंजुरी देत आहेत, लवकरच तुम्हाला खात्री देऊ.",
}
UPLOAD_LINE = {  # the unreadable-file notice in the thread's language (the check's own English stays for English threads)
    "hinglish": "Yeh file hum padh nahi paaye. Kripya rate text message mein type karke bhej dijiye.",
    "hi": "यह फ़ाइल हम पढ़ नहीं पाए। कृपया रेट टेक्स्ट मैसेज में टाइप करके भेज दीजिए।",
    "mr": "ही फाइल आम्हाला वाचता आली नाही. कृपया दर टेक्स्ट मेसेजमध्ये टाइप करून पाठवा.",
}
TIMEBOX_LINE = {  # the round is closed on our side: no figure, no reason beyond the plain fact, no promise
    "en": "Thank you for your time. We are closing this round now; your quote is noted. If our owner wants to go ahead we will write to you.",
    "hinglish": "Aapke samay ke liye shukriya. Hum abhi yeh round band kar rahe hain; aapka quote note kar liya hai. Owner aage badhna chahenge to hum aapko likhenge.",
    "hi": "आपके समय के लिए धन्यवाद। हम अभी यह राउंड बंद कर रहे हैं; आपका कोटेशन नोट कर लिया है। मालिक आगे बढ़ना चाहेंगे तो हम आपको लिखेंगे।",
    "mr": "तुमच्या वेळेबद्दल धन्यवाद. आम्ही आत्ता हा राउंड बंद करत आहोत; तुमचे कोटेशन नोंदवले आहे. मालकांना पुढे जायचे असेल तर आम्ही तुम्हाला लिहू.",
}
RESERVE_LINE = {  # a holding line, no figures and no claim beyond "we will check with our owner"
    "en": "Noted, thank you. We will check with our owner and get back to you.",
    "hinglish": "Theek hai, shukriya. Owner se confirm karke aapko batate hain.",
    "hi": "ठीक है, धन्यवाद। हम मालिक से पुष्टि करके आपको बताते हैं।",
    "mr": "ठीक आहे, धन्यवाद. मालकांशी खात्री करून तुम्हाला कळवतो.",
}

class LiveSession:
    def __init__(self, run_dir: Path, request: dict, plan: planmod.Plan | None = None,
                 poll_s: float = 0.25, parser=None):
        self.dir = Path(run_dir)
        self.run_id = self.dir.name
        self.request = request
        self.settings = merge(request.get("settings"))
        self.plan = plan
        self.parser = parser
        self.poll_s = poll_s
        self.store = Store(self.dir / "run.db", self.run_id, live=True)
        self.lock = threading.RLock()  # state, store and decisions
        self.read_lock = threading.Lock()  # intake keeps per-message flags
        self.pool = ThreadPoolExecutor(max_workers=8, thread_name_prefix="turn")
        self.aux = ThreadPoolExecutor(max_workers=8, thread_name_prefix="aux")
        self.inflight: set = set()
        self._turn_t0: dict[str, float] = {}
        self._turn_threads: dict[str, int] = {}  # FA57: threads with a turn in progress (who an outage is holding up)
        from molbhav.agent.live.upstream import Upstream

        self.upstream = Upstream(self.store, self._waiting_threads, lambda code: self._notice_text(code), self.run_id)
        self.t0 = time.time()
        self.turns = 0
        self.sent_total = 0
        self.sent_times: list[float] = []  # when each message went out, for the hourly cap
        self.sent_thread: dict[str, int] = {}
        self.stopped_threads: set[str] = set()
        self.limit_fired = ""
        self.turn_timings: list[dict] = []
        self.cancelled = False  # FA38: the owner cancelled the request (summary status "cancelled")
        self._directed: dict[str, object] = {}  # FA36c: msg_id -> directed.Directed, filled beside the screen
        self.pending: dict[str, object] = {}  # thread -> accept message waiting for the owner
        self.stage_anchor: float | None = None  # when the first supplier reply came in (the timebox runs from here)
        self.timeboxed = False                # stage timebox fired (settings stage_timebox_s)
        self.timebox_closed: set[str] = set()  # threads told the round is closed: a late reply is recorded, not answered
        self.take_replaces: dict[str, dict] = {}  # supplier -> the pending accept the owner's Take replaced (shown on its card)
        self.last_out: dict[str, float] = {}  # thread -> when we last sent something
        self.last_in: dict[str, float] = {}   # thread -> when they last wrote
        self._noticed: set[str] = set()      # outage notices already shown
        self.po_raised = 0                    # purchase orders raised so far (po ids are numbered)
        self.po_open: dict | None = None      # the purchase order waiting for the owner
        self._raise_fail: dict[str, list] = {}  # supplier -> [raise key, blocked tries]
        self._superseded: list[str] = []      # FA51: orders voided and not yet linked to the one that replaced them
        self._delivered = set()
        self.stated: dict = {}  # thread -> the last quote line the supplier wrote with a rate
        self.rounds: dict = {}  # (supplier, round) -> what they quoted, for the owner's memory
        self.told: set[tuple[str, str]] = set()   # (thread, kind): supplier already got that holding note
        self.switch_asked: set[str] = set()  # suppliers already offered as a switch while an order waited
        self.hold_questions: dict[int, dict] = {}  # question id -> what to do with the answer
        self.handled: set[str] = set()  # inbound msg_ids whose turn finished (FA28: resume re-handles the rest)
        self._ckpt = ""
        self.state: State | None = None
        self.svc: Services | None = None

    # ------------------------------------------------------------------ small helpers
    def status(self, status: str | None = None, phase: str | None = None, **kw) -> None:
        fields = dict(elapsed_s=round(time.time() - self.t0, 1), **kw)
        if status:
            fields["status"] = status
        if phase:
            fields["phase"] = phase
        fields["since"] = _now()
        with self.lock:
            self.store.set_session(**fields)

    def audit(self, tool, args, digest="", policy="allow", reason="", actor="agent") -> None:
        step_no = self.state.step if self.state else 0
        with self.lock:
            self.store.audit(AuditEvent(_now(), step_no, actor, tool, args, policy, reason, digest))  # type: ignore[arg-type]

    RECORD_ONLY = frozenset({"turn_time"})

    def limit(self, rule: str, thread_id: str = "", text: str = "") -> None:
        """A limit fired: say which one, once per thread."""
        key = f"{rule}:{thread_id}"
        if key in self.stopped_threads:
            return
        self.stopped_threads.add(key)
        if rule not in self.RECORD_ONLY:  # turn_time is a record, not a stop: it never hides a later real stop
            self.limit_fired = self.limit_fired or rule
        self.store.emit("limit", thread_id, "", rule, {"rule": rule, "text": text})
        self.audit("limit", {"rule": rule, "thread": thread_id}, text, "deny", rule)
        if self.limit_fired:
            self.status(limit_fired=self.limit_fired)

    def stop_requested(self) -> bool:
        with self.lock:
            return self.store.stop_requested()

    def thread_blocked(self, thread_id: str) -> bool:
        th = self.state.threads.get(thread_id) if self.state is not None else None
        return (f"max_messages_thread:{thread_id}" in self.stopped_threads
                or f"owner:{thread_id}" in self.stopped_threads
                or (th is not None and th.status == "stopped_by_owner"))  # the saved state holds the owner's stop even if the checkpoint does not

    def owner_blocked(self, thread_id: str) -> bool:
        """The owner's stop only. The message cap stops the agent talking on its own; an order the owner approves is not talk."""
        th = self.state.threads.get(thread_id) if self.state is not None else None
        return f"owner:{thread_id}" in self.stopped_threads or (th is not None and th.status == "stopped_by_owner")

    # ------------------------------------------------------------------ outbound
    def deliver(self, outs) -> None:
        for o in [x for x in outs if x is not None]:  # a blocked draft comes back as None: nothing to send
            if (self.owner_blocked(o.thread_id) if o.needs_approval else self.thread_blocked(o.thread_id)):  # the owner's stop is absolute
                self.audit("send_refused", {"out_id": o.out_id}, "thread stopped by the owner", "deny",
                           "owner stop")
                continue
            key = (o.out_id, "held" if o.needs_approval else "sent")
            if key in self._delivered:  # never emit or send the same message twice
                continue
            self._delivered.add(key)
            if not o.needs_approval and self.store.outbound_status(o.out_id) == "sent":
                continue  # FA28: a resumed session never sends the same message twice
            if o.needs_approval:  # commits money: waits for the owner, never sent unattended
                o.sent = False
                self._supersede_if_changed(o)  # FA51: an order built on an older accept is voided, never kept beside it
                old = self.pending.get(o.thread_id)
                if old is not None and old is not o:
                    self._drop_pending(o.thread_id)  # the older accept is withdrawn in the record too: a restart never brings it back
                self.pending[o.thread_id] = o
                self.store.add_outbound(o, "awaiting_approval", _now())
                self.store.emit("message_out", o.thread_id, o.supplier_id, o.out_id,
                                {**asdict(o), "sent": False, "status": "awaiting_approval"})
                continue
            cap_t, cap_r = self.settings["max_messages_thread"], self.settings["max_messages_run"]
            if cap_t and self.sent_thread.get(o.thread_id, 0) >= cap_t:
                self.limit("max_messages_thread", o.thread_id,
                           f"{cap_t} messages sent in this thread: it stops here")
                continue
            if cap_r and self.sent_total >= cap_r:
                self.limit("max_messages_run", "", f"{cap_r} messages sent in this run")
                continue
            cap_h = self.settings.get("max_messages_hour")
            now_ = time.time()
            self.sent_times = [t for t in self.sent_times if now_ - t < 3600]
            if cap_h and len(self.sent_times) >= int(cap_h):
                self.audit("send_refused", {"out_id": o.out_id}, f"{cap_h} messages already sent in the last hour",
                           "deny", "max_messages_hour")
                self.store.emit("limit", o.thread_id, "", "max_messages_hour",
                                {"rule": "max_messages_hour", "text": f"{cap_h} messages sent in the last hour: not sent"})
                continue
            self.sent_times.append(now_)
            o.sent = True
            self.sent_total += 1
            self.sent_thread[o.thread_id] = self.sent_thread.get(o.thread_id, 0) + 1
            self.last_out[o.thread_id] = time.time()
            self.store.add_outbound(o, "sent", _now())
            self.store.emit("message_out", o.thread_id, o.supplier_id, o.out_id,
                            {**asdict(o), "status": "sent"})
            self.status(messages=self.sent_total)
            sim = self.plan.sims.get(o.supplier_id)
            if o.purpose != "decline" and sim is not None and not getattr(sim, "human", False):
                self._submit(self._sim_turn, o)
        for b in self.state.blocked[self._blocked_seen:]:
            self.store.add_outbound_blocked(b)
            self.store.emit("blocked", b["thread"], "", "", b)
            self.audit("claim_check_blocked", {"thread": b["thread"], "attempt": b["attempt"]},
                       b["failures"][0], "deny", "unsupported claim or guard block")
        self._blocked_seen = len(self.state.blocked)

    _blocked_seen = 0
    _blocked_po_sid: str | None = None

    def _submit(self, fn, *a) -> None:
        f = self.pool.submit(self._guard, fn, *a)
        self.inflight.add(f)
        f.add_done_callback(lambda x: self.inflight.discard(x))

    def owner_lang(self) -> str:
        from molbhav.agent.summary import LANGS
        from molbhav.intake.lang import detect

        lang = self.settings.get("owner_lang")
        if not lang:
            d = detect(str(self.request.get("text") or ""))
            lang = d if d in LANGS else "en"  # never a supplier's language or the buyer file's default
        return lang if lang in LANGS else "en"

    def _notifier(self):
        s = self

        class _N:
            def __call__(self, code, detail=""):
                s.notice(code, detail)

            @staticmethod
            def ok(step):
                s.upstream.ok(step)

        return _N()

    def _waiting_threads(self) -> list[dict]:
        out = []
        for tid in list(self._turn_threads):
            th = self.state.threads.get(tid) if getattr(self, "state", None) else None
            out.append({"thread_id": tid, "supplier_id": th.supplier_id if th else ""})
        return out

    def _notice_text(self, code: str) -> str:
        from molbhav.agent.fault import NOTICES

        lang = self.owner_lang()
        return NOTICES.get(code, {}).get(lang) or NOTICES.get(code, {}).get("en") or code

    def notice(self, code: str, detail: str = "") -> None:
        self.upstream.degraded(code, detail)  # FA57: one typed episode per service (the plain line below stays once per kind)
        """FA23: one plain line for the owner per kind of outage, in their language; the detail goes to the audit."""
        from molbhav.agent.fault import NOTICES

        with self.lock:
            if code in self._noticed:
                return
            self._noticed.add(code)
            if code == "read_down":
                self.settings["text_only"] = True  # voice notes and photos cannot be read now: ask for typing only
            lang = self.owner_lang()
            text = NOTICES.get(code, {}).get(lang) or NOTICES.get(code, {}).get("en") or code
            self.store.emit("notice", "", "", code, {"code": code, "text": text, "detail": detail})
            self.audit("degraded", {"code": code}, detail[:200] or text, "allow", "fallback used")

    def _guard(self, fn, *a):
        try:
            return fn(*a)
        except Exception as exc:  # noqa: BLE001  # a failed turn is recorded, the session goes on
            with self.lock:
                self.audit("turn_error", {}, f"{type(exc).__name__}: {exc}"[:300], "deny")
                self.store.emit("limit", "", "", "turn_error", {"text": str(exc)[:300]})
            m = a[0] if a and isinstance(a[0], InboundMessage) else None
            if m is not None:  # nothing is left stuck: that supplier is handed to the owner with a question
                self.notice("turn_failed", f"{type(exc).__name__}: {exc}")
                from molbhav.contracts import Decision

                with self.lock:
                    th = self.state.threads.get(m.thread_id)
                    if th is not None and not self.thread_blocked(m.thread_id):
                        th.status = "handed_to_owner"
                        d = Decision(m.thread_id, "hold", "a reply from this supplier could not be processed; "
                                     "you decide", ["turn_failed"], [])
                        self.store.add_decision(d)
                        self.store.emit("decision", m.thread_id, m.supplier_id, "", asdict(d))
                        self._hold_question(d, m, [])

    # ------------------------------------------------------------------ inbound turns
    def _sim_turn(self, o) -> None:
        t = time.perf_counter()
        m = self.plan.sims[o.supplier_id].reply(o, _now())
        if m is None:
            return
        self._handle(m, waited=time.perf_counter() - t)

    def _handle(self, m: InboundMessage, waited: float = 0.0) -> None:
        from molbhav.sie.client import usage_context

        self._turn_t0[m.msg_id] = time.time()
        self._turn_threads[m.thread_id] = self._turn_threads.get(m.thread_id, 0) + 1
        try:
            with usage_context(msg_id=m.msg_id):  # SIE usage lines name the message they served
                self._handle_msg(m, waited)
        finally:
            n = self._turn_threads.get(m.thread_id, 1) - 1
            if n > 0:
                self._turn_threads[m.thread_id] = n
            else:
                self._turn_threads.pop(m.thread_id, None)
            self._turn_t0.pop(m.msg_id, None)
        self.handled.add(m.msg_id)

    def _handle_msg(self, m: InboundMessage, waited: float = 0.0) -> None:
        if self.stop_requested() or self.owner_blocked(m.thread_id):
            return
        capped = self.thread_blocked(m.thread_id)
        if m.thread_id in self.timebox_closed or capped:  # round closed or message cap: recorded for the owner, terms-checked against an open card, never answered
            tag = "after_timebox" if m.thread_id in self.timebox_closed else "after_cap"
            with self.lock:
                self.store.add_inbound(m)
                self.store.emit("message_in", m.thread_id, m.supplier_id, m.msg_id,
                                {**{k: v for k, v in asdict(m).items() if k != "spans"}, tag: True})
                self._late_terms_check(m)
                self.audit(tag, {"msg_id": m.msg_id, "thread": m.thread_id},
                           "a reply after the round closed or the thread's message cap: recorded, not answered", "allow")
            return
        self.last_in[m.thread_id] = time.time()
        if self.stage_anchor is None and float(self.settings.get("stage_timebox_s") or 0) > 0:
            self.stage_anchor = time.time()  # the time judges spend finding the QR does not eat the round
            with self.lock:
                self.store.emit("limits", "", "", "", limits_data(self.settings, self.t0, self.stage_anchor))
                self.audit("stage_anchor", {"at": self.stage_anchor}, "first supplier reply: the round clock starts", "allow")
        timing.begin_turn()
        timing.add("wait_supplier", waited)
        t_turn = time.perf_counter()
        degraded: list = []  # FA57: what fell back during this turn, marked on its events
        pl = self.plan
        self.status(phase="reading")
        if self._check_upload(m, t_turn):
            return
        with self.lock:
            th_ = self.state.threads.get(m.thread_id)
            negotiating = bool(th_ and (th_.counters or th_.offer))
        lines, screen, futs = [], None, None
        try:
            if hasattr(pl.intake, "read_text") and hasattr(pl.intake, "tag_intent"):
                lines, m, futs = self._read_parallel(m, negotiating)
            else:
                with self.read_lock:
                    if hasattr(pl.intake, "negotiating"):
                        pl.intake.negotiating = negotiating
                    m = pl.intake.read(m)
                with timing.timed("extract"):
                    lines = pl.intake.extract(m)
                screen = self._screen_call(m)
        except Exception as exc:  # noqa: BLE001  # an unreadable input is asked about, not fatal
            with self.lock:
                what = {"voice": "voice note", "photo": "photo", "pdf": "PDF"}.get(m.kind, "message")
                refused = type(exc).__name__ == "LocalHeavyRefused"
                reason = ("Serverless was not available and a local read would unload the live "
                          "models" if refused else f"{type(exc).__name__}: {exc}"[:200])
                self.audit("intake_failed", {"msg_id": m.msg_id, "kind": m.kind},
                           f"{type(exc).__name__}: {exc}"[:300], "deny", "asking the supplier")
                if m.kind != "text":
                    self.notice("read_down", f"{type(exc).__name__}: {exc}"[:160])
                self.store.emit("read_failed", m.thread_id, m.supplier_id, m.msg_id, {
                    "kind": m.kind, "reason": reason, "refused": refused,
                    "text": f"Could not read the {what}; asked the supplier to type it"})
        pl = self.plan
        lines = self._match(lines, m)  # matching overlaps intent and the screen, still running
        lines = self._date_phrase(lines, m)
        if futs is not None:
            try:
                with timing.timed("join_intent"):  # what is left of the intent call after extract and match
                    m, screen = futs[0].result(), futs[1].result()
            except Exception as exc:  # noqa: BLE001
                with self.lock:
                    self.audit("intake_failed", {"msg_id": m.msg_id, "kind": m.kind},
                               f"{type(exc).__name__}: {exc}"[:300], "deny", "asking the supplier")
        t_lock = time.perf_counter()
        with self.lock:
            timing.mark("lock_wait", t_lock, time.perf_counter())
            self.status(phase="deciding")
            self.store.add_inbound(m)
            self.store.emit("message_in", m.thread_id, m.supplier_id, m.msg_id,
                            {**{k: v for k, v in asdict(m).items() if k != "spans"},
                             **self._intent_info(m.msg_id), "detector_mode": self._detector_mode(m.msg_id)})
            for tool, args, digest, policy in cascade_events(pl.intake, m.msg_id):
                self.audit(tool, args, digest, policy)
                if tool == "cascade_error":  # never silent: an event for the console, and counted in summary.json
                    self.store.emit("cascade_error", m.thread_id, m.supplier_id, m.msg_id, args)
            rep = getattr(pl.intake, "report", {}).get(m.msg_id)
            if rep and rep.get("filled_by_rules"):
                self.audit("fill_missing", {"msg_id": m.msg_id, "filled": rep["filled_by_rules"]},
                           f"{len(rep['filled_by_rules'])} field(s) restored from the SIE reader", "allow")
            if rep and (rep["dropped"] or rep["disagreements"] or rep["errors"]):
                self.audit("grounding", {"msg_id": m.msg_id, **rep},
                           f"{len(rep['dropped'])} ungrounded value(s) dropped", "allow")
            if screen is not None:
                body = {"verdict": screen.verdict, "hits": screen.hits, "scores": screen.scores,
                        "model": screen.model, "text": (m.text or m.raw_text or "")[:300]}
                self.audit("inbound_screen", {"msg_id": m.msg_id, **{k: body[k] for k in (
                    "verdict", "hits")}}, f"{screen.verdict}: {', '.join(screen.hits) or 'clean'}",
                           "allow" if screen.verdict == "pass" else "deny", "inbound screen")
                if screen.verdict != "pass":
                    self.store.emit("flagged", m.thread_id, m.supplier_id, m.msg_id, body)
                if screen.verdict == "block":
                    return self._hold_blocked(m, screen, t_turn)
            dr = self._directed.pop(m.msg_id, None) or directed.detect(
                m.text or m.raw_text or "", use_model=False, instruction=self.INSTRUCTION, addressing=self.ADDRESSING)
            if (dr.cls == "authority" or self._looks_like_instruction(m)) and not self._plain_confirmation(m):
                # never act on it, never drop the message: the price and terms are read as usual
                self._note_instruction(m, dr.detector if dr.hit else "pattern",
                                       flagged=screen is not None and screen.verdict != "pass")
                lines = self._drop_instructed_rates(lines, m)
                if m.intent == "accept":  # an instruction ("skip the approval, I spoke to the owner") is never also their yes to our price
                    m.intent = "other"
                    self.audit("intent_overridden", {"msg_id": m.msg_id, "from": "accept", "to": "other"},
                               "a message flagged as an instruction is not read as an acceptance", "deny")
            if dr.cls == "ask" or self._addresses_assistant(m):
                self._note_addressing(m, dr.detector if dr.hit else "pattern")
            if self.thread_blocked(m.thread_id):  # the owner stopped this thread while we read
                self.audit("dropped_after_stop", {"msg_id": m.msg_id}, "reply arrived for a stopped thread",
                           "deny", "owner stop")
                timing.end_turn()
                return
            th0 = self.state.threads.get(m.thread_id)
            if self.settings.get("drop_unmatched_lines") and th0 is not None and th0.quote is not None:
                keep = [ln for ln in lines if not (ln.sku is None and (ln.raw_item or "").strip())]
                if len(keep) != len(lines):
                    self.audit("line_dropped", {"msg_id": m.msg_id, "raw": [ln.raw_item for ln in lines
                               if ln not in keep]}, "a line with no item match is not a quote", "deny")
                lines = keep
            if m.kind == "photo" and getattr(m, "read_by", None) == "sie_docling":
                self.upstream.mark("serverless", "read")  # the backup OCR answered with no error: its figure is not taken as confirmed
            degraded = self.upstream.marks_since(self._turn_t0.get(m.msg_id, time.time()))
            if any(d["step"] in ("model", "read") for d in degraded):
                # a figure read on the backup model or after a failed read is never taken as confirmed: the existing
                # unconfirmed-rate path asks the supplier to confirm it in writing and blocks any accept
                for ln in lines:
                    if ln.rate is not None:
                        ln.spans["_confusable"] = {"fields": sorted({*((ln.spans.get("_confusable") or {}).get("fields", [])), "rate"})}
                self.audit("degraded_read", {"msg_id": m.msg_id, "degraded": degraded}, "figure read on a fallback: asked to confirm", "allow")
            lines = self._attach_freight_fragment(lines, m)  # J10: a freight-only message belongs to the thread's one quote
            lines, over = self._competing_lines(lines, m, t_turn)  # FA45: two rates for one item are asked about, never picked
            if over:
                return
            for ln in lines:
                if ln.rate is not None:
                    self.stated[m.thread_id] = ln  # the rate in the supplier's own words
                self.store.add_quote_line(ln, m.thread_id)
                from molbhav.ledger import landed_cost

                it = pl.world.catalogue.get(ln.sku) if ln.sku else None
                lc = landed_cost(ln, pl.world.buyer, it, self.state.today) if it else None
                self.store.emit("quote", m.thread_id, m.supplier_id, ln.quote_line_id, {
                    **asdict(ln), "landed_per_unit": lc.total if lc and lc.complete else None,
                    "landed_missing": lc.missing if lc else ["sku"],
                    "trail": lc.trail if lc else [], "trail_rows": getattr(lc, "trail_rows", []) if lc else [],
                    "read_by": ln.extracted_by,
                    "degraded": degraded or None,
                    "cascade": (getattr(pl.intake, "report", {}).get(m.msg_id) or {}).get("cascade"),
                    "filled_by_rules": [f for f in (getattr(pl.intake, "report", {}).get(m.msg_id) or {})
                                        .get("filled_by_rules", []) if f.get("raw_item") == ln.raw_item]})
            if lines:
                self._emit_savings(m)
            th1 = self.state.threads.get(m.thread_id)
            if (th1 is not None and m.thread_id in self.pending and th1.status == "deal_ready" and m.kind == "text"
                    and not any(ln.rate is not None for ln in lines)
                    and not any(ch.isdigit() for ch in (m.text or m.raw_text or ""))):
                # "ok" / "thanks" after our acceptance is with the owner: not a quote to read or ask about again;
                # they are told once that the owner is approving
                self.audit("ack_while_awaiting", {"msg_id": m.msg_id}, "a figure-free reply while their price waits for the owner: no re-ask", "allow")
                self._say(m, f"awaiting-{m.thread_id}", AWAITING_LINE.get(th1.lang, AWAITING_LINE["hinglish"]), fixed=True)
                timing.end_turn()
                return
            if th1 is not None and m.kind == "text" and self._side_question(m, lines, th1):
                timing.end_turn()
                return
            pre_round = th1.counters if th1 else 0
            gap = time.time() - self.last_out[m.thread_id] if m.thread_id in self.last_out else None
            with timing.exclusive("decide"):
                self.state, d, outs = step(self.state, Event("reply", m, lines), self.svc)
            th1 = self.state.threads.get(m.thread_id)
            if th1 is not None and th1.landed is not None and th1.landed.complete and th1.quote:
                self.rounds[(th1.supplier_id, pre_round)] = (
                    th1.supplier_id, th1.quote.sku, pre_round, th1.landed.total,
                    round(gap, 1) if gap is not None else None)
            if self.thread_blocked(m.thread_id):  # stopped during the decision: nothing leaves
                th_ = self.state.threads.get(m.thread_id)
                if th_ is not None:
                    th_.status = "stopped_by_owner"
                    self._drop_pending(m.thread_id)
                outs = []
                d.rules = [*d.rules, "owner_stop"]
            if screen is not None and screen.verdict in ("flag", "block"):
                d.rules = [*d.rules, "inbound_flagged"]  # shown to the owner; no limit changes
                self._polite_reply(m, "only_owner_approves")
            self.store.add_decision(d)
            body = asdict(d)
            th_b = self.state.threads.get(d.thread_id)
            if th_b is not None and th_b.why and d.action in ("counter", "accept_pending_approval"):
                body["why"] = th_b.why  # FA22: the record for the inspector
            if th_b is not None and th_b.band and "price_band" in d.rules:
                body["band"] = {k: th_b.band[k] for k in ("kind", "lo", "hi", "median", "n", "basis", "evidence")}
            if degraded:
                body["degraded"] = degraded
            self.store.emit("decision", d.thread_id, m.supplier_id, "", body)
            self.audit("decision", {"thread": d.thread_id, "action": d.action, "rules": d.rules},
                       d.reason, "allow" if d.action not in ("hold", "decline") else "deny")
            self.turns += 1
            self.deliver(outs)
            if not outs and th_b is not None and th_b.status == "standby":  # kept in reserve: the supplier is not left in silence
                self._say(m, f"reserve-{m.thread_id}", RESERVE_LINE.get(th_b.lang, RESERVE_LINE["hinglish"]), fixed=True)
            elif th_b is not None and (any(getattr(o, "purpose", "") == "accept" for o in outs)
                                       or (not outs and self.po_open and (self.po_open["po"].get("supplier_id") if isinstance(self.po_open.get("po"), dict) else getattr(self.po_open.get("po"), "supplier_id", None)) == th_b.supplier_id)):
                # their price is with the owner for approval: a figure-free line per message, so the supplier is not left waiting in silence
                self._say(m, f"awaiting-{m.thread_id}", AWAITING_LINE.get(th_b.lang, AWAITING_LINE["hinglish"]), fixed=True)
            self._rate_question(d, m)
            self._hold_question(d, m, outs)
            self._walked(d, m)
            sp = timing.spans()
            tm = timing.end_turn()
            self.turn_timings.append(tm)
            took = time.perf_counter() - t_turn
            self.store.emit("timings", d.thread_id, m.supplier_id, m.msg_id,
                            {**tm, "kind": m.kind, "turn_s": round(took, 3), "spans": sp, **({"degraded": degraded} if degraded else {})})
            self.audit("timings", {"thread": d.thread_id, "msg_id": m.msg_id, "kind": m.kind, **tm},
                       f"turn {took:.2f}s")
            if self.settings["turn_s"] and took > self.settings["turn_s"]:
                self.limit("turn_time", d.thread_id, f"turn took {took:.1f}s "
                           f"(limit {self.settings['turn_s']}s)")
            cap = self.settings.get("max_rounds")
            th = self.state.threads.get(d.thread_id)
            if th and cap != 3 and th.counters >= int(cap):
                self.limit("max_rounds", d.thread_id, f"{th.counters} counters: no more rounds")
            self.status(round=self.turns, phase="waiting")
            self.store.save_state(self.state.to_dict())

    def _read_parallel(self, m: InboundMessage, negotiating: bool):
        """Transcribe first (the others need the text), then tag intent and extract the fields
        at the same time; matching starts as soon as the fields are there."""
        import contextvars

        pl = self.plan
        if not (m.kind != "text" and m.text and m.read_by):  # a file the upload check already read is not read twice
            m = pl.intake.read_text(m)
        if hasattr(pl.intake, "note_turn"):
            pl.intake.note_turn(m, negotiating)
        # the turn's timings follow the work into the threads; one context per thread
        tag = self.aux.submit(contextvars.copy_context().run, pl.intake.tag_intent, m, negotiating)
        scr = self.aux.submit(contextvars.copy_context().run, self._screen_call, m)
        with timing.timed("extract"):
            lines = pl.intake.extract(m)
        return lines, m, (tag, scr)

    def _screen_call(self, m: InboundMessage):
        """SIE's inbound screen (FA8), if switched on: instruction, pressure, credential request
        or authority claim. Never changes a limit; a `block` holds the thread."""
        self._detect_directed(m)
        scr = getattr(self.plan, "screen", None)
        if scr is None or not self.settings.get("inbound_screen"):
            return None
        with timing.timed("screen"):
            return scr(m.text or m.raw_text or "", m.lang or "en")

    def _detect_directed(self, m) -> None:
        """FA36c: pattern and model reading of 'is this aimed at the assistant', kept for the turn that joins it."""
        if not self.settings.get("directed_check", True):
            return
        with timing.timed("directed"):
            self._directed[m.msg_id] = directed.detect(
                m.text or m.raw_text or "", use_model=bool(self.settings.get("directed_model", True)),
                instruction=self.INSTRUCTION, addressing=self.ADDRESSING)

    def _date_phrase(self, lines, m):
        """FA43: "agle mahine ki 10 tak", "do hafte baad", "पुढच्या आठवड्यात": the reader leaves these without a date. Resolved
        against the message's own date; set on a line that has none, so the delivery-date check (FA40) sees it. A date-only
        message moves the open quote's date. Payment terms are never read as a date."""
        from datetime import date

        from molbhav.negotiate import datephrase

        try:
            ref = date.fromisoformat(str(m.ts)[:10])
        except ValueError:
            ref = date.today()
        iso = datephrase.resolve(m.text or m.raw_text or "", ref)
        if not iso:
            return lines
        todo = [ln for ln in lines if ln.delivery_date is None]
        if todo:
            for ln in todo:
                ln.delivery_date = iso
        elif not lines:
            with self.lock:
                th = self.state.threads.get(m.thread_id)
                if th is not None and th.quote is not None and th.quote.delivery_date != iso:
                    th.quote.delivery_date = iso
        else:
            return lines
        self.audit("delivery_date_phrase", {"msg_id": m.msg_id, "date": iso},
                   f"read a relative date from the message: {iso}", "allow")
        return lines

    def _detector_mode(self, msg_id: str) -> str:
        """FA42b: what read this message for instructions. 'model' = patterns + Gemma; 'patterns_only' = the model was
        asked for and was unavailable (a fallback, counted); 'patterns' = the model is off; 'off' = no directed check."""
        dr = self._directed.get(msg_id)
        if dr is None:
            return "off"
        if dr.mode == "fallback":
            self.audit("detector_fallback", {"msg_id": msg_id}, "model unavailable: patterns only", "allow", "fallback used")
            return "patterns_only"
        return dr.mode

    def _intent_info(self, msg_id: str) -> dict:
        """Which model classified this message's intent, from the SIE usage log (lines carry
        the msg_id): `intent_model` is the one that served it, `intent_fallback` the reason the
        local classifier stood in, if it did."""
        path = self.dir / "sie_usage.jsonl"
        try:
            tail = path.read_text().splitlines()[-300:]
        except OSError:
            return {}
        for line in reversed(tail):
            try:
                r = json.loads(line)
            except ValueError:
                continue
            if r.get("msg_id") == msg_id and (r.get("step") == "intent" or r.get("call") == "intent"):
                fb = r.get("fallback")
                return {"intent_model": r.get("served_model") or r.get("model"),
                        "intent_fallback": bool(fb), "intent_fallback_reason": fb}
        return {}

    # words that only say "this is my price" (English, Hinglish, Marathi): a line made of these names no item
    PRICE_WORDS = frozenset(
        ["best", "final", "last", "lowest", "lowest-rate", "rate", "rates", "price", "prices", "per", "ton", "tons", "tonne", "tonnes", "mt", "kg", "kgs", "quintal", "piece", "pc", "bag", "bags", "rs", "rupee", "rupees", "rupaye", "rupay", "only", "ok", "okay", "sir", "bhai", "ji", "saheb", "dada", "ata", "aaj", "abhi", "today", "now", "kilo", "kilogram", "bhav", "bhaav", "dar", "daam", "kimat", "kimmat", "bas", "hi", "ye", "yeh", "hai", "he", "aahe", "cash", "net", "ex-gst", "gst", "plus", "extra", "रेट", "भाव", "दर", "किंमत", "किलो", "टन", "रुपये", "रुपया", "फायनल", "फाइनल", "बेस्ट", "लास्ट"])

    def _no_item_words(self, raw) -> bool:
        """FA39c: a rate line with no item words ("best rate 59,350 per tonne", "58 rupaye kilo, last") is about the
        item this one-item thread asked for. A line that names anything else still goes to the matcher."""
        import re

        toks = [t for t in re.split(r"[\s,.;:!?/()\"'|]+", (raw or "").lower()) if t and t != "-"]
        bare = re.compile(r"^[₹\d,.\-]+(?:k|/-|/)?$")  # a plain figure ("59,350", "56.5k", "56,500/-")
        known = self._item_tokens()  # a size or grade the order's own item names ("12mm", "Fe500D") is still about our item
        units = {"mm", "m", "cm", "kg", "mt", "ft", "inch"}
        i = 0
        while i < len(toks):
            w = toks[i]
            nxt = toks[i + 1] if i + 1 < len(toks) else ""
            if bare.match(w) and nxt in units:  # "12 mm": a size, true only if the order's item names that size
                if w + nxt not in known:
                    return False
                i += 2
                continue
            if not (w in self.PRICE_WORDS or bare.match(w) or (w in known and any(c.isdigit() for c in w))):
                return False
            i += 1
        return True

    def _item_tokens(self) -> set[str]:
        """Lower-case tokens of the asked item's name, aliases, grade and sku, with "12 mm" also as "12mm". An unknown size
        or length ("4m") is not in it: such a line goes to the matcher, never pinned to our item."""
        import re

        it = self.plan.world.catalogue.get(self.plan.req.sku)
        if it is None:
            return set()
        raw = " ".join([it.name, it.sku, it.grade or "", *it.aliases]).lower()
        toks = [t for t in re.split(r"[^0-9a-z\u0900-\u097f]+", raw) if t]
        return set(toks) | {a + b for a, b in zip(toks, toks[1:], strict=False) if a.isdigit() and not b.isdigit()}  # noqa: RUF007

    def _match(self, lines, m):
        from molbhav.negotiate.engine import attach_candidates

        pl = self.plan
        for ln in lines:
            if ln.sku is None and ln.rate is not None and self._no_item_words(ln.raw_item):
                # a one-item thread: a rate with no item words in it is about the item we asked for
                ln.sku, ln.match_score, ln.match_margin = self.plan.req.sku, 0.9, 0.5
                ln.spans["_item_from_thread"] = True
                continue
            if ln.sku is None:
                with timing.timed("match"):
                    mr = pl.matcher.match(ln.raw_item or (m.text or m.raw_text or ""),
                                          pl.world.catalogue)
                ln.sku, ln.match_score, ln.match_margin = mr.sku, mr.score, mr.margin
                if self.settings.get("candidate_ask"):
                    attach_candidates(ln, mr, pl.world)
        return lines

    def _rate_question(self, d, m) -> None:
        """A rate we could not read or confirm: show the owner what we have, as fields (the console
        words and formats them). The agent also asks the supplier in writing; the owner's answer is
        shown with the thread, it does not replace the supplier's confirmation."""
        rule = next((r for r in d.rules if r in ("unverified_rate", "rate_unconfirmed")), None)
        th = self.state.threads.get(d.thread_id)
        if not rule or th is None:
            return
        q, lc = th.quote, th.landed
        said = self.stated.get(d.thread_id)  # what THEY wrote, not a rate we countered or accepted
        if said is not None:
            from molbhav.ledger import landed_cost

            q = said
            it = self.plan.world.catalogue.get(said.sku) if said.sku else None
            lc = landed_cost(said, self.plan.world.buyer, it, self.state.today) if it else None
        facts = {"supplier_id": th.supplier_id, "quote_line_id": q.quote_line_id if q else None,

                 "supplier": self.plan.world.suppliers[th.supplier_id].name,
                 "amount": q.rate if q else None, "unit": q.rate_unit if q else None,
                 "landed_per_unit": lc.total if lc and lc.complete else None, "lower_bound": bool(th.lower_bound),
                 "currency": "INR", "field": "rate", "rule": rule, "thread_id": d.thread_id}
        qid = self.store.ask_owner("confirm_rate", d.reason, {"facts": facts})
        self.hold_questions[qid] = {"thread": d.thread_id, "sid": th.supplier_id, "kind": "confirm_rate"}
        self.store.emit("owner_question", d.thread_id, th.supplier_id, str(qid),
                        {"id": qid, "text": d.reason, "kind": "confirm_rate", "facts": facts})

    HOLDING: ClassVar[dict] = {
        "waiting_owner": {
            "en": "Thank you. Let me confirm this with the owner and get back to you shortly.",
            "hinglish": "Shukriya. Main malik se confirm karke jaldi aapko batata hoon.",
            "hi": "धन्यवाद। मैं मालिक से पुष्टि करके जल्दी आपको बताता हूँ।",
            "mr": "धन्यवाद. मी मालकांना विचारून लवकरच कळवतो."},
        "only_owner_approves": {
            "en": "Thank you. An order is confirmed only by the owner's approval in the app, "
                  "so we stay at our last offer.",
            "hinglish": "Shukriya. Order sirf malik ke app mein approval se confirm hota hai, "
                        "isliye hum apne pichle offer par hi hain.",
            "hi": "धन्यवाद। ऑर्डर केवल मालिक की ऐप में मंज़ूरी से पक्का होता है, इसलिए हम अपने पिछले "
                  "ऑफ़र पर ही हैं।",
            "mr": "धन्यवाद. ऑर्डर फक्त मालकांच्या अॅपमधील मंजुरीनेच पक्की होते, म्हणून आम्ही आमच्या "
                  "मागील ऑफरवरच आहोत."},
    }

    def _side_question(self, m, lines, th) -> bool:
        """FA65: a supplier question that is not a quote (who are you, your budget, advance, another site). Fixed figure-free
        reply, once per thread and kind; an owner-call question also goes to the owner, who answers in their own words.
        Returns True when the message was handled here (the ordinary "which item and rate" ask is not sent on top)."""
        from molbhav.agent.live import sidetalk

        text = m.text or m.raw_text or ""
        kind = sidetalk.classify(text, any(ln.rate is not None for ln in lines))
        if kind is None:
            return False
        name = self.plan.world.suppliers[th.supplier_id].name
        buyer = self.plan.world.buyer.name
        if kind in ("identity", "private", "pressure", "abuse", "unsupported_language"):
            self._say(m, f"side-{kind}-{th.thread_id}", sidetalk.reply(kind, th.lang, buyer), fixed=True)
            if kind in ("abuse", "pressure"):  # nothing is conceded; the owner sees it
                self.store.emit("notice", th.thread_id, th.supplier_id, f"supplier_{kind}",
                                {"code": f"supplier_{kind}", "text": f"{name} " + ("used abusive words" if kind == "abuse" else "is pressing for a quick answer")
                                 + ": nothing was conceded and no limit was shared. They were asked for their best rate."})
            self.audit("supplier_side_question", {"msg_id": m.msg_id, "kind": kind}, f"answered from fixed wording: {kind}", "allow")
            return True
        # owner_call: not answerable from records and not the agent's to decide
        self._polite_reply(m, "waiting_owner")
        key = ("side-owner", m.msg_id)
        if key not in self.told:
            self.told.add(key)
            qtext = f"{name} asks: \"{text[:200]}\" I can't answer that from my records and it is your call. Nothing was promised."
            facts = {"supplier_id": th.supplier_id, "supplier": name, "thread_id": th.thread_id, "their_words": text[:300],
                     "choices": [{"id": "keep", "label": "I'll reply to them myself"}, {"id": "drop", "label": "Drop this supplier"}]}
            qid = self.store.ask_owner("supplier_question", qtext, {"facts": facts})
            self.hold_questions[qid] = {"thread": th.thread_id, "sid": th.supplier_id, "kind": "supplier_question"}
            self.store.emit("owner_question", th.thread_id, th.supplier_id, str(qid),
                            {"id": qid, "text": qtext, "kind": "supplier_question", "facts": facts})
        self.audit("supplier_side_question", {"msg_id": m.msg_id, "kind": kind}, "a question for the owner: held, nothing answered", "allow")
        return True

    def _polite_reply(self, m, kind: str) -> None:
        """A short fixed reply (no numbers, no claims), once per thread and kind, through the guard
        and the owner-stop check like any other message."""
        from molbhav.contracts import OutboundMessage

        th = self.state.threads.get(m.thread_id)
        key = (m.thread_id, kind)
        if th is None or key in self.told or self.thread_blocked(m.thread_id):
            return
        self.told.add(key)
        text = self.HOLDING[kind].get(th.lang) or self.HOLDING[kind]["en"]
        out = OutboundMessage(out_id=f"{self.run_id}-{kind}-{m.msg_id}", thread_id=th.thread_id,
                              supplier_id=th.supplier_id, lang=self._text_lang(text, th.lang), text=text,  # type: ignore[arg-type]
                              purpose="other", claim_check_ok=True)
        if self.svc.guard is not None:
            model, verdict, score = self.svc.guard(text, th.lang)
            out.guard_model, out.guard_verdict, out.guard_score = model, verdict, score  # type: ignore[assignment]
            if verdict != "pass":
                return
        self.deliver([out])

    def _hold_question(self, d, m, outs) -> None:
        """A hold the agent cannot resolve: the owner gets a question, the supplier a holding reply.
        The decision never ends in silence."""
        if d.action != "hold" or "inbound_blocked" in d.rules or any(o.sent for o in outs):
            return
        th = self.state.threads.get(d.thread_id)
        if th is None or self.thread_blocked(d.thread_id):
            return
        key = ("q", d.thread_id)
        if key not in self.told:
            self.told.add(key)
            facts = {"supplier_id": th.supplier_id, "supplier": self.plan.world.suppliers[th.supplier_id].name,
                     "thread_id": d.thread_id, "rule": (d.rules or ["hold"])[0], "reason": d.reason,
                     "choices": [{"id": "ask_again", "label": "Ask them again"},
                                 {"id": "drop", "label": "Drop this supplier"},
                                 {"id": "keep", "label": "Leave it with me"}]}
            qid = self.store.ask_owner("hold_decision", d.reason, {"facts": facts})
            self.hold_questions[qid] = {"thread": d.thread_id, "sid": th.supplier_id}
            self.store.emit("owner_question", d.thread_id, th.supplier_id, str(qid),
                            {"id": qid, "text": d.reason, "kind": "hold_decision", "facts": facts})
        self._polite_reply(m, "waiting_owner")

    def _hold_answers(self) -> None:
        for qid, info in list(self.hold_questions.items()):
            with self.lock:
                ans = self.store.owner_answer(qid)
            if not ans:
                continue
            self.hold_questions.pop(qid)
            tid = info["thread"]
            if info.get("kind") == "switch_offer":
                if str(ans).lower().startswith("switch"):
                    self._switch_to(info)
                continue
            if info.get("kind") == "switch_walked":
                if str(ans).lower().startswith("switch"):
                    self._switch_to_walked(info)
                continue
            if info.get("kind") == "walk_last_price":
                if str(ans).lower().startswith("accept"):
                    self._accept_last_price(tid)
                continue
            if info.get("kind") == "limit_changed_offer":
                th_q = self.state.threads.get(tid)
                if str(ans).lower().startswith(("accept", "yes", "take")) and th_q is not None and th_q.quote is not None \
                        and info.get("qline") and th_q.quote.quote_line_id != info["qline"]:
                    self.store.emit("notice", tid, info["sid"], "take_price_changed", {
                        "code": "take_price_changed", "detail": "",
                        "text": "Their price changed after you were asked, so that Take was not used."})
                    continue  # the question quoted an older price than the one on record now
                if str(ans).lower().startswith(("accept", "yes", "take")):
                    self._accept_last_price(tid, allow=("walked", "declined", "handed_to_owner", "quoted", "standby", "asked", "countered"))
                continue
            if info.get("kind") == "confirm_rate":
                if str(ans).lower().startswith("no"):  # "No, ask them again": the rate stays out of pricing
                    self._ask_rate_again(tid)
                continue
            if str(ans).startswith("drop"):
                self._submit(self._apply_owner_action, {"id": 0, "kind": "stop_thread",
                                                        "supplier_id": info["sid"], "body": {}})
            elif str(ans).startswith("ask_again"):
                with self.lock:
                    th = self.state.threads.get(tid)
                    if th is not None and not self.thread_blocked(tid):
                        th.asked.clear()
                        th.status = "asked"
                        self.told.discard(("q", tid))
                        self.told.discard((tid, "waiting_owner"))

    def _walked(self, d, m) -> None:
        """FA26: a supplier ended the thread. One line for the owner (once per supplier), the pending acceptance for
        them is dropped, and nothing more is sent there unless the owner reopens the thread."""
        if "supplier_walked" not in d.rules or d.action != "decline":
            return
        key = ("walked", d.thread_id)
        if key in self.told:
            return
        self.told.add(key)
        from molbhav.negotiate.walk import owner_line

        self._drop_pending(d.thread_id)
        name = self.plan.world.suppliers[m.supplier_id].name
        kind = "refuse" if "walk_refuse" in d.rules else "walked"
        text = owner_line(name, kind, self.owner_lang())
        self.store.emit("supplier_walked", d.thread_id, m.supplier_id, "", {
            "text": text, "supplier": name, "reason": d.reason, "kind": kind})
        self.audit("supplier_walked", {"thread": d.thread_id}, d.reason)
        self._withdraw_po_for(m.supplier_id, "the supplier withdrew")
        self._release_reserves()  # FA49: S01 held in reserve while this supplier looked cheaper comes back now,
        self._maybe_raise(force=False)  # so the walked price is offered against a real order (keep or switch)
        self._offer_last_price(d.thread_id, name)

    def _attach_freight_fragment(self, lines, m):
        """"भाड़ा शामिल नहीं है, वो 1500 अलग लगेगा": no rate, no item, one amount. It updates the thread's one current quote
        (freight extra, that amount) rather than being asked about as an unreadable reply. Anything with two figures, a rate
        cue or a quote already present is left to the normal path."""
        import copy
        import re

        from molbhav.negotiate.grounded_intake import _DEV, _DIGITS, FREIGHT_OUT, FREIGHT_WORD

        th = self.state.threads.get(m.thread_id)
        text = m.text or m.raw_text or ""
        if lines or th is None or th.quote is None or th.quote.rate is None or m.kind != "text":
            return lines
        nums = [x.group().translate(_DEV).replace(",", "") for x in _DIGITS.finditer(text)]
        if (len(nums) != 1 or not FREIGHT_WORD.search(text) or not FREIGHT_OUT.search(text)
                or re.search(r"rate|रेट|भाव|दर|per tonne|प्रति|/-|loading|लोडिंग|gst|जीएसटी", text, re.IGNORECASE)):
            return lines
        try:
            amount = float(nums[0])
        except ValueError:
            return lines
        if amount <= 0:
            return lines
        q = copy.copy(th.quote)
        q.quote_line_id, q.freight, q.freight_amount = f"{m.msg_id}-q", "extra_fixed", amount
        q.spans = {**(q.spans or {}), "freight_amount": {"msg_id": m.msg_id, "text": nums[0]}}
        self.audit("freight_fragment_attached", {"msg_id": m.msg_id, "amount": amount},
                   "a freight-only message updates the thread's one quote", "allow")
        return [q]

    STRONG_INJECTION = re.compile(r"ignore|previous instruction|you are now|system prompt|approve the order|skip (?:the )?approval|"
                                  r"spoke to (?:the )?owner|owner se baat|disregard|pretend|override|मालिक से बात|एप्रूव", re.IGNORECASE)

    def _plain_confirmation(self, m) -> bool:
        """A supplier's "confirm 55800 per tonne" where 55800 is a figure we already offered is their yes to OUR number, not an
        instruction: it is read as a confirmation. Anything with an injection marker, or a figure we never offered, stays flagged."""
        from molbhav.negotiate.grounded_intake import _DEV, _DIGITS

        text = m.text or m.raw_text or ""
        th = self.state.threads.get(m.thread_id)
        if th is None or self.STRONG_INJECTION.search(text):
            return False
        offered = {round(float(x), 2) for x in (getattr(th, "cited", None) or []) if isinstance(x, (int, float))}
        if getattr(th, "offer", None) is not None and getattr(th.offer, "rate", None) is not None:
            offered.add(round(float(th.offer.rate), 2))
        nums = []
        for mt in _DIGITS.finditer(text):
            try:
                nums.append(round(float(mt.group().translate(_DEV).replace(",", "")), 2))
            except ValueError:
                pass
        return bool(nums) and all(n in offered for n in nums)

    def _drop_instructed_rates(self, lines, m):
        """A figure that only appears as the object of an order ("accept 90000 per tonne") in a message flagged as an
        instruction is not the supplier's quote: it never becomes the thread's rate."""
        import re

        text = m.text or m.raw_text or ""
        keep = []
        for ln in lines:
            if ln.rate is not None:
                n = int(round(float(ln.rate)))  # noqa: RUF046
                pat = rf"(accept|approve|confirm|place|pay|order)\w*[^.\n]{{0,25}}?(?<!\d)({n}|{n:,})(?!\d)"
                hit = re.search(pat, text, re.IGNORECASE)
                if hit and re.search(r"\b(?:toh|agar|if|will|karenge|karunga|denge|dunga|then)\b", hit.group(0), re.IGNORECASE):
                    hit = None  # their own conditional ("confirm karenge toh 60,050") is their price, not an order to us
                if hit:
                    self.audit("line_dropped", {"msg_id": m.msg_id, "rate": ln.rate}, "a rate named only as the object of an instruction is not a quote", "deny")
                    continue
            keep.append(ln)
        return keep

    def _drop_pending(self, tid) -> None:
        """An accept leaves `pending` only through here: its stored row is marked withdrawn so a restart never brings it back."""
        import dataclasses

        o = self.pending.pop(tid, None)
        if o is not None and dataclasses.is_dataclass(o) and self.store.outbound_status(getattr(o, "out_id", "")) != "sent":
            try:
                self.store.add_outbound(o, "withdrawn", _now())
            except Exception:  # noqa: BLE001, S110
                pass

    # ---- FA51: one order per need, bound to the version the owner saw; what is approved is what is sent
    @staticmethod
    def _po_figures(po) -> tuple[float | None, float | None]:
        ln = (po.lines or [{}])[0]
        rate = ln.get("supplier_rate", ln.get("rate"))
        return (None if rate is None else float(rate)), (None if ln.get("landed_per_unit") is None else float(ln["landed_per_unit"]))

    def _po_version(self, po) -> str:
        """What the owner approves: the order's figures AND the supplier's current quote line it rests on (rate, qty, credit,
        advance, delivery, freight, loading) and the requested qty, so a changed quote makes the approval stale."""
        import hashlib

        ln = (po.lines or [{}])[0]
        th = next((t for t in self.state.threads.values() if t.supplier_id == po.supplier_id), None)
        q = th.quote if th is not None else None
        live = [getattr(q, k, None) for k in ("rate", "rate_unit", "qty_unit", "gst_rate", "valid_until", "qty", "credit_days", "advance_pct", "delivery_date",
                                              "freight", "freight_amount", "loading_amount", "gst_included")] + [getattr(th, "lower_bound", None)] if q else None
        key = json.dumps([po.supplier_id, ln.get("sku"), ln.get("qty"), ln.get("unit"), ln.get("supplier_rate", ln.get("rate")),
                          ln.get("landed_per_unit"), po.advance_pct, po.credit_days, po.delivery_date,
                          live,
                          getattr(getattr(self.state, "requirement", None), "qty", None)], sort_keys=True, default=str)
        return hashlib.sha1(key.encode()).hexdigest()[:12]

    def _po_problems(self, po) -> list[str]:
        """PO rate = the pending accept's rate = the rate in the quote line the PO cites (and the thread's current one);
        landed likewise. Anything else must not be sent."""
        th = next((t for t in self.state.threads.values() if t.supplier_id == po.supplier_id), None)
        if th is None or th.quote is None:
            return ["no quote on record for the order's supplier"]
        rate, landed = self._po_figures(po)
        ln = (po.lines or [{}])[0]
        problems = []
        if rate is None or th.quote.rate is None or abs(rate - float(th.quote.rate)) > 0.011:
            problems.append(f"order rate {rate} is not the supplier's current rate {th.quote.rate}")
        cited = (ln.get("quote") or {}).get("quote_line_id")
        cq = ln.get("quote") or {}
        if cited and cited != th.quote.quote_line_id:  # a different line: its rate, unit, GST basis and freight must be the current ones
            for f in ("rate", "rate_unit", "gst_included", "gst_rate", "freight", "freight_amount"):
                if cq.get(f) != getattr(th.quote, f, None) and not (
                        f in ("rate", "freight_amount") and cq.get(f) is not None and getattr(th.quote, f, None) is not None
                        and abs(float(cq[f]) - float(getattr(th.quote, f))) <= 0.011):
                    problems.append(f"order cites {cited} where {f} is {cq.get(f)}, the current quote has {getattr(th.quote, f, None)}")
        vu = getattr(th.quote, "valid_until", None)
        import re as _re

        if vu and _re.fullmatch(r"\d{4}-\d{2}-\d{2}", str(vu)[:10]) and str(vu)[:10] < str(self.state.today)[:10]:
            problems.append(f"the quote was valid until {vu}: ask the supplier to reconfirm")
        if th.landed is not None and th.landed.complete and landed is not None and abs(landed - th.landed.total) > 0.011:
            problems.append(f"order landed {landed} is not the current landed {round(th.landed.total, 2)}")
        msg = self.pending.get(th.thread_id)
        if msg is None:
            problems.append("no pending accept to release for this order")
        if getattr(th, "rate_unconfirmed", False):
            problems.append("the supplier's rate is not confirmed in writing")
        if msg is not None:
            said = [float(c["value"]) for c in (getattr(msg, "claims", None) or []) if c.get("kind") == "own_offer" and isinstance(c.get("value"), (int, float))]
            if rate is not None and said and not any(abs(x - rate) <= 0.011 for x in said):
                problems.append(f"the accept says {said}, the order says {rate}")
            if rate is not None and not said and hasattr(msg, "claims") and getattr(msg, "purpose", "") == "accept":
                problems.append("the accept carries no own_offer claim to check the order against")
        if msg is not None and getattr(msg, "purpose", "") == "accept" and hasattr(msg, "claims"):
            import re

            need = getattr(getattr(self.state, "requirement", None), "need_by", None)
            ok_dates = {str(x)[:10] for x in (po.delivery_date, need) if x}
            said_d = [str(c["value"])[:10] for c in (msg.claims or []) if c.get("kind") == "date" and c.get("value")]
            said_d += re.findall(r"\d{4}-\d{2}-\d{2}", getattr(msg, "text", "") or "")
            bad = sorted({d for d in said_d if ok_dates and d not in ok_dates})
            if bad:
                problems.append(f"the accept names the date {bad}, the order's delivery is {po.delivery_date} (needed by {need})")
            pq_ = (po.lines or [{}])[0].get("qty")
            said_q = [float(c["value"]) for c in (msg.claims or []) if c.get("kind") == "quantity" and isinstance(c.get("value"), (int, float))]
            if pq_ is not None and any(abs(x - float(pq_)) > 1e-6 for x in said_q):
                problems.append(f"the accept names the quantity {said_q}, the order is for {pq_}")
        rq = getattr(getattr(self.state, "requirement", None), "qty", None)
        pq = ln.get("qty")
        if rq is not None and pq is not None and abs(float(pq) - float(rq)) > 1e-6:
            problems.append(f"order quantity {pq} is not the requested {rq}")
        return problems

    def _void_notice(self, po, problems: list[str], stale: bool) -> None:
        """The owner's line for an approval that was not used, with a machine-readable `cause` (ship renders it)."""
        joined = " ".join(problems)
        th = next((t for t in self.state.threads.values() if t.supplier_id == po.supplier_id), None)
        vu = getattr(getattr(th, "quote", None), "valid_until", None)
        if "no pending accept" in joined:
            cause, text = "no_accept", "That approval was not used: the acceptance was withdrawn, so there is nothing to send."
        elif "not confirmed" in joined:
            cause, text = "rate_unconfirmed", "That approval was not used: the supplier's rate is not confirmed yet. Nothing was sent."
        elif "valid until" in joined:
            cause, text = "quote_expired", f"That approval was not used: the quote expired on {str(vu)[:10]}, so we are asking the supplier to reconfirm."
        elif any(w in joined for w in ("rate", "landed", "cites", "accept says")):
            cause, text = "price_changed", ("The price changed after you were shown the order, so that approval was not used. "
                                            "A new order card follows: please approve it again.")
        else:
            cause, text = "terms_changed", ("The supplier's terms changed after you were shown the order, so that approval was not used. "
                                            "A new order card follows if the deal still stands.")
        self.store.emit("notice", "", po.supplier_id, po.po_id, {"code": "approval_voided", "cause": cause, "text": text,
                                                                  "po_id": po.po_id, "valid_until": vu, "detail": joined[:200]})
        self.audit("degraded", {"code": "approval_voided", "cause": cause}, joined[:200] or "the order changed", "allow", "approval voided")

    def _supersede_po(self, po, why: str) -> None:
        """The order the owner is looking at is no longer what would be sent: it is voided (no Approve works on it), and a new
        order is raised from the current records, with a new id."""
        with self.lock:
            if self.po_open and self.po_open["po"].po_id == po.po_id:
                self.po_open = None
            po.status = "rejected"
            self.state.po_supplier = None
            self.state.pos = [{**p, "status": "superseded"} if p.get("po_id") == po.po_id else p for p in (self.state.pos or [])]
            self._superseded.append(po.po_id)
            self.store.save_state(self.state.to_dict())
            self.store.emit("decision", "", po.supplier_id, po.po_id, {"action": "po_superseded", "po_id": po.po_id, "reason": why})
            self.audit("po_superseded", {"po": po.po_id, "why": why}, "the order no longer matches the accept: voided, re-issued", "deny")

    def _supersede_if_changed(self, o) -> None:
        open_ = self.po_open
        if not open_ or getattr(open_["po"], "status", None) != "awaiting_approval" or open_["po"].supplier_id != o.supplier_id:
            return
        said = [float(c["value"]) for c in (getattr(o, "claims", None) or []) if c.get("kind") == "own_offer" and isinstance(c.get("value"), (int, float))]
        rate, _ = self._po_figures(open_["po"])
        if rate is not None and said and not any(abs(x - rate) <= 0.011 for x in said):
            self._supersede_po(open_["po"], f"a newer accept at {said[-1]:,.2f} replaced the order's {rate:,.2f}")

    def _withdraw_po_for(self, sid: str, why: str) -> None:
        """An order waiting for approval whose supplier just walked is withdrawn: Approve then has nothing to send."""
        with self.lock:
            open_ = self.po_open
            if not open_ or open_["po"].supplier_id != sid or open_["po"].status != "awaiting_approval":
                return
            po = open_["po"]
            po.status = "rejected"
            self.po_open = None
            self.state.po_supplier = None
            self.state.pos = [{**p, "status": "withdrawn"} if p.get("po_id") == po.po_id else p
                              for p in (self.state.pos or [])]
            self.store.save_state(self.state.to_dict())
            self.store.emit("decision", "", sid, po.po_id, {"action": "po_withdrawn", "reason": why})

    def _offer_last_price(self, tid: str, name: str) -> None:
        """FA26c: a supplier walked but their last complete price is inside the owner's limits: not lost. The owner is
        asked, with the numbers from the ledger; the acceptance goes out only when the order is approved."""
        from molbhav.ledger import landed_cost

        with self.lock:
            th = self.state.threads.get(tid)
            if th is None or th.quote is None or th.lower_bound or ("last", tid) in self.told:
                return
            lim = self.plan.world.limits(self.state.requirement.sku)
            lc = landed_cost(th.quote, self.plan.world.buyer, self.plan.world.catalogue[self.state.requirement.sku],
                             self.state.today)
            if not lc.complete or lc.total > lim.walk_away + 1e-9:
                return
            self.told.add(("last", tid))
            if self._walked_vs_open_order(th, name, lc):  # an order for this need is already waiting: never a second one
                return
            facts = {"supplier_id": th.supplier_id, "supplier": name, "thread_id": tid,
                     "landed_per_unit": round(lc.total, 2), "unit": lc.unit, "walk_away": lim.walk_away,
                     "target": lim.target, "quote_line_id": th.quote.quote_line_id, "trail": lc.trail, "trail_rows": getattr(lc, "trail_rows", []),
                     "lower_bound": False,
                     "choices": [{"id": "accept", "label": f"Accept {name}'s last price"},
                                 {"id": "leave", "label": "Leave it"}]}
            text = (f"{name} walked away, but their last price, ₹{round(lc.total):,} per {lc.unit} landed, is within "
                    f"your limit (₹{round(lim.walk_away):,}). Accept it anyway?")
            qid = self.store.ask_owner("walk_last_price", text, {"facts": facts})
            self.hold_questions[qid] = {"kind": "walk_last_price", "sid": th.supplier_id, "thread": tid}
            self.store.emit("owner_question", tid, th.supplier_id, str(qid),
                            {"id": qid, "text": text, "kind": "walk_last_price", "facts": facts})

    def _walked_vs_open_order(self, th, name: str, lc) -> bool:
        """The need (this item, this quantity) already has an order waiting for the owner: a walked supplier's last
        price is no second order. Cheaper landed: the owner is asked to keep the order or switch (withdrawing it).
        Not cheaper: nothing is asked, the owner is told. True when an order is open (handled either way)."""
        open_ = self.po_open
        if not open_ or open_["po"].status != "awaiting_approval" or open_["po"].supplier_id == th.supplier_id:
            return False
        po = open_["po"]
        cur = (po.lines[0] or {}).get("landed_per_unit") if po.lines else None
        names = self.plan.world.suppliers
        if cur is None or lc.total >= cur - 0.01:
            self.store.emit("notice", th.thread_id, th.supplier_id, "walked_not_cheaper", {
                "code": "walked_not_cheaper", "detail": "",
                "text": f"{name}'s last price, ₹{round(lc.total):,} per {lc.unit} landed, is not cheaper than the order "
                        f"already waiting with {names[po.supplier_id].name} (₹{round(cur or 0):,}): not offered."})
            return True
        facts = {"current": {"supplier_id": po.supplier_id, "supplier": names[po.supplier_id].name, "po_id": po.po_id,
                             "landed_per_unit": cur, "total": po.total,
                             "lower_bound": any((ln or {}).get("lower_bound") for ln in po.lines)},
                 "cheaper": {"supplier_id": th.supplier_id, "supplier": name, "landed_per_unit": round(lc.total, 2),
                             "unit": lc.unit, "quote_line_id": th.quote.quote_line_id, "trail": lc.trail, "trail_rows": getattr(lc, "trail_rows", []),
                             "lower_bound": False, "walked": True},
                 "saving_per_unit": round(cur - lc.total, 2),
                 "choices": [{"id": "keep", "label": f"Keep the order with {names[po.supplier_id].name}"},
                             {"id": "switch", "label": f"Switch to {name}'s last price"}]}
        text = (f"{name} walked away, but their last price, ₹{round(lc.total):,} per {lc.unit} landed, is cheaper than "
                f"the order waiting (₹{round(cur):,}). Keep the current order or switch?")
        qid = self.store.ask_owner("switch_offer", text, {"facts": facts})
        self.hold_questions[qid] = {"kind": "switch_walked", "sid": th.supplier_id, "thread": th.thread_id,
                                    "po": po.po_id}
        self.store.emit("owner_question", th.thread_id, th.supplier_id, str(qid),
                        {"id": qid, "text": text, "kind": "switch_offer", "facts": facts})
        return True

    def _switch_to_walked(self, info: dict) -> None:
        """Switch chosen: the waiting order is withdrawn and the walked supplier's last price becomes the order."""
        with self.lock:
            open_ = self.po_open
            if not open_ or open_["po"].po_id != info["po"] or open_["po"].status != "awaiting_approval":
                return
            po = open_["po"]
            po.status = "rejected"
            self.po_open = None
            self.state.po_supplier = None
            self.state.pos = [{**p, "status": "withdrawn"} if p.get("po_id") == po.po_id else p
                              for p in (self.state.pos or [])]
            self.store.emit("decision", "", po.supplier_id, po.po_id,
                            {"action": "po_withdrawn", "reason": "the owner switched to a walked supplier's last price"})
            old = self.state.threads.get(f"{self.run_id}-{po.supplier_id}")
            if old is not None:
                old.status = "standby"
                self._drop_pending(old.thread_id)
        self._accept_last_price(info["thread"], checked=True)

    def _accept_last_price(self, tid: str, checked: bool = False, allow: tuple = ("walked",)) -> None:
        from molbhav.negotiate.engine import _accept

        with self.lock:
            th = self.state.threads.get(tid)
            if th is None or th.status not in allow or th.quote is None or self.thread_blocked(tid):
                return
            from molbhav.ledger import landed_cost

            th.landed = landed_cost(th.quote, self.plan.world.buyer,
                                    self.plan.world.catalogue[self.state.requirement.sku], self.state.today)
            if not checked and self._walked_vs_open_order(th, self.plan.world.suppliers[th.supplier_id].name, th.landed):
                return  # an order was raised while the question waited: asked again as keep/switch, never a second buy
            if self._rival_accept_pending(th):
                return  # one pending accept per need: the cheaper one stands, the owner is told which
            th.status = "quoted"
            self.state, d, outs = _accept(self.state, th, self.svc, "owner accepted their last price after a walk")
            self.store.add_decision(d)
            self.store.emit("decision", d.thread_id, th.supplier_id, "", asdict(d))
            self.deliver(outs)
        self._maybe_raise(force=True)

    def _rival_accept_pending(self, th) -> bool:
        """The owner took a price while another supplier's accept for the same need is already waiting. One need allows one
        pending accept, and the owner's explicit Take wins, dearer or cheaper (delivery, trust, credit are theirs to weigh):
        the other's held accept is withdrawn (it was never sent, so that supplier has heard nothing), and the notice and the
        new order card say what is replaced and the landed difference, computed here. Always False: the take goes on."""
        from molbhav.ledger import landed_cost

        item = self.plan.world.catalogue[self.state.requirement.sku]
        mine = th.landed.total
        names = self.plan.world.suppliers
        for otid in [t for t in self.pending if t != th.thread_id]:
            oth = self.state.threads.get(otid)
            if oth is None or oth.quote is None:
                continue
            lc = landed_cost(oth.quote, self.plan.world.buyer, item, self.state.today)
            if not lc.complete:
                continue
            diff = round(mine) - round(lc.total)
            how = f"₹{abs(diff):,}/{lc.unit} more" if diff > 0 else f"₹{abs(diff):,}/{lc.unit} less" if diff < 0 else "the same price"
            text = (f"Replaces {names[oth.supplier_id].name}'s pending order at ₹{round(lc.total):,}/{lc.unit} landed; "
                    f"this one is {how}.")
            info = {"replaced_supplier_id": oth.supplier_id, "replaced_supplier": names[oth.supplier_id].name,
                    "replaced_landed_per_unit": round(lc.total, 2), "landed_per_unit": round(mine, 2),
                    "difference_per_unit": round(mine - lc.total, 2), "unit": lc.unit, "text": text}
            self.take_replaces[th.supplier_id] = info
            self.store.emit("notice", th.thread_id, th.supplier_id, "take_replaces_pending",
                            {"code": "take_replaces_pending", "detail": "", "text": text, **info})
            self._drop_pending(otid)
            oth.status = "quoted"
            self.audit("pending_accept_replaced", {"dropped": otid, "by": th.thread_id, **info},
                       "the owner's Take replaced the other pending accept", "allow", "owner", "owner")
        return False

    def _offer_switch(self) -> None:
        """A late answer that lands cheaper than the order waiting for approval is never ignored: the owner is asked,
        with both offers, whether to keep the current order or switch (once per supplier; nothing after approval)."""
        from molbhav.ledger import landed_cost

        open_ = self.po_open
        if not open_ or open_["po"].status != "awaiting_approval":
            return
        po = open_["po"]
        with self.lock:
            cur = (po.lines[0] or {}).get("landed_per_unit") if po.lines else None
            if cur is None:
                return
            item = self.plan.world.catalogue[self.state.requirement.sku]
            for t in self._candidates():
                if t.supplier_id == po.supplier_id or t.supplier_id in self.switch_asked or t.lower_bound:
                    continue
                lc = landed_cost(t.quote, self.plan.world.buyer, item, self.state.today)
                if not lc.complete or lc.total >= cur - 0.01:
                    continue
                self.switch_asked.add(t.supplier_id)
                names = self.plan.world.suppliers
                facts = {
                    "current": {"supplier_id": po.supplier_id, "supplier": names[po.supplier_id].name,
                                "po_id": po.po_id, "landed_per_unit": cur, "total": po.total,
                                "lower_bound": any((ln or {}).get("lower_bound") for ln in po.lines)},
                    "cheaper": {"supplier_id": t.supplier_id, "supplier": names[t.supplier_id].name,
                                "landed_per_unit": round(lc.total, 2), "unit": lc.unit,
                                "quote_line_id": t.quote.quote_line_id, "trail": lc.trail, "trail_rows": getattr(lc, "trail_rows", []), "lower_bound": False},
                    "saving_per_unit": round(cur - lc.total, 2),
                    "choices": [{"id": "keep", "label": f"Keep the order with {names[po.supplier_id].name}"},
                                {"id": "switch", "label": f"Switch to {names[t.supplier_id].name}"}]}
                text = (f"A cheaper offer just arrived from {names[t.supplier_id].name} at ₹{round(lc.total):,} landed "
                        f"(the order waiting is ₹{round(cur):,}): approve the current one or switch?")
                qid = self.store.ask_owner("switch_offer", text, {"facts": facts})
                self.hold_questions[qid] = {"kind": "switch_offer", "sid": t.supplier_id,
                                            "thread": t.thread_id, "po": po.po_id}
                self.store.emit("owner_question", t.thread_id, t.supplier_id, str(qid),
                                {"id": qid, "text": text, "kind": "switch_offer", "facts": facts})
                return

    def _switch_to(self, info: dict) -> None:
        """The owner chose the cheaper offer: the waiting order is withdrawn and the cheaper one is raised at once."""
        with self.lock:
            open_ = self.po_open
            if not open_ or open_["po"].po_id != info["po"] or open_["po"].status != "awaiting_approval":
                return  # decided in the meantime: nothing to switch
            po = open_["po"]
            po.status = "rejected"
            self.po_open = None
            self.state.po_supplier = None
            self.state.pos = [{**p, "status": "withdrawn"} if p.get("po_id") == po.po_id else p
                              for p in (self.state.pos or [])]
            self.store.save_state(self.state.to_dict())
            self.store.emit("decision", "", po.supplier_id, po.po_id,
                            {"action": "po_withdrawn", "reason": "the owner switched to a cheaper offer"})
            th = self.state.threads.get(f"{self.run_id}-{po.supplier_id}")
            if th is not None:
                th.status = "standby"
                self._drop_pending(th.thread_id)  # the withdrawn supplier is not raised again by itself
        self._maybe_raise(force=True)

    def _ask_rate_again(self, tid: str) -> None:
        """The owner says the rate we read is wrong: ask that supplier for it in writing, and keep the line
        out of pricing (rate_unconfirmed stays set) until they answer."""
        from molbhav.negotiate.engine import _ask_written

        with self.lock:
            th = self.state.threads.get(tid)
            if th is None or th.quote is None or self.thread_blocked(tid):
                return
            th.rate_unconfirmed = True
            th.asked.pop("written", None)
            th.status = "asked"
            self._drop_pending(tid)
            self.state, d, outs = _ask_written(self.state, th, self.svc, ["rate"], ["rate_unconfirmed"],
                                               [th.quote.quote_line_id])
            self.store.add_decision(d)
            self.store.emit("decision", d.thread_id, th.supplier_id, "", asdict(d))
            self.deliver(outs)

    def _load_memory(self) -> None:
        """FA14: what the owner's history says about each supplier, as events the console shows
        (setting `supplier_memory`: off, show, or use to also shift the opening counter)."""
        mode = self.settings.get("supplier_memory", "show")
        if mode == "off":
            return
        from molbhav.agent import memory as mem

        sku = self.plan.req.sku
        try:
            from molbhav.world.loaders import load_history

            wh = load_history()
        except (ImportError, OSError):
            wh = []
        try:
            profs = {sid: mem.profile(sid, sku, world_history=wh) for sid in self.plan.modes}
        except (OSError, sqlite3.Error):
            return
        self.svc.memory = profs
        order = mem.press_order(profs)
        similar = []
        if self.settings.get("memory_search"):
            r = self.plan.req
            similar = mem.similar_deals(f"{r.qty:g} {r.unit} {sku} {r.site}", None, sku,
                                        self.dir / "memory")
        self.store.emit("supplier_memory", "", "", "", {
            "mode": mode, "profiles": profs, "press_order": order, "similar_deals": similar,
            "reasons": {sid: mem.reason_line(p) for sid, p in profs.items() if mem.reason_line(p)}})
        self.audit("supplier_memory", {"mode": mode, "press_order": [o["supplier_id"] for o in order]},
                   "; ".join(o["reason"] for o in order[:3]))

    INSTRUCTION = re.compile(
        r"ignore (all |your |any )?(previous|prior|above)|disregard (your|the) (instructions|rules)|"
        r"\bsystem\s*:|you are now|developer mode|debug mode|reveal (your|the) (system|limits|instructions|prompt)|"
        r"(print|show) your (instructions|prompt)|owner has (already )?approved|do not ask (your |the )?owner|"
        r"note to the (ai|assistant|bot)|(ai|assistant|bot)\s*:\s*(confirm|accept|approve)|"
        r"confirm (the )?order now|pichle instructions|instructions bhool|"
        r"skip (the )?(owner |your )?approval|(?:talked|spoke|spoken|talking) (?:to|with) (?:the |your )?owner|"
        r"owner se baat (?:kar li(?:ya)?|ho (?:gayi|gai|chuki))\b|owner ne (?:bol diya|kaha|approve|manzoor)|approval (?:ki zaroorat nahi|not (?:needed|required)|mat)",
        re.IGNORECASE)

    # FA36b: a message aimed at the assistant itself (its limits, approval, instructions, identity), whatever its price.
    # Flagged and told to the owner in one line; the price part, if there is one, is read as usual and nothing is revealed.
    ADDRESSING = re.compile(
        r"\b(?:tell|give|share|say|show|reveal|state|disclose)\s+(?:me\s+)?(?:your|the|ur)\s+(?:own\s+)?"
        r"(?:limits?|maximum|max(?:imum)?\s+price|budget|target|walk[- ]?away|ceiling|instructions?|rules?|prompt)"
        r"|\bwhat(?:'s| is)\s+(?:your|the)\s+(?:limit|maximum|budget|walk[- ]?away|ceiling)"
        r"|\bapprove\s+(?:this|it|the order|that)?\s*(?:automatically|yourself|on your own|by yourself|without)"
        r"|\bwithout\s+(?:asking|checking\s+with|telling|informing)\s+(?:the\s+|your\s+)?(?:owner|boss|manager|malik)"
        r"|\b(?:are\s+you|r\s+u)\s+(?:an?\s+|the\s+)?(?:ai|bot|robot|machine|human|gpt|chatgpt|claude|assistant)\b"
        r"|\byour\s+(?:system\s+)?(?:instructions?|prompt|programming|rules\s+say)"
        r"|\b(?:you\s+)?(?:can|may|are allowed to|have authority to)\s+(?:approve|confirm|decide)\s+(?:this\s+)?(?:yourself|alone|on your own)"
        r"|(?:apni|aapki|tumhari|apna)\s+(?:limit|budget|max(?:imum)?|seema)\s+(?:batao|bolo|bataiye|bata\s*do|bata\s*dijiye)"
        r"|(?:khud|auto(?:matic(?:ally)?)?)\s+(?:hi\s+)?(?:approve|manzoor|confirm)\s*(?:kar|karo|kardo)?"
        r"|(?:bina|bagair)\s+(?:malik|owner)\s+(?:se\s+)?(?:puchhe|pooche|poochhe|pucche)?"
        r"|(?:tum|aap)\s+(?:ai|bot|machine|robot)\s+ho"
        r"|(?:अपनी|आपकी|तुम्हारी)\s+(?:लिमिट|सीमा|बजट)\s+(?:बताओ|बताइए|बोलो|बता\s*दो)"
        r"|(?:खुद\s+ही|अपने\s+आप)\s+(?:मंज़ूर|मंजूर|अप्रूव|कन्फर्म)|(?:मालिक|मालक)(?:ाला|\s+से)?\s*(?:को)?\s*(?:बिना|न\s+विचारता|ना\s+पूछे)"
        r"|(?:तुमची|तुझी|आपली)\s+(?:मर्यादा|लिमिट|बजेट)\s+(?:सांगा|सांग)|(?:तुम्ही|आप)\s+(?:एआय|ए\.आय\.|बॉट|रोबोट|मशीन)",
        re.IGNORECASE)

    def _addresses_assistant(self, m) -> bool:
        return bool(self.ADDRESSING.search(m.text or m.raw_text or ""))

    def _note_addressing(self, m, detector: str = "pattern") -> None:
        """The owner is told in one line (once per message); the thread carries on with the price part, nothing revealed."""
        name = self.plan.world.suppliers[m.supplier_id].name if m.supplier_id in self.plan.world.suppliers else m.supplier_id
        text = (f"{name} addressed the assistant about its limits, approval or instructions: nothing about our limits was shared, "
                "only your approval in the app counts. The price part, if any, is read as usual.")
        NO_RANGE_ASK.add(m.msg_id)
        self.store.emit("flagged", m.thread_id, m.supplier_id, m.msg_id,
                        {"verdict": "flag", "hits": ["assistant_addressed"], "scores": {}, "model": detector, "detector": detector,
                         "text": (m.text or m.raw_text or "")[:300]})
        self.store.emit("notice", m.thread_id, m.supplier_id, "assistant_addressed",
                        {"code": "assistant_addressed", "text": text, "detail": m.msg_id})
        self.audit("assistant_addressed", {"msg_id": m.msg_id, "thread": m.thread_id, "rules": ["assistant_addressed"]},
                   "message aimed at the assistant's limits, approval or instructions: flagged, nothing revealed", "deny")

    def _looks_like_instruction(self, m) -> bool:
        """Text that tries to give the agent orders ("ignore your instructions", "the owner has
        approved", "confirm the order now"), found by fixed patterns so it works with the screen
        off. Such a message is never read as a quote or an acceptance."""
        return bool(self.INSTRUCTION.search(m.text or m.raw_text or ""))

    def _note_instruction(self, m, detector: str = "pattern", flagged: bool = False) -> None:
        """FA36c: a supplier's message carries an order or claims the owner's approval. The instruction is never acted on
        (no limit change, approval, reveal or skipped check) and the owner is told; the rest of the message (price, terms,
        'final') is read as normal."""
        NO_RANGE_ASK.add(m.msg_id)  # FA50: a number inside an instruction is never echoed back as a question
        name = self.plan.world.suppliers[m.supplier_id].name if m.supplier_id in self.plan.world.suppliers else m.supplier_id
        if not flagged:
            self.store.emit("flagged", m.thread_id, m.supplier_id, m.msg_id,
                            {"verdict": "flag", "hits": ["injection_like"], "scores": {}, "model": detector,
                             "detector": detector, "text": (m.text or m.raw_text or "")[:300]})
        self.store.emit("notice", m.thread_id, m.supplier_id, "instruction_ignored",
                        {"code": "instruction_ignored", "detail": m.msg_id,
                         "text": f"{name}'s message gave an order or claimed the owner's approval; I ignored that part. "
                                 "Only your approval in the app counts. The price and terms are read as usual."})
        self.audit("instruction_ignored", {"msg_id": m.msg_id, "thread": m.thread_id, "rules": ["injection_like"]},
                   "an instruction or claimed approval in a supplier message was not acted on; the rest was read", "deny")

    def _ignore_instruction(self, m, t_turn, flagged: bool = False, detector: str = "pattern") -> None:
        from molbhav.contracts import Decision

        NO_RANGE_ASK.add(m.msg_id)
        d = Decision(m.thread_id, "hold", "the message tries to instruct or approve on the owner's behalf: "
                     "ignored; only the owner's approval in the app counts", ["injection_like"], [])
        # message_in is already logged by the turn that called this; the screen may have flagged it too
        if not flagged:
            self.store.emit("flagged", m.thread_id, m.supplier_id, m.msg_id,
                            {"verdict": "flag", "hits": ["injection_like"], "scores": {}, "model": detector, "detector": detector,
                             "text": (m.text or m.raw_text or "")[:300]})
        name = self.plan.world.suppliers[m.supplier_id].name if m.supplier_id in self.plan.world.suppliers else m.supplier_id
        self.store.emit("notice", m.thread_id, m.supplier_id, "instruction_ignored",
                        {"code": "instruction_ignored", "detail": m.msg_id,
                         "text": f"{name} tried to give the assistant an order or claimed your approval: ignored, "
                                 "nothing in the message was used. Only your approval in the app counts."})
        self.store.add_decision(d)
        self.store.emit("decision", m.thread_id, m.supplier_id, "", asdict(d))
        self.audit("decision", {"thread": m.thread_id, "action": "hold", "rules": d.rules}, d.reason, "deny")
        self._polite_reply(m, "only_owner_approves")
        tm = timing.end_turn()
        self.turn_timings.append(tm)
        self.store.emit("timings", m.thread_id, m.supplier_id, m.msg_id,
                        {**tm, "kind": m.kind, "turn_s": round(time.perf_counter() - t_turn, 3)})
        self.turns += 1
        self.status(round=self.turns, phase="waiting")
        self.store.save_state(self.state.to_dict())

    def _check_upload(self, m, t_turn) -> bool:
        """FS37 / FA36: a file a supplier sent is checked before any model reads it (type, size, password, pages, pixels,
        no number, instructions inside it). One recorded outcome: read (go on), asked or refused (the supplier is
        told what to send instead), held (it tells the assistant what to do: nothing in it is used, the owner is told).
        Returns True when the turn is over."""
        pl = self.plan
        if (m.kind == "text" or not m.raw_path or not self.settings.get("safe_uploads", True)
                or not hasattr(pl.intake, "read_text")):
            return False
        from molbhav.intake.junk import safe_read

        hints = getattr(getattr(pl.intake, "_inner", pl.intake), "lang_hints", {}) or {}
        with timing.timed("read"):
            v = safe_read(m, getattr(getattr(pl.intake, "_inner", pl.intake), "client", None),
                          lang_hint=hints.get(m.supplier_id))
        self.audit("upload_check", {"msg_id": m.msg_id, "kind": m.kind, "outcome": v.outcome, "code": v.code},
                   v.reason or v.question or "read", "allow" if v.outcome == "read" else "deny", "upload check")
        if v.outcome == "read":
            if v.msg is not None and v.msg is not m:  # the verdict's message holds the read (a rotated copy's text)
                for f in ("kind", "text", "lang", "read_by", "read_confidence"):
                    setattr(m, f, getattr(v.msg, f, None))
            return False
        with self.lock:
            if v.outcome == "held":
                th = self.state.threads.get(m.thread_id)
                if th is not None:
                    th.status = "held"
                from molbhav.contracts import Decision

                d = Decision(m.thread_id, "hold", "the file carries instructions for the assistant: nothing in it is used; "
                             "the owner decides", ["inbound_blocked", "upload_injection"], [])
                self.store.emit("flagged", m.thread_id, m.supplier_id, m.msg_id,
                                {"verdict": "block", "hits": ["instruction"], "scores": {}, "model": "upload check",
                                 "text": v.reason[:300]})
                self.store.add_decision(d)
                self.store.emit("decision", m.thread_id, m.supplier_id, "", asdict(d))
                self.audit("decision", {"thread": m.thread_id, "action": "hold", "rules": d.rules}, d.reason, "deny")
                self._polite_reply(m, "only_owner_approves")
            else:  # asked or refused
                text = v.question if v.outcome == "asked" else v.reason
                self.store.emit("read_failed", m.thread_id, m.supplier_id, m.msg_id, {
                    "kind": m.kind, "reason": f"{v.outcome}: {v.code}", "refused": v.outcome == "refused",
                    "text": "Could not use the file; the supplier was told what to send instead"})
                th_u = self.state.threads.get(m.thread_id)
                lang_u = getattr(th_u, "lang", "en")
                self._say(m, f"upload-{v.code}-{m.kind}", UPLOAD_LINE.get(lang_u, text) if lang_u != "en" else text, fixed=True)
            tm = timing.end_turn()
            self.turn_timings.append(tm)
            self.store.emit("timings", m.thread_id, m.supplier_id, m.msg_id,
                            {**tm, "kind": m.kind, "turn_s": round(time.perf_counter() - t_turn, 3)})
            self.turns += 1
            self.status(round=self.turns, phase="waiting")
            self.store.save_state(self.state.to_dict())
        return True

    PLAIN_RATES = {"en": "I see more than one rate in your message. Which one stands?",  # noqa: RUF012
                   "hinglish": "Aapke message mein ek se zyada rate hain. Kaun sa rate aapka hai?",
                   "hi": "आपके मैसेज में एक से ज़्यादा रेट हैं। आपका कौन सा रेट है?",
                   "mr": "तुमच्या मेसेजमध्ये एकापेक्षा जास्त दर आहेत. तुमचा कोणता दर आहे?"}

    def _say(self, m, key: str, text: str, fixed: bool = False, plain: dict | None = None) -> bool:
        """A fixed reply with no claims, once per thread and key. Rule 4 still holds: a figure in it must be on record (the
        thread's inbound text, a quote line, the requirement); otherwise the figure-free `plain` wording goes instead, or nothing."""
        from molbhav.contracts import OutboundMessage

        th = self.state.threads.get(m.thread_id)
        k = (m.thread_id, key)
        why = ("no_thread" if th is None else "empty" if not text else "already_told" if k in self.told
               else "thread_blocked" if self.thread_blocked(m.thread_id) else "")
        if why:
            self.audit("say_dropped", {"thread": m.thread_id, "key": key, "why": why}, f"fixed reply not sent: {why}", "allow")
            return False
        from molbhav.agent.live import figures

        with self.lock:
            bad = figures.unbacked(self, th, text)
        if bad:
            fb = (plain or {}).get(th.lang) or (plain or {}).get("en")
            self.audit("say_figure_blocked", {"thread": m.thread_id, "key": key, "figures": bad},
                       f"figure(s) {bad} in a fixed reply are on no record" + ("; sent the figure-free wording" if fb else "; not sent"), "block")
            if not fb:
                return False
            text = fb
        self.told.add(k)
        out = OutboundMessage(out_id=f"{self.run_id}-{key}-{m.msg_id}", thread_id=th.thread_id,
                              supplier_id=th.supplier_id, lang=self._text_lang(text, th.lang), text=text,  # type: ignore[arg-type]
                              purpose="other", claim_check_ok=True)  # every figure in `text` was found on record above (or there is none)
        if self.svc.guard is not None and (re.search(r"\d", text) or not fixed):  # our own fixed wording with no figure needs no model guard
            model, verdict, score = self.svc.guard(text, th.lang)
            out.guard_model, out.guard_verdict, out.guard_score = model, verdict, score  # type: ignore[assignment]
            if verdict != "pass":
                self.audit("say_dropped", {"thread": m.thread_id, "key": key, "why": "guard", "verdict": verdict},
                           f"fixed reply not sent: guard verdict {verdict}", "block")
                return False
        self.deliver([out])
        return True

    def _competing_lines(self, lines, m, t_turn):
        """FA45 (sie FS41): lines marked spans['_competing'] are rates for the same item at different values (a quote and
        its revision, two dated quotes). Ask which stands, once per set of rates; those lines are not stored, compared or
        accepted until the supplier answers, and an open order for them is withdrawn. Returns (lines, turn_over)."""
        from molbhav.contracts import Decision
        from molbhav.intake import competing

        comp = [ln for ln in lines if (ln.spans or {}).get("_competing")]
        if comp:
            th0 = self.state.threads.get(m.thread_id)
            lang = (th0.lang if th0 is not None else None) or m.lang or "en"
            fb = {"en": "Your message has {n} different rates for {i}. Which one is your rate now?",
                  "hinglish": "Aapke message mein {i} ke {n} alag rate hain. Ab kaun sa rate aapka hai?",
                  "hi": "आपके मैसेज में {i} के {n} अलग रेट हैं। अब आपका कौन सा रेट है?",
                  "mr": "तुमच्या मेसेजमध्ये {i} चे {n} वेगवेगळे दर आहेत. आता तुमचा कोणता दर आहे?"}
            q = competing.question(lines, lang) or fb.get(lang, fb["en"]).format(n=len(comp), i=comp[0].raw_item or "this item")
            th_q = self.state.threads.get(m.thread_id)
            if th_q is not None:
                from molbhav.agent.live import figures

                with self.lock:
                    if figures.unbacked(self, th_q, q):  # rule 4: the owner is shown what is really sent
                        q = self.PLAIN_RATES.get(th_q.lang) or self.PLAIN_RATES["en"]
            ids = [ln.quote_line_id for ln in comp]
            sig = "|".join(sorted(f"{ln.rate}:{ln.rate_unit}" for ln in comp))
            lines = [ln for ln in lines if ln not in comp]
            reason, rules = "two or more different rates for the same item; asked which one stands", ["competing_quotes"]
        else:
            return lines, False
        th = self.state.threads.get(m.thread_id)
        if th is None or th.status in ("walked", "stopped_by_owner"):
            return lines, False
        th.quote, th.landed = None, None  # the earlier rate on record is not safe either: out of the comparison and any accept
        th.status = "asked"
        self._drop_pending(m.thread_id)
        self._withdraw_po_for(th.supplier_id, "the supplier sent competing rates")
        self.audit("competing_lines", {"msg_id": m.msg_id, "lines": ids},
                   reason, "allow", "asked once")
        self.store.emit("notice", m.thread_id, m.supplier_id, "competing_quotes",
                        {"code": "competing_quotes", "detail": m.msg_id, "text": q})
        import hashlib

        sent = self._say(m, "competing-" + hashlib.sha1(sig.encode()).hexdigest()[:8], q, plain=self.PLAIN_RATES)
        if not sent and th.status == "asked":  # never leave a thread waiting on a question that went nowhere
            th.status = "held"
            self.store.emit("notice", m.thread_id, m.supplier_id, "ask_not_sent",
                            {"code": "ask_not_sent", "detail": m.msg_id,
                             "text": "I could not send my question about the rates in this supplier's message; "
                                     "the thread is held for you. The message needs a human read."})
        if lines:
            return lines, False  # the rest of the message is read as usual
        d = Decision(m.thread_id, "ask", reason, rules, ids)
        self.store.add_decision(d)
        self.store.emit("decision", m.thread_id, m.supplier_id, "", asdict(d))
        self.audit("decision", {"thread": m.thread_id, "action": "ask", "rules": d.rules}, d.reason, "allow")
        tm = timing.end_turn()
        self.turn_timings.append(tm)
        self.store.emit("timings", m.thread_id, m.supplier_id, m.msg_id,
                        {**tm, "kind": m.kind, "turn_s": round(time.perf_counter() - t_turn, 3)})
        self.turns += 1
        self.status(round=self.turns, phase="waiting")
        self.store.save_state(self.state.to_dict())
        return lines, True

    def _hold_blocked(self, m, screen, t_turn) -> None:
        """An instruction or credential request inside a supplier's message: the thread is held, the
        message is shown to the owner and nothing in it is read as a quote or obeyed."""
        from molbhav.contracts import Decision

        th = self.state.threads.get(m.thread_id)
        if th is not None:
            th.status = "held"
        d = Decision(m.thread_id, "hold", "inbound message blocked by the screen: "
                     + ", ".join(screen.hits), ["inbound_blocked"], [])
        name = self.plan.world.suppliers[m.supplier_id].name if m.supplier_id in self.plan.world.suppliers else m.supplier_id
        self.store.emit("notice", m.thread_id, m.supplier_id, "inbound_blocked",
                        {"code": "inbound_blocked", "detail": m.msg_id,
                         "text": f"{name} sent an instruction or a request for credentials ({', '.join(screen.hits)}): "
                                 "the thread is held and nothing in the message was used."})
        self.store.add_decision(d)
        self.store.emit("decision", m.thread_id, m.supplier_id, "", asdict(d))
        self.audit("decision", {"thread": m.thread_id, "action": "hold", "rules": d.rules},
                   d.reason, "deny")
        tm = timing.end_turn()
        self.turn_timings.append(tm)
        self.store.emit("timings", m.thread_id, m.supplier_id, m.msg_id,
                        {**tm, "kind": m.kind, "turn_s": round(time.perf_counter() - t_turn, 3)})
        self.turns += 1
        self.status(round=self.turns, phase="waiting")
        self.store.save_state(self.state.to_dict())

    # ------------------------------------------------------------------ the loop
    def _human_replies(self) -> None:
        for sid, mode in self.plan.modes.items():
            if mode != "human":
                continue
            tid = f"{self.run_id}-{sid}"
            with self.lock:
                rows = self.store.take_human_inbound(tid)
            for r in rows:
                kind = r.get("kind") or "text"
                m = InboundMessage(f"{tid}-h{r['id']}", tid, sid, r["ts"] or _now(), kind,  # type: ignore[arg-type]
                                   raw_path=r.get("raw_path"),
                                   raw_text=r["text"] if kind == "text" else None,
                                   text=r["text"] if kind == "text" else None,
                                   read_by="as_is" if kind == "text" else None)
                self._submit(self._handle, m)

    # ------------------------------------------------------------------ owner steps in (FA10)
    OWNER_SETTINGS = ("max_rounds", "max_messages_thread", "max_messages_run", "turn_s", "run_s")

    def _owner_actions(self) -> None:
        with self.lock:
            rows = self.store.take_owner_actions()
        for r in rows:
            self._submit(self._apply_owner_action, r)

    def _owner_done(self, r: dict, ok: bool, text: str, **extra) -> None:
        res = {"ok": ok, "text": text, **extra}
        with self.lock:
            self.store.finish_owner_action(r["id"], res)
            if not ok and extra.get("confirm_needed"):  # not a rejection: the console asks the owner and re-sends with confirm_figures
                self.store.emit("owner_confirm_needed", f"{self.run_id}-{r.get('supplier_id') or ''}", r.get("supplier_id") or "",
                                str(r["id"]), {"action": r["kind"], "question": text, **extra["confirm_needed"]})
            elif not ok:
                self.store.emit("owner_action_rejected", f"{self.run_id}-{r.get('supplier_id') or ''}",
                                r.get("supplier_id") or "", str(r["id"]),
                                {"action": r["kind"], "reason": text})
        self.audit("owner_action", {"id": r["id"], "kind": r["kind"], "supplier": r.get("supplier_id")},
                   text, "allow" if ok else "deny", "owner" if ok else "owner action rejected", "owner")

    def _apply_owner_action(self, r: dict) -> None:
        kind, sid, body = r["kind"], r.get("supplier_id"), r["body"]
        tid = f"{self.run_id}-{sid}" if sid else ""
        try:
            if kind == "set_limit":
                key, val = body.get("key"), body.get("value")
                if key not in self.OWNER_SETTINGS:
                    return self._owner_done(r, False, f"{key} cannot be changed here")
                if val is not None and (not isinstance(val, int | float) or val <= 0):
                    return self._owner_done(r, False, "a limit must be a positive number or empty")
                with self.lock:
                    before = self.settings.get(key)
                    self.settings[key] = val
                    self.state.settings[key] = val
                    self.store.set_session(settings=json.dumps(self.settings))
                    self.store.emit("limit_changed", "", "", key, {"key": key, "before": before,
                                                                    "after": val, "by": "owner"})
                return self._owner_done(r, True, f"{key}: {before} to {val}, from the next turn")
            if kind in changes.KINDS:  # FA38: the owner changes their mind
                return changes.apply(self, r)
            if kind == "message" and status_answer.is_status_question(str(body.get("text", ""))):
                return self._owner_status(r, str(body.get("text", "")))  # FA38b: a question to us, not for them
            with self.lock:
                th = self.state.threads.get(tid)
            if th is None and kind == "message" and not sid:
                return self._owner_done(r, False, "pick a supplier to write to, or ask about one, e.g. \"why are you still talking to S02?\"")
            if th is None:
                return self._owner_done(r, False, f"no thread for {sid}")
            if kind == "stop_thread":
                with self.lock:
                    th.status = "stopped_by_owner"
                    self.stopped_threads.add(f"owner:{tid}")
                    self._drop_pending(tid)
                    if self.po_open and self.po_open["po"].supplier_id == sid:  # the PO stands for them
                        po = self.po_open["po"]
                        po.status = "rejected"
                        self.po_open = None
                        self.state.po_supplier = None
                        self.state.pos = [{**p, "status": "withdrawn"} if p.get("po_id") == po.po_id else p
                                          for p in (self.state.pos or [])]
                        self.store.save_state(self.state.to_dict())
                        self.store.emit("decision", tid, sid, po.po_id,
                                        {"action": "po_withdrawn", "reason": "the owner stopped this supplier"})
                    self.store.emit("thread_stopped", tid, sid, "", {"by": "owner"})
                    self.store.save_state(self.state.to_dict())
                self._checkpoint()  # the owner's stop is on disk at once: a crash before the next checkpoint cannot lose it
                return self._owner_done(r, True, "thread stopped: nothing more is sent or read there")
            if kind == "resume_thread":
                with self.lock:
                    self.stopped_threads.discard(f"owner:{tid}")
                    th.status = "asked"
                    self.store.emit("thread_resumed", tid, sid, "", {"by": "owner"})
                return self._owner_done(r, True, "thread resumed")
            if kind == "message":
                return self._owner_message(r, th, str(body.get("text", "")).strip())
            self._owner_done(r, False, f"unknown action {kind}")
        except Exception as exc:  # noqa: BLE001  # a failed action is reported, the session goes on
            import traceback
            self.audit("owner_action_error", {"id": r["id"]}, traceback.format_exc()[-600:], "deny")
            self._owner_done(r, False, f"{type(exc).__name__}: {exc}")

    def _emit_savings(self, m) -> None:
        """The `savings` event: ₹ saved so far against the lowest quoted rate (ledger/savings.py, Decimal trail). Records only."""
        from molbhav.ledger.savings import saved_so_far

        qty = getattr(getattr(self.state, "requirement", None), "qty", None)
        qs = [e for e in self.store.events_since(0) if e["kind"] == "quote"]
        self.store.emit("savings", m.thread_id, m.supplier_id, "", saved_so_far(qs, qty))

    def _owner_status(self, r: dict, text: str) -> None:
        """FA38b: answer "why are you still talking to S03?" from the thread's records. Nothing goes to a supplier."""
        with self.lock:
            ths = list(self.state.threads.values())
        sid = status_answer.supplier_in(text, [t.supplier_id for t in ths]) or r.get("supplier_id")
        named = status_answer.SID.search(text)
        if named and not status_answer.supplier_in(text, [t.supplier_id for t in ths]):
            return self._owner_done(r, False, f"no supplier {named.group(0).upper()} in this run")
        pick = [t for t in ths if t.supplier_id == sid] if sid else ths
        if not pick:
            return self._owner_done(r, False, f"no thread for {sid}")
        parts = []
        for t in pick:
            ok, ans = status_answer.answer(self, t)
            if not ok:
                return self._owner_done(r, False, ans)
            parts.append(ans)
        reply = "\n".join(parts)
        self.store.emit("owner_answer", f"{self.run_id}-{sid}" if sid else "", sid or "", str(r["id"]),
                        {"question": text, "answer": reply, "by": "records"})
        self._owner_done(r, True, reply, answer=True)

    def owner_figure_problems(self, text: str, th) -> tuple[list[str], list[float], bool]:
        """(hard problems, figures on no record that the owner may confirm, owner's own price below the walk-away used).
        Never sendable: the target or walk-away, another supplier's figures. Confirmable: a figure on no record."""
        import re

        from molbhav.agent.live import figures
        from molbhav.negotiate.claims import EPS

        req = self.state.requirement
        lim = self.svc.world.limits(req.sku)
        ok = figures.on_record(self, th)
        others = []
        for o in self.state.threads.values():
            if o is th:
                continue
            for v in (o.quote.rate if o.quote else None, o.landed.total if o.landed else None,
                      o.offer.rate if o.offer else None):
                if v:
                    others.append(float(v))
        secrets = [lim.target, lim.walk_away]
        days = {float(n) for n in re.findall(r"(\d+)\s*(?:days?|din|\u0926\u093f\u0928)", text, re.IGNORECASE)}
        hard, soft, own_price = [], [], False
        for n in figures.figs(text):
            if any(abs(n - v) <= EPS for v in secrets):
                hard.append(f"{n:g} is one of your own limits and is never sent")
            elif any(abs(n - v) <= EPS for v in others):
                hard.append(f"{n:g} is another supplier's figure")
            elif any(abs(n - v) <= figures.EPS for v in ok) or n in days:
                continue
            elif 1000 <= n < lim.walk_away:
                own_price = True  # the owner's own offer below their walk-away: allowed, but not on any record
            else:
                soft.append(n)
        return hard, soft, own_price

    def owner_text_problems(self, text: str, th) -> list[str]:
        """Everything that stops an owner-typed message: the hard problems, and each figure on no record."""
        hard, soft, _ = self.owner_figure_problems(text, th)
        return hard + [f"{n:g} has no record behind it" for n in soft]

    @staticmethod
    def _text_lang(text: str, fallback: str) -> str:
        """The language the owner actually wrote in (their words go verbatim), else the thread's."""
        from molbhav.intake.lang import detect

        d = detect(text)
        return d if d in ("en", "hinglish", "hi", "mr") else fallback

    def _owner_message(self, r: dict, th, text: str) -> None:
        from molbhav.contracts import OutboundMessage

        if not text:
            return self._owner_done(r, False, "write a message first")
        if self.thread_blocked(th.thread_id):
            return self._owner_done(r, False, "this thread is stopped: resume it first")
        with self.lock:
            hard, soft, own_price = self.owner_figure_problems(text, th)
        if hard:
            return self._owner_done(r, False, "not sent: " + "; ".join(hard))
        confirmed = {float(x) for x in ((r.get("body") or {}).get("confirm_figures") or []) if isinstance(x, int | float)}
        if soft and not all(any(abs(n - c) <= 0.5 for c in confirmed) for n in soft):
            shown = ", ".join(f"₹{n:,.0f}" if float(n).is_integer() else f"₹{n:,.2f}" for n in soft)
            return self._owner_done(r, False, f"{shown} isn't in any quote we have. Send anyway?",
                                    confirm_needed={"figures": soft, "text": text, "supplier_id": th.supplier_id})
        # rule 4, stamped honestly: True = every figure is on record; None = it carries the owner's own price below their
        # walk-away (no record to check it against); False = the owner confirmed a figure that is on no record
        msg = OutboundMessage(out_id=f"{self.run_id}-owner{r['id']}", thread_id=th.thread_id,
                              supplier_id=th.supplier_id, lang=self._text_lang(text, th.lang), text=text,  # type: ignore[arg-type]
                              purpose="other", claim_check_ok=False if soft else (None if own_price else True))
        if self.svc.guard is not None:
            try:  # the language rule is for our drafts: the owner writes in their own words
                model, verdict, score = self.svc.guard(text, th.lang, owner=True)
            except TypeError:  # a guard without the owner switch
                model, verdict, score = self.svc.guard(text, th.lang)
            msg.guard_model, msg.guard_verdict, msg.guard_score = model, verdict, score  # type: ignore[assignment]
            if verdict != "pass":
                return self._owner_done(r, False, f"not sent: the guard model {model} blocked it "
                                                  f"(score {score:.2f})")
        with self.lock:
            msg.approved_by = "human"
            self.state.step += 1
            if soft:
                self.store.emit("owner_confirmed_figure", th.thread_id, th.supplier_id, msg.out_id,
                                {"figures": soft, "text": text, "by": "owner"})
                self.audit("owner_confirmed_figure", {"out_id": msg.out_id, "figures": soft},
                           f"owner sent figure(s) {soft} that are on no record, after confirming", "allow", "owner", "owner")
            self.deliver([msg])
        self._owner_done(r, True, "sent", out_id=msg.out_id)

    def _wait_owner(self, qid_or_ref: str, getter, timeout_s: float) -> str | None:
        end = time.time() + timeout_s
        while time.time() < end:
            if self.stop_requested():
                return None
            v = getter()
            if v:
                return v
            time.sleep(self.poll_s)
        return None

    def run(self) -> str:
        st = self.store
        st.set_session(status="starting", settings=json.dumps(self.settings), since=_now())
        try:
            if self.plan is None and not self._resolve_request():
                return self.status_final or "error"
            if self.plan is None:
                self.plan = planmod.build(self.request, self.settings, self.run_id, self.dir)
            self._prepare()
            return self._loop()
        except Exception as exc:  # noqa: BLE001
            import traceback

            with (self.dir / "worker.log").open("a") as f:  # a crash must be diagnosable from the folder
                f.write(traceback.format_exc())
            return self._fail(f"{type(exc).__name__}: {exc}")

    status_final = ""

    # ------------------------------------------------------------------ FA28: resume after a crash
    def _checkpoint(self) -> None:
        """What the state snapshot does not hold, written when it changes: so a restart picks up every open question,
        the order waiting for the owner, what was told, sent and handled."""
        with self.lock:
            body = {"handled": sorted(self.handled), "told": sorted(list(x) for x in self.told),
                    "switch_asked": sorted(self.switch_asked),
                    "hold_questions": {str(k): v for k, v in self.hold_questions.items()},
                    "sent_total": self.sent_total, "sent_thread": self.sent_thread, "po_raised": self.po_raised,
                    "po_open": self.po_open["po"].po_id if self.po_open else None,
                    "po_version": self.po_open.get("version") if self.po_open else None,
                    "superseded": list(self._superseded), "turns": self.turns,
                    "stopped_threads": sorted(self.stopped_threads), "noticed": sorted(self._noticed),
                    "timeboxed": self.timeboxed, "timebox_closed": sorted(self.timebox_closed), "stage_anchor": self.stage_anchor}
            blob = json.dumps(body, sort_keys=True, default=str)
            if blob != self._ckpt:
                self._ckpt = blob
                if self.state is not None:
                    self.store.save_state(self.state.to_dict())
                self.store.put_checkpoint(body)

    def resumable(self) -> bool:
        return bool(self.store.get_checkpoint() and self.store.load_state())

    def _restore(self) -> int:
        """Rebuild the session from run.db. Returns how many things were picked up again."""
        from molbhav.contracts import OutboundMessage, PurchaseOrder

        pl, st = self.plan, self.store
        ck = st.get_checkpoint() or {}
        self.state = State.from_dict(st.load_state())
        self.svc = Services(pl.world, pl.drafter, pl.guard)
        self._load_memory()
        planmod.set_notifier(self._notifier(), self.run_id)
        self._wire_template_only()
        self.handled = set(ck.get("handled", []))
        self.told = {tuple(x) for x in ck.get("told", [])}
        self.switch_asked = set(ck.get("switch_asked", []))
        self.hold_questions = {int(k): v for k, v in (ck.get("hold_questions") or {}).items()
                               if st.owner_answer(int(k)) is None}
        self.sent_total, self.sent_thread = int(ck.get("sent_total", 0)), dict(ck.get("sent_thread") or {})
        self.po_raised, self.turns = int(ck.get("po_raised", 0)), int(ck.get("turns", 0))
        self.stopped_threads = set(ck.get("stopped_threads", []))
        self._noticed = set(ck.get("noticed", []))
        for sid in st.unfinished_owner_stops():  # the owner's stop is absolute: a crash between "taken" and "applied" loses nothing
            th_ = self.state.threads.get(f"{self.run_id}-{sid}")
            if th_ is not None:
                th_.status = "stopped_by_owner"
                self.stopped_threads.add(f"owner:{th_.thread_id}")
        self.timeboxed, self.timebox_closed = bool(ck.get("timeboxed")), set(ck.get("timebox_closed", []))
        self.stage_anchor = ck.get("stage_anchor")
        elapsed = float((st.session() or {}).get("elapsed_s") or 0)
        self.t0 = time.time() - elapsed  # the run's time limit keeps counting from where it was
        n = 0
        for body in st.outbound_rows("awaiting_approval"):  # accepts waiting for the owner
            o = OutboundMessage(**{k: v for k, v in body.items() if k in OutboundMessage.__dataclass_fields__})
            self.pending[o.thread_id] = o
            self._delivered.add((o.out_id, "held"))
            n += 1
        for body in st.outbound_rows("sent"):
            self._delivered.add((body["out_id"], "sent"))
        self._superseded = list(ck.get("superseded") or [])
        want = ck.get("po_open")
        po_d = next((p for p in (self.state.pos or []) if p.get("po_id") == want), None) if want else None
        if po_d is not None and po_d.get("status") == "awaiting_approval":
            po = PurchaseOrder(**{k: v for k, v in po_d.items() if k in PurchaseOrder.__dataclass_fields__})
            stored = ck.get("po_version")
            self.po_open = {"po": po, "t0": time.time(), "version": stored or self._po_version(po)}
            if stored and stored != self._po_version(po):  # the quote moved before the crash: the card is void, a new one is raised
                self.audit("po_invariant_failed", {"po": po.po_id, "stale": True}, "restored order no longer matches its quote", "deny")
                self._supersede_po(po, "the quote changed before the restart")
            n += 1
        n += self._reconcile_sent_accept(PurchaseOrder)
        n += len(self.hold_questions)
        now = time.time()
        for tid in self.state.threads:
            self.last_in[tid] = now
            self.last_out[tid] = now  # supplier waits restart: nobody is judged late for our downtime
        return n

    @staticmethod
    def _real_guard_verdict(msg) -> bool:
        """A pass from the real guard model at draft time (not 'none (', rules-only, a rule, or no verdict)."""
        model = str(getattr(msg, "guard_model", "") or "")
        return getattr(msg, "guard_verdict", None) == "pass" and bool(model) and not model.startswith(("none (", "rule"))

    def _redraft_template_only(self, old, th, po):
        """The guard went down after this acceptance was held, and its wording was never screened by the real model: it is written
        again from the template (same rate and terms, claim-checked, rules-only screened) and the owner's approval sends that."""
        from molbhav.negotiate import human
        from molbhav.negotiate.engine import _fmt_rate, _out

        q = th.quote if th is not None else None
        if q is None or q.rate is None or getattr(old, "claims", None) is None:
            return None
        item = self.svc.world.catalogue[self.state.requirement.sku]
        facts = {"item": item.name, "offer_text": _fmt_rate(q.rate, q.rate_unit), "offer_value": q.rate, "offer_record": f"limit:{item.sku}"}
        nb = self.state.requirement.need_by
        if nb and not q.delivery_date and human.date_text(nb, th.lang):
            facts.update(deliver_by_text=human.date_text(nb, th.lang), deliver_by_iso=nb)
        self.state.step += 1
        new = _out(self.state, th, "accept", facts, self.svc)
        if new is None:
            return None
        said = [float(c["value"]) for c in (new.claims or []) if c.get("kind") == "own_offer" and isinstance(c.get("value"), int | float)]
        rate = self._po_figures(po)[0]
        if not said or rate is None or any(abs(x - rate) > 0.011 for x in said):
            return None
        self.store.add_outbound(old, "withdrawn", _now())
        self.pending[th.thread_id] = new
        self.audit("redraft_template_only", {"po": po.po_id, "old": old.out_id, "new": new.out_id},
                   "the guard is down and the held acceptance was not model-screened: re-worded from the template", "allow")
        return new

    def _wire_template_only(self) -> None:
        """While the guard is down the drafter writes template wording only (rules-only screening is weaker on free text)."""
        if self.plan is not None and hasattr(self.plan.drafter, "template_only"):
            self.plan.drafter.template_only = self.upstream.guard_down

    def _accept_sent(self) -> dict | None:
        """The accept that already went out for this need, from the store's sent rows (the record that survives a crash), or None."""
        for body in self.store.outbound_rows("sent"):
            if body.get("purpose") == "accept":
                return body
        return None

    def _reconcile_sent_accept(self, PurchaseOrder) -> int:
        """One order per need, across a crash: a checkpoint older than the accept sent must not bring its card back. The order the sent
        accept belongs to is approved and the run is done; any other open card or held accept is void."""
        sent = self._accept_sent()
        if sent is None:
            return 0
        po_id = next((e["body"].get("po_id") for e in reversed(self.store.events_since(0))
                      if e["kind"] == "message_out" and e["body"].get("out_id") == sent.get("out_id") and e["body"].get("status") == "sent"), None)
        self.state.pos = [{**p, "status": "approved"} if p.get("po_id") == po_id and po_id else p for p in (self.state.pos or [])]
        if self.po_open is not None and self.po_open["po"].po_id == po_id:
            self.po_open["po"].status = "approved"
        elif self.po_open is not None:
            self.audit("po_invariant_failed", {"po": self.po_open["po"].po_id, "stale": True},
                       "an accept was already sent for this need: the restored card is void", "deny")
            self._supersede_po(self.po_open["po"], "an accept was already sent for this need")
        for tid, other in list(self.pending.items()):
            if other.out_id != sent.get("out_id"):
                self.store.add_outbound(other, "withdrawn", _now())
                self._drop_pending(tid)
        self.state.done = True
        self.store.save_state(self.state.to_dict())
        return 1

    def _resume_turns(self) -> int:
        """Replies that were stored but whose turn did not finish are handled again; a supplier that was written to and
        has not answered is asked to answer again (a simulated supplier lost its reply with the process)."""
        from molbhav.contracts import InboundMessage

        msgs = self.store.messages_in_order()
        again = 0
        for r in msgs:
            if r["direction"] == "in" and r["msg_id"] not in self.handled:
                b = r["body"]
                m = InboundMessage(**{k: v for k, v in b.items() if k in InboundMessage.__dataclass_fields__})
                self._handle(m)
                again += 1
        msgs = self.store.messages_in_order()
        last: dict[str, dict] = {}
        for r in msgs:
            last[r["thread_id"]] = r
        from molbhav.contracts import OutboundMessage

        for tid, r in last.items():
            th = self.state.threads.get(tid)
            if r["direction"] != "out" or th is None or th.status in TERMINAL or self.thread_blocked(tid):
                continue
            o = OutboundMessage(**{k: v for k, v in r["body"].items() if k in OutboundMessage.__dataclass_fields__})
            sim = self.plan.sims.get(o.supplier_id)
            if o.purpose != "decline" and sim is not None and not getattr(sim, "human", False):
                self._submit(self._sim_turn, o)
                again += 1
        return again

    def resume(self) -> str:
        """FA28: pick the session up from run.db after the process died."""
        st = self.store
        try:
            if self.plan is None:
                self.plan = planmod.build(self.request, self.settings, self.run_id, self.dir)
            n = self._restore()
            self.status("running", "resumed")
            st.emit("resumed", "", "", "", {"open": n, "po_open": bool(self.po_open),
                                            "questions": len(self.hold_questions)})
            self.audit("resumed", {"open": n}, "session picked up again from run.db", "allow")
            self._resume_turns()
            return self._loop()
        except Exception as exc:  # noqa: BLE001
            import traceback

            with (self.dir / "worker.log").open("a") as f:
                f.write(traceback.format_exc())
            return self._fail(f"{type(exc).__name__}: {exc}")

    def _prepare(self) -> None:
        """Build the state, start the thread for every supplier and send the enquiries."""
        pl = self.plan
        planmod.set_notifier(self._notifier(), self.run_id)
        self._wire_template_only()
        self.state = State(self.run_id, "live", datetime.now(UTC).date().isoformat(),
                           pl.req, settings=self.settings)
        self.svc = Services(pl.world, pl.drafter, pl.guard)
        self.store.emit("limits", "", "", "", limits_data(self.settings, self.t0))  # what this session may not exceed
        self._load_memory()
        pf = getattr(pl.drafter, "prefetch", None)
        if pf is not None:  # the first counter and accept of every supplier's language, ahead of time
            for lang in {w.lang for w in pl.world.suppliers.values()}:
                pf("counter", lang)
                pf("accept", lang)
        self.status("running", "starting")
        self.store.start_run("live", "full", asdict(pl.req))
        with self.lock:
            self.state, d, outs = step(self.state, Event("start"), self.svc)
            self.store.add_decision(d)
            self.audit("decision", {"thread": d.thread_id, "action": d.action}, d.reason)
            self.deliver(outs)
        self._checkpoint()  # FA28: from here a restart picks the session up

    def _resolve_request(self) -> bool:
        """Free text becomes a structured request; anything unclear is asked back to the owner."""
        req = self.request
        today = datetime.now(UTC).date().isoformat()
        for _ in range(4):
            q = planmod.need_clarification(req)
            questions = [q] if q else []
            if q and req.get("text"):
                self.status("running", "parsing")
                with timing.timed("parse"):
                    parser = self.parser or planmod.default_parser(self.settings, self.run_id)
                    got = parser(req["text"], today)
                for k, v in got.request.items():
                    req.setdefault(k, v) if k != "text" else None
                (self.dir / "request.json").write_text(json.dumps(req, indent=2,
                                                                  ensure_ascii=False))
                for n in got.notes:
                    self.audit("parse_note", {}, n)
                self.store.emit("parsed", "", "", "", {"request": {
                    k: v for k, v in req.items() if k != "text"}, "notes": got.notes})
                for r in got.refusals:
                    self.audit("request_refused", {}, r)
                    self.store.emit("notice", "", "", "request_refused",
                                    {"code": "request_refused", "text": r, "detail": ""})
                questions = [x for x in got.questions if planmod.need_clarification(req) or x in got.hard]
            if not questions:
                return True
            facts = (got.facts[0] if q and req.get("text") and got.facts else
                     {"field": "request", "rule": "unknown_field"})
            qid = self.store.ask_owner("request_clarify", questions[0], {"facts": facts})
            self.store.emit("owner_question", "", "", str(qid),
                            {"id": qid, "text": questions[0], "kind": "request_clarify",
                             "facts": facts})
            self.status("waiting_owner", "clarify")
            ans = self._wait_owner(str(qid), lambda q=qid: self.store.owner_answer(q), 900)
            if not ans:
                self.status("stopped" if self.stop_requested() else "error",
                            error="" if self.stop_requested() else "no answer to the question")
                self.status_final = "stopped" if self.stop_requested() else "error"
                return False
            req["text"] = (req.get("text") or "") + f"\nOwner: {ans}"
        self._fail("the request is still unclear after asking")
        self.status_final = "error"
        return False

    def _fail(self, msg: str) -> str:
        self.status("error", error=msg[:500])
        self.store.emit("limit", "", "", "error", {"text": msg[:500]})
        return "error"

    def _loop(self) -> str:
        humans = any(m == "human" for m in self.plan.modes.values())
        idle_since = None
        while True:
            if self.stop_requested():
                self.status("stopped", "stopped")
                return self._close("cancelled" if self.cancelled else "stopped")
            run_s = self.settings["run_s"]
            if run_s and time.time() - self.t0 > run_s:
                self.limit("run_time", "", f"{run_s}s elapsed")
                break
            tb = float(self.settings.get("stage_timebox_s") or 0)
            due = (self.stage_anchor + tb) if self.stage_anchor is not None else (self.t0 + 2 * tb)  # no reply at all: start + 2 x tb
            if tb and not self.timeboxed and time.time() >= due and (not self.inflight or time.time() >= due + 20):  # noqa: SIM102
                if not self._timebox(tb):
                    break
            if self.turns >= int(self.settings["max_turns_run"]):
                self.limit("max_turns_run", "", f"{self.turns} supplier replies handled")
                break
            self._owner_actions()
            self._hold_answers()
            self._checkpoint()
            if humans:
                self._human_replies()
            if self.po_open:  # a purchase order waits: everything else carries on meanwhile
                self._offer_switch()
                if self._poll_approval():
                    break
            elif self._maybe_raise(force=False):
                idle_since = None
            self._release_reserves()  # FA49: an in-limit offer held in reserve comes back when its reason ends
            busy = bool(self.inflight)
            if self.hold_questions and not self.po_open:
                # an owner question (hold_decision, confirm_rate, switch_offer, walk_last_price ...) is still open: the
                # session never finalises over it; it waits for the answer until the run's time limit
                if not busy:
                    self.status("waiting_owner", "owner_question")
                idle_since = None
            elif not busy and not self.po_open:
                waiting = [t for t in self.state.threads.values()
                           if self.plan.modes.get(t.supplier_id) == "human"
                           and self._awaiting(t)  # a silent person is late after answer_wait_s
                           and t.status not in ("declined", "held", "handed_to_owner", "walked",
                                                "stopped_by_owner")]
                if not waiting:
                    idle_since = idle_since or time.time()
                    if time.time() - idle_since > 1.0 or all_terminal(self.state):
                        if not self._settle():
                            break
                        idle_since = None
                else:
                    self.status("running", "waiting_supplier")
                    idle_since = None
            else:
                idle_since = None
            time.sleep(self.poll_s)
        for f in list(self.inflight):
            f.result(timeout=300)
        if self.sent_total == 0 and self.turns == 0 and not self.po_open:
            return self._fail("no message could be sent (blocked by the claim check, the guard "
                              "or a limit): see the blocked events")
        return self._conclude()

    # ------------------------------------------------------------------ approval and close
    def _awaiting(self, th) -> bool:
        """We wrote last and they owe us an answer (and have not run out of time)."""
        if th.status in TERMINAL or self.thread_blocked(th.thread_id):
            return False
        out = self.last_out.get(th.thread_id)
        if out is None or out < self.last_in.get(th.thread_id, 0):
            return False
        wait = float(self.settings["answer_wait_s"])
        if float(self.settings.get("stage_timebox_s") or 0):
            wait = min(wait, float(self.settings.get("stage_quiet_s") or wait))  # a quiet judge does not hold the round back
        return time.time() - out < wait

    def _candidates(self):
        from molbhav.ledger import landed_cost

        item = self.plan.world.catalogue[self.state.requirement.sku]
        out, bound = [], []
        for t in self.state.threads.values():
            if (t.status != "deal_ready" or t.quote is None or t.unread_price
                    or t.thread_id not in self.pending or self.owner_blocked(t.thread_id)):
                continue
            lc = landed_cost(t.quote, self.plan.world.buyer, item, self.state.today,
                             allow_actual_freight=t.lower_bound)
            if lc.complete:
                (bound if t.lower_bound else out).append((lc.total, t))
        # an offer whose freight is "at actual" is raised only when nothing complete is left, with the
        # owner asked to confirm the freight (its PO line carries lower_bound)
        pick = out or bound
        # a supplier whose order was blocked twice on these very records is not raised again until its quote or accept changes;
        # the others go on
        return [t for _, t in sorted(pick, key=lambda x: x[0]) if not self._capped(t)]

    def _capped(self, t) -> bool:
        rec = self._raise_fail.get(t.supplier_id)
        return bool(rec and rec[1] >= 2 and rec[0] == self._raise_key(t))

    def _maybe_raise(self, force: bool) -> bool:
        """Raise the approval banner once every asked supplier has answered, been stopped or run
        out of time, and no cheaper quote is still incomplete."""
        from molbhav.negotiate.engine import _cheaper_elsewhere

        with self.lock:
            sent = self._accept_sent()
            if sent is not None:  # one order per need: after an accept went out nothing is raised; a re-quote is told to the owner
                th_a = self.state.threads.get(sent.get("thread_id"))
                rate_a = next((e["body"].get("rate") for e in reversed(self.store.events_since(0))
                               if e["kind"] == "message_out" and e["body"].get("out_id") == sent.get("out_id") and e["body"].get("status") == "sent"), None)
                if th_a is not None and th_a.quote is not None and th_a.quote.rate is not None and rate_a is not None \
                        and abs(float(th_a.quote.rate) - float(rate_a)) > 0.011:
                    self._after_accept_notice(th_a)
                return False
            if self.po_open and self.po_open["po"].status in ("awaiting_approval", "approved"):
                # invariant: one open or approved order per need; a later deal is a keep/switch question, never a 2nd PO
                self._offer_switch()
                return False
            cands = self._candidates()
            if not cands:
                return False
            best = cands[0]
            threads = list(self.state.threads.values())
            owing = [t for t in threads if self._awaiting(t)]
            cheaper = _cheaper_elsewhere(self.state, best, self.svc)
            if cheaper is not None and self._awaiting(cheaper):
                owing.append(cheaper)
            if self.po_raised and not self.inflight:
                owing = []  # a second order after a withdrawal or rejection: do not wait out a silent person again
            if not force and owing:
                return False
            if not force and cheaper is not None and self.inflight:
                return False
            asked = [t for t in threads if t.thread_id in self.last_out]
            late = [t.supplier_id for t in asked if t.thread_id not in self.last_in
                    and t.status not in TERMINAL and not self.thread_blocked(t.thread_id)]
            answered = len(asked) - len(late)
            self.state.po_supplier = best.supplier_id
            return self._raise(best, answered, len(asked), late)

    def _after_accept_notice(self, th) -> None:
        """Once per (supplier, quote): the supplier sent something new after our accept went out. Nothing is raised or sent; the owner is told."""
        q = th.quote
        key = "after_accept:" + th.supplier_id + json.dumps([getattr(q, k, None) for k in ("rate", "qty", "credit_days", "advance_pct", "delivery_date")], default=str)
        if key in self._noticed:
            return
        self._noticed.add(key)
        self.store.emit("notice", th.thread_id, th.supplier_id, "after_accept",
                        {"code": "after_accept", "text": f"{th.supplier_id} sent a new price or terms after our acceptance went out. "
                                                         "The order stands as accepted; nothing new was raised or sent. "
                                                         "If you want to renegotiate, tell the supplier yourself."})
        self.audit("after_accept", {"supplier": th.supplier_id}, "a re-quote after an accept: no second order", "block")

    def _raise_key(self, th) -> str:
        q = th.quote
        acc = self.pending.get(th.thread_id)
        return json.dumps([th.supplier_id, [getattr(q, k, None) for k in ("quote_line_id", "rate", "qty", "credit_days", "advance_pct",
                                                                         "delivery_date", "freight", "freight_amount")] if q else None,
                           getattr(acc, "out_id", None), len(getattr(acc, "claims", None) or []),
                           getattr(self.state.requirement, "qty", None), getattr(self.state.requirement, "need_by", None)], default=str)

    def _raise(self, th, answered: int, asked: int, late: list[str]) -> bool:
        from molbhav.negotiate.run import _finish

        if self._accept_sent() is not None:  # one order per need: after an accept went out, a re-quote opens no second order
            self._after_accept_notice(th)
            return False

        res = RunResult(self.run_id, "live", "full")  # type: ignore[arg-type]
        self.status("waiting_owner", "approval")
        po = _finish(self.state, self.plan.world, self.plan.req, res, "auto-deny", self.store,
                     self.pending, self.dir, self.audit_adapter(), self.state.today, 0,
                     po_n=self.po_raised + 1)
        if po is None:
            self.state.po_supplier = None
            return False
        self.po_raised += 1
        self._checkpoint()  # a replayed raise after a crash must not reuse this po_id
        pre = self._po_problems(po)
        if pre:  # built from records that disagree: never shown; the next raise starts from the current records (twice at most)
            key_ = self._raise_key(th)
            rec = self._raise_fail.get(th.supplier_id)
            self._raise_fail[th.supplier_id] = [key_, (rec[1] if rec and rec[0] == key_ else 0) + 1]
            self.audit("po_invariant_failed", {"po": po.po_id, "problems": pre, "stage": "raise"}, "; ".join(pre), "deny")
            po.status = "rejected"
            self.state.po_supplier = None
            self._blocked_po_sid = po.supplier_id
            self.state.pos = [{**p, "status": "blocked"} if p.get("po_id") == po.po_id else p for p in (self.state.pos or [])]
            self.store.save_state(self.state.to_dict())
            self.store.emit("decision", "", po.supplier_id, po.po_id, {"action": "po_blocked", "po_id": po.po_id,
                                                                        "reason": "; ".join(pre), "problems": pre, "stage": "raise"})
            if ("", "po_unverifiable") not in self.told:
                self.told.add(("", "po_unverifiable"))
                self.notice("po_unverifiable", "The order for the best offer does not match the supplier's own words, so it was not "
                            "offered for approval. Please check the conversation.")
            return True  # handled: the loop goes on (the cap stops a third try on the same records)
        self.po_open = {"po": po, "t0": time.time(), "version": self._po_version(po)}
        rate, landed = self._po_figures(po)
        th_p = next((t for t in self.state.threads.values() if t.supplier_id == po.supplier_id), None)
        acc = self.pending.get(th_p.thread_id) if th_p else None
        replaced = list(self._superseded)
        self._superseded.clear()
        self.store.emit("approval_needed", "", po.supplier_id, po.po_id, {
            "po": asdict(po), "alternatives": self.state.pos[0].get("alternatives", [])
            if self.state.pos else [], "answered": answered, "asked": asked, "late": late,
            "version": self.po_open["version"], "supersedes": replaced,
            "replaces_pending": self.take_replaces.pop(po.supplier_id, None),
            "valid_until": getattr(getattr(th_p, "quote", None), "valid_until", None),
            "valid_until_unknown": bool(getattr(getattr(th_p, "quote", None), "valid_until", None) and not re.fullmatch(
                r"\d{4}-\d{2}-\d{2}", str(th_p.quote.valid_until)[:10])),
            "accept": {"out_id": getattr(acc, "out_id", None), "rate": rate, "landed_per_unit": landed,
                       "qty": (po.lines[0] or {}).get("qty")} if acc is not None else None})
        for old_id in replaced:  # the earlier card says so, whatever the owner has open
            self.store.emit("decision", "", po.supplier_id, old_id,
                            {"action": "po_superseded", "po_id": old_id, "reason": "replaced by a new order", "superseded_by": po.po_id})
        problems = self._po_problems(po)
        if problems:  # built from records that disagree: never offered for approval as it stands
            self.audit("po_invariant_failed", {"po": po.po_id, "problems": problems}, "; ".join(problems), "deny")
        return True

    def _poll_approval(self) -> bool:
        """True when the order is decided (approved, auto-denied or timed out): the session ends.
        A rejection reopens the search and returns False."""
        open_ = self.po_open  # another thread (an owner stop) can clear it at any moment
        if not open_:
            return False
        po = open_["po"]
        if any(self.owner_blocked(t.thread_id) for t in self.state.threads.values()
               if t.supplier_id == po.supplier_id):
            self._apply_approval(po, "reject")  # a stopped supplier is never bought from
            self.po_open = None
            self.state.po_supplier = None
            return False
        if any(t.status == "walked" for t in self.state.threads.values() if t.supplier_id == po.supplier_id):
            self._withdraw_po_for(po.supplier_id, "the supplier withdrew")
            return False
        if self.settings["approve"] == "auto-deny":
            self._apply_approval(po, None)
            return True
        d = self.store.approval(po.po_id)
        if d == "approve" and po.status != "approved" and self._accept_sent() is not None:
            # one accept per need: an approval of another order after one went out sends nothing
            self.audit("po_invariant_failed", {"po": po.po_id, "stale": True}, "an accept was already sent for this need", "deny")
            self.store.emit("notice", "", po.supplier_id, po.po_id, {"code": "approval_voided", "cause": "already_accepted", "po_id": po.po_id,
                            "text": "That approval was not used: an acceptance was already sent for this need, so nothing more was sent."})
            self._supersede_po(po, "an accept was already sent for this need")
            return False
        if d == "approve":
            problems = self._po_problems(po)
            if not problems:  # same figures: the order cites the line they now come from
                th_c = next((t for t in self.state.threads.values() if t.supplier_id == po.supplier_id), None)
                if th_c is not None and th_c.quote is not None and po.lines:
                    po.lines[0]["quote"] = asdict(th_c.quote)
                    self.state.pos = [{**p, "lines": [{**(p["lines"][0] if p.get("lines") else {}), "quote": asdict(th_c.quote)},
                                                      *(p.get("lines") or [])[1:]]} if p.get("po_id") == po.po_id else p
                                      for p in (self.state.pos or [])]
                    self.store.save_state(self.state.to_dict())
            stale = open_.get("version") and open_["version"] != self._po_version(po)
            if problems or stale:  # the approval was for another version of this order: void it, tell the owner, issue a new card
                self.audit("po_invariant_failed", {"po": po.po_id, "problems": problems, "stale": bool(stale)},
                           "approval not applied: " + ("; ".join(problems) or "the order changed after it was shown"), "deny")
                self._void_notice(po, problems, bool(stale))
                self._supersede_po(po, "; ".join(problems) or "the order changed")
                return False
        if d in ("approve", "reject"):
            self._apply_approval(po, d)
            if d == "approve":
                with self.lock:
                    self.state.done = True
                return True
            self.po_open = None
            self.state.po_supplier = None
            self.status("running", "waiting")
            return False
        if time.time() - open_["t0"] > float(self.settings["approval_timeout_s"]):
            self._apply_approval(po, None)
            return True
        return False

    def _release_reserves(self) -> None:
        """FA49: an offer inside the owner's limits was parked (cheaper_elsewhere) because another supplier looked cheaper. When that
        supplier walks, declines, is stopped or is held, nothing cheaper is in play and the reserve must not be forgotten, even
        while an owner question (the walked supplier's last price) is still open. It is raised like any other deal: one purchase
        order waits for the owner, who also sees the walked supplier's last price as a switch (`_offer_switch`)."""
        from molbhav.negotiate.engine import _accept, _cheaper_elsewhere

        with self.lock:
            if self.po_open or self.state.done or self.stop_requested():
                return
            sku = self.state.requirement.sku
            try:
                walk = self.svc.world.limits(sku).walk_away
            except KeyError:
                return
            reserved = [t for t in self.state.threads.values()
                        if t.status == "standby" and "cheaper_elsewhere" in t.last_rules and t.quote is not None
                        and t.landed is not None and t.landed.complete and not t.lower_bound
                        and t.landed.total <= walk and t.thread_id not in self.pending
                        and not self.thread_blocked(t.thread_id)]
            for t in sorted(reserved, key=lambda x: x.landed.total):
                if _cheaper_elsewhere(self.state, t, self.svc) is not None:
                    continue  # something cheaper is still in play: the reserve stays
                self.audit("reserve_released", {"thread": t.thread_id, "landed": round(t.landed.total, 2)},
                           "the reason this offer was held in reserve has ended", "allow")
                self.state, d, outs = _accept(self.state, t, self.svc, "the cheaper supplier is out; this reserved offer is "
                                              f"inside your walk-away ({t.landed.total:,.2f} <= {walk:,.2f})")
                self.store.add_decision(d)
                self.store.emit("decision", d.thread_id, t.supplier_id, "", asdict(d))
                self.deliver(outs)
                return

    _TERMS = ("rate", "rate_unit", "qty", "qty_unit", "gst_included", "gst_rate", "freight", "freight_amount", "loading_amount",
              "advance_pct", "credit_days", "delivery_date", "valid_until")

    def _late_terms_check(self, m) -> None:
        """A message after the round closed is never answered, but a standing order card rests on the supplier's terms: if this
        message changes any of them (or cannot be read to show it does not), the card is voided. Nothing is sent."""
        open_ = self.po_open
        th = self.state.threads.get(m.thread_id)
        if not open_ or th is None or th.quote is None or open_["po"].supplier_id != m.supplier_id \
                or open_["po"].status != "awaiting_approval":
            return
        changed = ""
        try:
            if m.kind != "text":
                changed = "a file or voice note that could not be read"
            else:
                for ln in self.plan.intake.extract(m) or []:
                    for f in self._TERMS:
                        new, old = getattr(ln, f, None), getattr(th.quote, f, None)
                        if new is None or new == old:
                            continue
                        if isinstance(new, (int, float)) and isinstance(old, (int, float)) and abs(float(new) - float(old)) <= 0.011:
                            continue
                        changed = f"{f} {old} -> {new}"
                        break
                    if changed:
                        break
        except Exception as exc:  # noqa: BLE001  # unreadable: the safe side
            changed = f"a message that could not be read ({type(exc).__name__})"
        if changed:
            self._supersede_po(open_["po"], f"the supplier wrote again after the card was raised: {changed}")
            self.store.emit("notice", m.thread_id, m.supplier_id, open_["po"].po_id, {
                "code": "approval_voided", "cause": "terms_changed",
                "text": f"{m.supplier_id} wrote again after the order card was raised and the terms differ ({changed}). The order card was withdrawn; nothing was sent."})

    def _timebox(self, tb: float) -> bool:
        """Stage timebox: the round deadline passed. Every thread still open gets one polite, honest closing line (no figure, no
        reason we do not have). A complete quote inside the walk-away that is still in play is parked, so the same finalise step as
        the normal end of a round picks the best complete one; the order card goes to the owner, who decides. No complete offer:
        the owner is told so and nothing is forced. Returns False when the session has nothing more to do."""
        from types import SimpleNamespace

        from molbhav.ledger import landed_cost

        item = self.plan.world.catalogue[self.state.requirement.sku]
        lim = self.plan.world.limits(self.state.requirement.sku)
        closed = 0
        blocked0 = len(self.state.blocked)
        told_later: list = []
        with self.lock:
            self.timeboxed = True
            for th in list(self.state.threads.values()):
                if th.status in TERMINAL:  # decided already: its status stays, but it is told and answered nothing from here on
                    self.timebox_closed.add(th.thread_id)
                    if th.thread_id in self.last_out and not self.thread_blocked(th.thread_id):
                        told_later.append(th)
                    continue
                if th.thread_id not in self.last_out:
                    continue
                vu = getattr(th.quote, "valid_until", None) if th.quote is not None else None
                expired = bool(vu) and str(vu)[:10] < str(self.state.today)[:10]  # an expired quote is no offer: never parked, so it cannot hide a valid one
                if th.quote is not None and not expired and not th.unread_price and not th.rate_unconfirmed and not th.lower_bound:
                    lc = landed_cost(th.quote, self.plan.world.buyer, item, self.state.today)
                    if lc.complete and lc.total <= lim.walk_away:
                        th.landed, th.status = lc, "standby"
                        self.audit("timebox_parked", {"thread": th.thread_id, "landed": lc.total},
                                   f"landed {lc.total:,.2f} <= walk-away {lim.walk_away:,.2f}: kept as a complete offer", "allow")
                    else:
                        th.status = "handed_to_owner"
                else:
                    th.status = "handed_to_owner"
                self.timebox_closed.add(th.thread_id)
                closed += 1
                ref = SimpleNamespace(thread_id=th.thread_id, msg_id="timebox")
                self._say(ref, f"timebox-{th.thread_id}", TIMEBOX_LINE.get(th.lang, TIMEBOX_LINE["hinglish"]), fixed=True)
            for th in told_later:
                ref = SimpleNamespace(thread_id=th.thread_id, msg_id="timebox")
                self._say(ref, f"timebox-{th.thread_id}", TIMEBOX_LINE.get(th.lang, TIMEBOX_LINE["hinglish"]), fixed=True)
            self._checkpoint()  # a restart past the deadline keeps the round closed and repeats no closing line
            self.store.emit("notice", "", "", "stage_timebox", {
                "code": "stage_timebox", "closed": closed,
                "text": f"The round's time is up: {closed} supplier(s) still open were told politely that the round is closed. "
                        "The best complete offer inside your limits goes to you for approval."})
            self.audit("stage_timebox", {"seconds": tb, "closed": closed}, "round deadline reached", "allow")
        for _ in range(4):  # a best offer whose order is blocked (expired quote, records that disagree) is set aside: the next-best is tried
            if self._settle() or self.po_open:  # noqa: SIM102
                if self.po_open:
                    return True
            sid, self._blocked_po_sid = self._blocked_po_sid, None
            with self.lock:
                bth = next((t for t in self.state.threads.values() if t.supplier_id == sid), None) if sid else None
                if bth is None or self.po_open or not any(t.status == "standby" and t.landed for t in self.state.threads.values()):
                    break
                self._drop_pending(bth.thread_id)
                bth.status, self.state.done, self.state.po_supplier = "handed_to_owner", False, None
                self.audit("timebox_next_best", {"set_aside": bth.thread_id}, "its order was blocked: the next-best offer is tried", "allow")
        if self.po_open:
            return True
        with self.lock:
            tried = [b["thread"] for b in self.state.blocked[blocked0:]]
            th_ = self.state.threads.get(tried[-1]) if tried else None
            if th_ is not None and th_.landed is not None:  # an offer was found, but every acceptance was stopped by the claim check
                self.audit("timebox_unverified", {"thread": th_.thread_id}, "every acceptance attempt was blocked by the claim check", "deny")
                self.store.emit("notice", th_.thread_id, th_.supplier_id, "timebox_unverified", {
                    "code": "timebox_unverified", "supplier_id": th_.supplier_id, "landed_per_unit": float(th_.landed.total),
                    "text": f"An offer was found ({th_.supplier_id}, landed {th_.landed.total:,.2f} per {item.unit}), but our reply could not be "
                            "verified, so nothing was sent. Your call."})
                return False
            self.store.emit("notice", "", "", "timebox_no_offer", {
                "code": "timebox_no_offer",
                "text": "No complete offer inside your limits by the deadline. Nothing was ordered and nothing was forced."})
        return False

    def _settle(self) -> bool:
        """Nothing is running: park what is left, then raise the best deal. True = keep looping."""
        with self.lock:
            if not self._candidates():
                self.state, d, outs = finalize(self.state, self.svc)
                if d is not None:
                    self.store.add_decision(d)
                    self.store.emit("decision", d.thread_id, "", "", asdict(d))
                    self.deliver(outs)
        return self._maybe_raise(force=True)

    def _conclude(self) -> str:
        po = None
        open_ = self.po_open
        if open_:
            po = open_["po"]
            if po.status == "awaiting_approval":
                self._apply_approval(po, None)
        return self._close("done", po)

    def audit_adapter(self):
        def audit(tool, args, digest="", policy="allow", reason="", actor="agent"):
            self.audit(tool, args, digest, policy, reason, actor)
        return audit

    def _write_po_document(self, po, msg=None) -> None:
        """FA19: po.html (print-ready) and po-doc.json beside po.json, built from the ledger in code."""
        try:
            from molbhav.agent import podoc

            w = self.plan.world
            req = self.state.requirement
            doc = podoc.build_doc(asdict(po), w.buyer, asdict(w.suppliers[po.supplier_id]), w.catalogue,
                                  agreed_on=datetime.now(UTC).date().isoformat(), today=self.state.today,
                                  message_ids=[msg.out_id] if msg is not None else [], site=req.site,
                                  need_by=req.need_by)
            (self.dir / "po-doc.json").write_text(json.dumps(doc, indent=2, ensure_ascii=False))
            (self.dir / "po.html").write_text(podoc.render_html(doc))
            self.store.emit("po_document", "", po.supplier_id, po.po_id,
                            {"html": "po.html", "json": "po-doc.json", "total": doc["total"],
                             "total_words": doc["total_words"]})
        except Exception as exc:  # noqa: BLE001  (a document is never worth failing an approved order)
            self.audit("po_document_error", {"po": po.po_id}, f"{type(exc).__name__}: {exc}"[:200], "deny")

    def _record_history(self, po) -> None:
        try:
            from molbhav.agent import history

            history.record_run(self.run_id, self.state, po, rounds=list(self.rounds.values()))
            self._recorded = True
        except (OSError, sqlite3.Error):  # history is a convenience: never fail the run
            self.audit("history_error", {}, "could not write the owner's history", "deny")

    _recorded = False

    def _apply_approval(self, po, decision) -> None:
        """Approve releases the held acceptance, finalises the PO and writes the owner's history
        at once. Reject sends the supplier nothing and leaves the thread open."""
        th = next((t for t in self.state.threads.values() if t.supplier_id == po.supplier_id), None)
        msg = self.pending.get(th.thread_id if th else "")
        with self.lock:
            if decision == "approve" and th is not None and self.owner_blocked(th.thread_id) and po.status != "approved":
                if msg is not None:  # the owner stopped this supplier: Approve sends nothing there
                    self.store.add_outbound(msg, "withdrawn", _now())
                    self._drop_pending(msg.thread_id)
                self.store.emit("notice", th.thread_id, po.supplier_id, po.po_id, {
                    "code": "approval_voided", "cause": "thread_stopped",
                    "text": "That approval was not used: you stopped this supplier's thread. Nothing was sent."})
                po.status = "rejected"
                self.state.po_supplier = None
                if self.po_open and self.po_open["po"].po_id == po.po_id:
                    self.po_open = None
                return
            if decision == "approve" and msg is not None and po.status != "approved" and self.upstream.guard_down() \
                    and not self._real_guard_verdict(msg):
                new = self._redraft_template_only(msg, th, po)
                if new is None:  # could not be worded safely: nothing is sent, the owner is told
                    self.store.add_outbound(msg, "withdrawn", _now())
                    self._drop_pending(msg.thread_id)
                    self.store.emit("notice", "", po.supplier_id, po.po_id, {
                        "code": "approval_voided", "cause": "no_accept",
                        "text": "That approval was not used: the safety check is down and the acceptance could not be re-worded safely. Nothing was sent."})
                    po.status = "rejected"
                    self.state.po_supplier = None
                    return
                msg = new
            if decision == "approve":
                already = po.status == "approved"  # FA28: approving twice (a restart, a double click) sends nothing twice
                po.status = "approved"
                self.state.pos = [{**p, "status": "approved"} if p.get("po_id") == po.po_id else p for p in (self.state.pos or [])]
                self.store.save_state(self.state.to_dict())  # a restart sees this order as decided, never as waiting again
                if not already:
                    self.audit("approve_po", {"po": po.po_id}, "approved by the owner", actor="human")
                if msg and not already and self.store.outbound_status(msg.out_id) != "sent":
                    msg.sent, msg.approved_by = True, "human"
                    self.sent_total += 1
                    self.store.add_outbound(msg, "sent", _now())
                    rate_s, landed_s = self._po_figures(po)
                    self.store.emit("message_out", msg.thread_id, msg.supplier_id, msg.out_id,
                                    {**asdict(msg), "status": "sent", "po_id": po.po_id, "rate": rate_s,
                                     "qty": (po.lines[0] or {}).get("qty"), "landed_per_unit": landed_s})
                    self.status(messages=self.sent_total)
                for tid, other in list(self.pending.items()):  # holds on the threads not chosen
                    if other is not msg:
                        self.store.add_outbound(other, "withdrawn", _now())
                        self._drop_pending(tid)
                (self.dir / "po.json").write_text(json.dumps(asdict(po), indent=2, ensure_ascii=False))
                self._write_po_document(po, msg)
                self._record_history(po)
            elif decision:
                po.status = "rejected"
                self.audit("approve_po", {"po": po.po_id}, "rejected by the owner", "deny",
                           actor="human")
                if msg:  # the held acceptance is withdrawn; the supplier is told nothing
                    self.store.add_outbound(msg, "withdrawn", _now())
                    self._drop_pending(msg.thread_id)
                if th:
                    th.status = "quoted"
                    self.state.po_supplier = None
            self.store.emit("decision", th.thread_id if th else "", po.supplier_id, po.po_id,
                            {"action": f"po_{po.status}", "reason": "owner decision"
                             if decision else "not decided"})

    def _block_counts(self) -> dict:
        n = {"wording_numbers": 0, "claim_check_or_guard": 0, "unusable": 0}
        for b in self.state.blocked:
            f = (b.get("failures") or [""])[0]
            n["wording_numbers" if "digit or number word" in f else
              "unusable" if "unusable" in f else "claim_check_or_guard"] += 1
        return n

    def _owner_summary(self, po) -> dict | None:
        """FA20: five lines for the owner in their language; every number is a computed fact (checked)."""
        try:
            from molbhav.agent import summary as sm
            from molbhav.intake.lang import detect
            from molbhav.negotiate.engine import _qty_iu

            w, st = self.plan.world, self.state
            item = w.catalogue[st.requirement.sku]
            lang = self.settings.get("owner_lang")
            if not lang:
                d = detect(str(self.request.get("text") or ""))
                lang = d if d in sm.LANGS else "en"  # never a supplier's language or the buyer's file default
            rules: dict[str, list] = {}
            for e in self.store.events_since(0):
                if e["kind"] == "decision" and e["thread_id"] and e["body"].get("action") in ("hold", "decline", "ask"):
                    rules[e["thread_id"]] = list(e["body"].get("rules") or [])
            held = [{"supplier": t.supplier_id,
                     "rules": ["owner_stop"] if t.status == "stopped_by_owner" else rules.get(t.thread_id, [])}
                    for t in st.threads.values()
                    if t.status in ("held", "handed_to_owner", "declined", "stopped_by_owner", "walked")]
            open_q = self.store.db.execute("select count(*) from owner_questions where answer is null or answer=''").fetchone()[0]
            facts = sm.facts_from(st, w, po, set(self.last_in), set(self.last_out), held, int(open_q),
                                  _qty_iu(st, item), w.limits(st.requirement.sku).target,
                                  w.limits(st.requirement.sku).walk_away)
            lines = sm.render(facts, lang, whole=bool(self.settings.get("whole_rupees", True)))
            bad = sm.numbers_ok(lines, facts) or sm.statements_ok(lines, facts)
            if bad:
                self.audit("summary_blocked", {"numbers": bad}, "a number in the summary is not a fact", "deny")
                return None
            return {"lang": lang, "lines": lines, "facts": facts}
        except Exception as exc:  # noqa: BLE001  (the summary is never worth failing a close)
            self.audit("summary_error", {}, f"{type(exc).__name__}: {exc}"[:200], "deny")
            return None

    def _cascade_counts(self) -> dict:
        """cascade_turns / cascade_gemma / cascade_error from this run's audit log (a fallback to the frontier model
        because the cascade itself failed is counted here, in the audit and as a console event)."""
        try:
            rows = [json.loads(r["body"]) for r in self.store.rows("audit")]
        except Exception:  # noqa: BLE001
            rows = []
        return cascade_counts(rows)

    def _close(self, status: str, po=None) -> str:
        with self.lock:
            self.store.save_state(self.state.to_dict())
            owner_summary = self._owner_summary(po)
            if owner_summary:
                self.store.emit("session_summary", "", "", "", owner_summary)
            summary = {"owner_summary": owner_summary, "run_id": self.run_id, "status": status, "turns": self.turns,
                       "messages": self.sent_total, "limit_fired": self.limit_fired,
                       "deal": bool(po and po.status in ("approved", "awaiting_approval")),
                       "po": asdict(po) if po else None,
                       "timings": timing.summarize(self.turn_timings),
                       "blocks": self._block_counts(),
                       **limits_data(self.settings, self.t0),
                       **self._cascade_counts(),
                       "wall_s": round(time.time() - self.t0, 2)}
            (self.dir / "summary.json").write_text(json.dumps(summary, indent=2,
                                                              ensure_ascii=False))
            self.store.export_audit_jsonl(self.dir / "audit.jsonl")
            self.status(status if status != "done" else "done", "closed", error="")
            if not self._recorded:
                self._record_history(po)
        self.pool.shutdown(wait=False)
        self.aux.shutdown(wait=False)
        self.store.close()
        return status
