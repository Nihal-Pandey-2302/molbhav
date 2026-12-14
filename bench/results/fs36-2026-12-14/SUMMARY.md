# FS36: five sessions on the final routes (from world's pinned slot-8 usage logs)

Source: `world/cache/fw30/{final-r2,final-r3,gskip-r1,gskip-r2}/live/*/sie_usage.jsonl` (pinned 68bb2d2, engine real, cascade on), 20 sessions, run by `uv run python -m molbhav.sie.final_routes` -> `results.json` (every figure below is from that file). No new load was run.

## Per-call latency (s), uncached calls

| call | model | route | n | p50 | p90 | p95 | max | credits |
|---|---|---|---|---|---|---|---|---|
| extract | google/gemma-4-31B-it:h100-96k-hires-out8k | serverless | 167 | 3.443 | 3.929 | 4.074 | 7.972 | 7454 |
| extract | docling | serverless | 28 | 2.682 | 14.421 | 14.768 | 16.999 | 2580 |
| extract | openai/whisper-large-v3-turbo | serverless | 16 | 10.705 | 19.312 | 19.87 | 19.87 | 2090 |
| intent | google/gemma-4-31B-it:h100-96k-hires-out8k | serverless | 168 | 1.021 | 1.268 | 1.8 | 6.179 | 1650 |
| guard | google/gemma-4-31B-it:h100-96k-hires-out8k | serverless | 106 | 0.929 | 1.035 | 1.07 | 1.361 | 1224 |
| extract | fastino/gliner2-large-v1 | serverless | 64 | 2.087 | 8.458 | 10.725 | 14.787 | 193 |
| score | BAAI/bge-reranker-v2-m3 | serverless | 78 | 0.343 | 0.969 | 3.803 | 4.634 | 82 |
| encode | BAAI/bge-m3 | serverless | 78 | 1.236 | 5.19 | 5.396 | 7.293 | 78 |
| lang-check | google/gemma-4-31B-it:h100-96k-hires-out8k | serverless | 13 | 0.915 | 0.964 | 0.99 | 0.99 | 58 |
| extract | knowledgator/gliclass-multilang-ultra | local | 5 | 7.284 | 7.531 | 7.531 | 7.531 | 0 |
| extract-cascade (whole turn, not a model call) | Gemma answered | n/a | 129 | 5.807 | 15.719 | 18.287 | 21.692 | 0 |
| extract-cascade (whole turn, not a model call) | frontier answered | n/a | 38 | 8.131 | 16.424 | 18.04 | 19.958 | 0 |

Total: 20 sessions, 15409 credits = $0.1541 (Serverless only; the frontier's Anthropic spend is separate), **770 credits per session** ($0.0077).

## What the numbers say
- **Local container wait:** in live mode almost nothing runs locally: only `gliclass-multilang-ultra` (5 calls, lock wait p90 6.2 s, call p50 7.3 s). That is the one local call a judge could feel; everything else is on Serverless.
- **Serverless p95:** Gemma extract 4.1 s, intent 1.8 s, guard 1.1 s, rerank 3.8 s (p90 1.0), bge-m3 5.4 s, gliner2 10.7 s, docling 14.8 s, whisper 19.9 s (p50 10.7). The slow tail is docling (PDF) and whisper (voice); text turns are not affected.
- **429/503:** none seen. The usage log has no HTTP-status field, so this means no `gemma_error`, `Unavailable` or 429/503 text in any worker log, audit line or cascade `fallback` reason in the 20 sessions (searched). Not a stress test: the load was 20 sessions over several runs, at most 5 at once.
- **Cascade escalations** (`fallback` reasons, not errors): rate_disagrees 37, ungrounded 22, no_lines 18, hedge:gemma_slow 16, missing_rate 7 (+6 combined).

## Credit projection for the final day
Per session 770 credits (this mix: text turns, a few voice/photo/PDF uploads). Five judges x S sessions each:

| sessions per judge | sessions | credits | USD |
|---|---|---|---|
| 2 | 10 | 7,705 | $0.08 |
| 4 | 20 | 15,410 | $0.15 |
| 8 | 40 | 30,820 | $0.31 |

Balance on the key now: **$12.08** (preflight `balance_usd`). Even 8 sessions per judge uses about $0.31; the stop at `SIE_STOP_USD=10` would not be reached. Uploads dominate cost per call (whisper ~130 credits, docling ~92 per call here), so a day of mostly voice and PDF uploads costs more per session than this mix.

Caveat: the credits are `credits_debited` as logged per call; sessions here were simulated judges, not people, so uploads per session may differ on the day.
