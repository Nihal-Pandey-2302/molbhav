# Slot 7 dev read-cache refill: outcome (eval, 2026-12-14)

- Dev roots (world/scenarios, bench/heldback, bench/dryrun), live route: `cache_audit --mode live` says "VERSION OK read cache complete for world/scenarios, bench/heldback, bench/dryrun, filled by the current reader auto-002547865781", 0 missing (audit-live.txt, run on f485ffb).
- Total live-mode "strict-mode keys missing 94" in that file are all hold-out inputs (bench/holdout, bench/holdout2), which are not dev roots and are not filled here: hold-out 1 is finished, holdout2 gets its own fresh-directory fill after freeze 2 (RUN-PLAN step 0). Local-route keys (333) are deliberately not filled for dev (coord decision 09:36).
- First fills (fill.log, fill2.log) were no-ops under the audit's plain key because live mode writes route-variant keys (ocr-serverless, pdf-page-ocr); fill3.log made no new files. The dev reads that exist were written by those earlier live fills.
