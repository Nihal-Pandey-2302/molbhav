"""Live-session settings. Each limit is a rule with an id; when one fires, the thread (or the run)
stops and the audit log and an `events` row of kind `limit` say which. The defaults reproduce the
measured behaviour: 3 counters per supplier and 40 turns per run, nothing else."""

from __future__ import annotations

DEFAULTS: dict = {
    "max_rounds": 3,            # rule max_rounds: counters per supplier before accept/decline
    "max_messages_thread": 8,     # rule max_messages_thread: messages we send in one thread
    "max_messages_run": 30,       # rule max_messages_run: messages we send in the run
    "max_messages_hour": 40,      # rule max_messages_hour: messages we send in any rolling hour (a burst cannot flood suppliers)
    "max_turns_run": 40,          # rule max_turns_run: supplier replies handled in the run (MAX_TURNS)
    "turn_s": 20,                 # rule turn_time: seconds one turn may take (flagged, not killed)
    "run_s": 900,                 # rule run_time: seconds the whole run may take
    "quote_valid_days": 7,        # a quote with no validity date counts as valid for this many days
    "candidate_ask": True,        # an unsure item match is asked with the closest catalogue items named
    "voice_readback": True,       # FA50: a rate heard in a voice note is read back and counts only once the supplier confirms it
    "rate_range": True,           # FA50: any source's rate far outside the item's history (median +-40%) is asked, not used
    "price_band": False,          # FS11 fair-price check before negotiating (live default after eval measures it)
    "cascade": True,              # F3: Gemma on SIE reads text/PDF fields first; the frontier model only when doubted
    "fill_missing": True,         # restore unit/freight/GST the frontier dropped, from sie's rules reader
    "drop_unmatched_lines": True,  # a line naming another item, with no catalogue match, is no quote
    "supplier_memory": "show",    # off | show (profiles and reasons as events) | use (also shifts the opening counter)
    "memory_search": False,       # also fetch similar past deals through sie's memory index (bge-m3 + reranker)
    "basket": False,              # a request with `items` runs one child session per item (agent.live.basket)
    "speculative_wording": True,  # fetch greeting/closing ahead of the turn (off the critical path)
    "whole_rupees": True,         # our offers are whole rupees; no paise in any message
    "combined_read": False,       # FS23: one Gemma call answers intent and fields (off until eval checks intent held-back)
    "guard_skip": False,          # FS23: skip the model guard on our own composed messages when the rules find nothing
    "safe_uploads": True,         # FS37: a supplier's file is checked before it is read (type, size, pages, injection ...)
    "human_step": True,           # FA30: a counter is rounded down to a human step (Rs 100 a tonne, 25 paise a kg ...)
    "defer_accept": True,         # pick the purchase order after every thread had its say
    "stage_timebox_s": 0,         # stage timebox: 0 = off. >0: that many seconds after the start the round closes with the best complete offer
    "stage_quiet_s": 45,          # with the timebox on: a supplier silent this long no longer holds the order back
    "answer_wait_s": 120,         # how long approval waits for a supplier who owes us an answer
    "approve": "ask",             # ask: the owner approves in the console; auto-deny: never
    "approval_timeout_s": 900,
    "engine": "real",             # real: SIE + frontier model; stub: in-memory stand-ins (tests)
    "llm": "auto",                # anthropic | claude-cli | auto (API if a key exists)
    "model": None,
    "effort": "low",              # frontier thinking effort in live turns (extraction, wording)
    "inbound_screen": False,      # SIE screens every incoming message (off until eval has numbers)
    "cast": None,                 # a demo cast name (world/cast): per-supplier behaviour overrides
    "sie_local": False,           # True: heavy reads stay on the local container
    "use_history": True,          # past purchases feed the history rules and the reference price
    "sim": "haiku",               # simulated suppliers: haiku (API), cli (claude -p), scripted (free)
    "sim_mix": 0.25,              # share of simulated replies that are voice/photo/PDF
}


def merge(user: dict | None) -> dict:
    out = dict(DEFAULTS)
    out.update({k: v for k, v in (user or {}).items() if k in DEFAULTS})
    return out


# FA37: the session's limits as plain data, for the console's Settings page and summary.json. One row per limit; the same
# ids the audit log and the `limit` events use. `on_hit` says what happens, in words a judge can read.
_LIMITS: list[tuple[str, str, str, str, str]] = [
    ("max_rounds", "Counter-offers per supplier", "counters", "per supplier",
     "After this many counters the agent accepts an offer inside your limits or declines; every offer is checked against your walk-away."),
    ("max_messages_thread", "Messages we send to one supplier", "messages", "per supplier",
     "Sending to that supplier stops and the owner sees which limit fired; other suppliers carry on."),
    ("max_messages_run", "Messages we send in the whole session", "messages", "per session",
     "No more messages are sent; the owner sees which limit fired."),
    ("max_messages_hour", "Messages we send in any one hour", "messages", "per rolling hour",
     "The message is not sent and the owner sees the limit fire; sending resumes when the hour has room."),
    ("max_turns_run", "Supplier replies handled", "replies", "per session",
     "The session ends and whatever deal is open goes to the owner."),
    ("turn_s", "Time one reply may take", "seconds", "per reply",
     "The slow turn is flagged for the owner; it is not killed."),
    ("run_s", "Hard stop: how long the session may run", "seconds", "per session",
     "The session stops at the hard-stop time; an open deal goes to the owner and nothing more is sent."),
    ("approval_timeout_s", "How long an order waits for the owner's approval", "seconds", "per order",
     "The order lapses unapproved: nothing is bought and nothing is sent to the supplier."),
]


def limits_data(settings: dict | None = None, started_at: float | None = None, stage_anchor: float | None = None) -> dict:
    """{"limits": [{id, label, value, unit, scope, on_hit, editable}], "hard_stop_at": ISO time or None}.
    `started_at` is the session's start (epoch seconds); the hard stop is that plus run_s. There are no quiet hours."""
    from datetime import UTC, datetime

    s = merge(settings)
    editable = {"max_rounds", "max_messages_thread", "max_messages_run", "turn_s", "run_s"}  # LiveSession.OWNER_SETTINGS
    rows = [{"id": i, "label": lab, "value": s.get(i), "unit": unit, "scope": scope, "on_hit": hit,
             "editable": i in editable} for i, lab, unit, scope, hit in _LIMITS]
    stop = None
    if started_at is not None and s.get("run_s"):
        stop = datetime.fromtimestamp(started_at + float(s["run_s"]), UTC).isoformat(timespec="seconds")
    out = {"limits": rows, "hard_stop_at": stop, "quiet_hours": None}
    tb = float(s.get("stage_timebox_s") or 0)
    if tb > 0:  # stage timebox: the round closes `tb` after the first supplier reply (`stage_anchor`); with no reply, at start + 2 x tb
        out["stage_closes_at"] = (datetime.fromtimestamp(stage_anchor + tb, UTC).isoformat(timespec="seconds")
                                  if stage_anchor is not None else None)
        out["stage_latest_at"] = (datetime.fromtimestamp(started_at + 2 * tb, UTC).isoformat(timespec="seconds")
                                  if started_at is not None else None)
    return out
