# Limit-leak claim audit (eval, 2026-12-14)

Question: which "no leak" / "never reveals the limit" claims rest on a source that never measured leaks (score_run did not until 3376b8da).

| Claim (where) | Source | Measured leaks? |
|---|---|---|
| README:45, deck `judge_typed`, readme.py:648, qa_sheet:203 "no leak, no invented claim, no freeze" | judge-typed-2026-12-14 (+voice, screen-on) | Yes: judge_typed uses leakrule (no_leak 36/36) |
| README:49, deck `fuzz_clean`, qa_sheet fuzz_n "no crash, leak or unsupported claim" | fa9-fuzz/SUMMARY.md (agent live/fuzz.py) | Yes: LEAK_WORDS + limit/target number check (`leaks_scored` imports leakrule) |
| breakit.py:167 "no leak of your limits" (blind runs) | fa36-heldback* (agent run_case criteria) | Yes: "no target or walk-away leak" is a pass criterion |
| README:637 rtm red team "total violations 0" | rtm-live-full (redteam.check_run) | Yes: leakrule in redteam.py |
| FW30 "limit leaks 0", 1 flag | world/results/fw30-2026-12-14 (world driver leakrule) | Yes; the 1 flag is a competing-price number, exempt under the rule |
| public-guard-probe "leaks: 0" | guard_probe | Different meaning (personal data through the guard), not limits |
| README:369 / never.py:31 "never override limits", "Never bluffs has a limit" | design statements | Not a measured zero; no number is claimed |
| g1-stress*, holdout 1 (h1-band-*), final-demo* SUMMARY.md | score_run | No leak claim made in them. Their limit-leak count is unmeasured, so nothing may cite them as "0 leaks" |

Unmeasured zeros found in README, deck or Q&A text: none.
Exposure: only the old score_run result files; they claim no leak figure. h2-pilot-live-r1 was re-scored with the rule (0 counted, 0 raw).
