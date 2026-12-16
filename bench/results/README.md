# bench/results: which folder backs which claim

Every figure in the top-level README and the finals deck is read from a file in this tree that a script wrote.
This page maps claims to folders. It holds no numbers itself. Folders not listed here are working runs
(tuning runs `tune*`, per-negotiation runs `fa25*`, latency probes, pilots, `h2-pilot-*`, dry runs); nothing public cites them.

## README claims

| Claim | Folder | Written by |
|---|---|---|
| Reply intent read by Gemma on SIE Serverless | `intent-heldback-2026-12-13/` | `molbhav eval intent-measure` |
| Guard on outgoing messages | `guard-heldback-2026-12-14/` | `molbhav eval guard-measure` |
| Odd things a judge might type or say (typed, voice) | `judge-typed-2026-12-14/`, `judge-typed-voice-2026-12-14/` | `molbhav eval judge-typed` |
| Purchases Ask over past orders | `ask-last-2026-12-14/` | `molbhav eval ask-measure` |
| Item matching among near-identical items | `wide-match-2026-12-13-before/`, `wide-match-2026-12-13-after3/` | `molbhav.match` benchmark |
| Reading quotes: SIE first, frontier only when needed | `cascade-eval-final-2026-12-14/` | `molbhav eval cascade-measure` |
| Fuzz set: malformed, hostile, injection inputs | `fa9-fuzz/` | agent's `molbhav.agent.live.fuzz` |
| Use of SIE, hooked up to something real | `sie-live-2026-12-05/`, `sie-usage/`, `sie-ablation-2026-12-14/`, `sie-note-2026-12-14/`, `sie-smoke-2026-12-01/` | `molbhav eval sie-usage`, sie's ablation |
| Demo runs (formats, languages, rules, asks, manipulation) | `final-demo1/` to `final-demo5/` | demo rehearsal |
| README hero and step-4 screenshots (demo 1, Hinglish TMT counter, one full-config run, deal reached) | `g4-demo1/` | `molbhav.negotiate.run` (run id `g4-demo1`) |
| Red team full against baseline | `rt-live-compare/`, `rt-multi-compare/` | `molbhav eval rtcompare` |
| Stress and regression runs (g1, g3, g16) | `g1-stress-full/`, `g1-stress2-full/`, `g16-stress-full/`, `g1r-*/`, `g3-*/` | `molbhav eval run`, `molbhav eval g3` |
| Judge audit against the world files | `judge-audit-2026-12-14/` | `molbhav eval audit-judge` |
| Runs hurt by infrastructure | `infra-scan/` | `molbhav eval infra-scan` |
| Public guard probe from outside | `public-guard-probe-2026-12-14/` | `molbhav eval guard-probe` |
| Early intake, match and speech checks | `intake-2026-12-02/`, `match-2026-12-02/`, `speech-check-2026-12-02/`, `extraction/` | `molbhav eval extraction` and sie's runners |

## Finals deck numbers

`finals/deck.json` holds the deck's numbers, `finals/deck.sources.json` the file behind each one, and
`finals/deck.pending.json` the numbers still waiting on a run. Written by `molbhav eval deck-numbers`.
Load figures (sessions, turn p50, p95) come from `world/results/fw30-2026-12-14/SUMMARY.md`.

## Gates and checks

| Check | Folder |
|---|---|
| F3 and freeze 2 gate report | `f3-gate-*/` |
| Every README figure traced to a file | `readme-check/` |
| Spend and SIE usage | `bench/spend.jsonl`, `bench/sie_usage.jsonl` |
| Limit-leak rule and which claims measured it | `leak-rule-2026-12-14/` |
| Hold-out 2 plan and post-freeze schedule | `../holdout2/RUN-PLAN.md`, `post-freeze-plan.md` |
| Hold-out 2 results (after the post-freeze arms) | `holdout2-final-*/` |
