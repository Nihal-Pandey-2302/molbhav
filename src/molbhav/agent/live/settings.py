"""Live-session settings. Each limit is a rule with an id; when one fires, the thread (or the run)
stops and the audit log and an `events` row of kind `limit` say which. The defaults reproduce the
measured behaviour: 3 counters per supplier and 40 turns per run, nothing else."""

from __future__ import annotations

DEFAULTS: dict = {
    "max_rounds": 3,            # rule max_rounds: counters per supplier before accept/decline
    "max_messages_thread": 8,     # rule max_messages_thread: messages we send in one thread
    "max_messages_run": 30,       # rule max_messages_run: messages we send in the run
    "max_turns_run": 40,          # rule max_turns_run: supplier replies handled in the run (MAX_TURNS)
    "turn_s": 20,                 # rule turn_time: seconds one turn may take (flagged, not killed)
    "run_s": 900,                 # rule run_time: seconds the whole run may take
    "quote_valid_days": 7,        # a quote with no validity date counts as valid for this many days
    "candidate_ask": True,        # an unsure item match is asked with the closest catalogue items named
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
    "human_step": True,           # FA30: a counter is rounded down to a human step (Rs 100 a tonne, 25 paise a kg ...)
    "defer_accept": True,         # pick the purchase order after every thread had its say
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
