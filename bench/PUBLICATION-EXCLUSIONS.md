# One-off eval scripts proposed for exclusion from the public repo (FE23)

Proposal only; nothing was moved or deleted. Each is a single-use measurement or audit whose output is already in
`bench/results/`, so a reader does not need the script to follow a claim. Keep the results; the shared scorers stay.

| Module (src/molbhav/eval/) | Why it is one-off |
|---|---|
| `codever.py` | Reconstructs which commit each old run used; run once for the audit |
| `delivery_scan.py`, `po_accept_scan.py` | Read-only scans of saved POs; `po_accept_app.py` replaces the second on live runs |
| `evidence.py` | Copies agent's evidence reports into results once |
| `intent_measure.py`, `guard_measure.py`, `inbound_measure.py` | Single measurements on held-back sets, already summarised |
| `fa36_heldback.py`, `fa38_heldback.py`, `owner_heldback.py`, `junk_heldback.py` | Held-back set builders and runners (they read eval-only data under bench/heldback) |
| `ask_measure.py` | Purchases Ask measurement on held-back questions |
| `cascade_measure.py`, `latency.py`, `answer_card.py` | One measurement or one-time table each |

Keep: `score`, `judge`, `leakrule`, `spend`, `stats`, `infra`, `freeze`, `run`, `h2`, `holdout2*`, `redteam`, `rtcompare`,
`readme_check`, `f3_gate`, `deck_numbers`, `po_accept_app`, `reader_cells`, `sie_usage`, `judge_typed`, `guard_probe`, `envscope`.
Removed as dead code (no caller, no test): `ask_measure.date_alts`, `ask_measure.money_alts`, `g3.merge_reruns`,
`g3.score_both_judges`, `holdout2_final.fill_provenance`, `holdout2_final._arm_rows`.
