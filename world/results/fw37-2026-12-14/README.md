# FW37 money fuzz, 2000 seeds

Command: `nice -n 10 uv run python -m molbhav.sim.money_fuzz --seeds 2000 --out world/results/fw37-2026-12-14` (exit 0, 53 s, stub engine, no LLM, no SIE).
Result: `report.json` (head SHA, whether session.py had uncommitted edits, coverage, failures). 0 of 2000 seeds violate I1-I6.

Coverage of the run (from the report): 502 order cards raised, 57 accepts sent, 49 blocked orders, 124 superseded, 42 withdrawn, 18 stale approvals voided, 2056 crash/restores.
Sensitivity: `tests/sim/test_money_fuzz_gate.py` removes the stale-approval guard and requires some seed in 0..399 to fail.

Reachable only after an accept has gone out (the loop has ended by then), found by an earlier generator that kept sending steps after the approval:
- I3b: owner cancel / stop / a retraction after the approval overwrites the SENT accept's stored row with `withdrawn` (`_drop_pending` -> `add_outbound(..., "withdrawn")`, `insert or replace`).
- I4: `two_lines 55250/53500, quote credit 30, quote credit 0, tick, approve, crash+restore, approve` sends a second accept (repro: seed 862 steps in `repro-I4.txt`).
