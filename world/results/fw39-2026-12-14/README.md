# FW39 limits and bluff fuzz, 2000 seeds

`nice -n 10 uv run python -m molbhav.sim.money_fuzz_limits --seeds 2000 --out world/results/fw39-2026-12-14` (92 s, stub engine, no LLM/SIE).
Head SHA and "dirty agent paths" are in report.json (the tree had uncommitted agent edits).
Result: 1 of 2000 seeds fails, all other seeds hold L1-L5 and I1-I4. Coverage: 4084 limit changes, 1950 order cards, 355 accepts sent, 695 withdrawn orders, 554 competing-price claims checked, 20353 outgoing messages scanned for the limits.
Limits are odd on purpose (64211 / 70217 and odd changes), so no offer coincides with a limit by construction (same trick as agent/live/fuzz.py).

Failure (seed 425, crash, in agent code): `S01 quotes 53500; S10 re-quotes 52250 (credit 30, delivery 19 Dec); owner moves need-by to 17 Dec; S01 re-quotes 54500 (delivery 17 Dec); S10 threatens to walk away` -> `_walked` -> `_release_reserves` -> `deliver(outs)` with a None in `outs` -> `'NoneType' object has no attribute 'thread_id'` (session.py `deliver` line `self.thread_blocked(o.thread_id)`).
