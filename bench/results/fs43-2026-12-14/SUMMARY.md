# FS43: tails of gliner2 (p95 10.7 s) and docling (p95 14.8 s)

Source: world's pinned slot-8 usage logs, 4 arms, 20 sessions; `uv run python -m molbhav.sie.tails` -> `results.json` (all numbers below). Serverless calls, uncached.
A call's concurrency = other Serverless calls of the same model in flight at the same time (across sessions).

| | n | p50 / p95 | alone | 1-2 others | 3+ others | after >120 s idle | slowest decile with 3+ others |
|---|---|---|---|---|---|---|---|
| gliner2 | 64 | 2.1 / 10.7 s | 1.1 / 8.5 s (n=17) | 1.7 / 8.0 s (n=25) | **4.5 / 14.0 s** (n=22) | no such calls | 5 of 6 |
| docling | 28 | 2.7 / 14.8 s | 2.7 / 4.2 s (n=5) | 2.3 / 11.3 s (n=10) | **6.3 / 17.0 s** (n=13) | **1.8 / 3.0 s** (n=3) | 3 of 3 |

**Cause: queueing under concurrency, not cold start and not input size.**
- Calls that came after more than 120 s of idle (docling, the only model with any) were fast (p50 1.8 s): no cold-start cost to warm away.
- Latency rises with the number of same-model calls in flight: gliner2 p50 1.1 -> 4.5 s, docling 2.7 -> 6.3 s from alone to 3+ others. The slowest 10% are almost all in the 3+ group (8 of 9).
- Input kind: docling PDF reads p95 4.7 s (n=6) and photo/image reads p95 4.9 s (n=6) are fine; the slow docling calls are the 16 `evidence` calls (layout fetch for span evidence, p50 6.3 / p95 17 s). Those are the live mode's **background prefetch** (`read._prefetch_evidence`), not on a turn's path.
- gliner2 has no input-size field in the log; it is the rules reader's NER second opinion, and it is skipped when Gemma answers and the cascade trusts it ("rules_reader: skipped").

**Hedge or warm-up?** Neither helps, by the numbers. A warm-up ping removes a cold start that is not in the data. A hedge (a second identical request after N s) adds a call to the very queue
that is slow, so under 5 sessions at once it makes the tail worse and costs credits. I did not test them for that reason (no read route touched, no spend).

**What would help** (if the tail matters on the day): leave docling `evidence` off the critical path (it is) and rely on the 3 s Serverless deadline plus the cascade's hedge for text turns; gliner2 only runs when the rules find no rate,
so its tail only touches the turns that were already doubtful. Reducing concurrency needs fewer simultaneous judges than sessions, which is not ours to decide.

Limits: 20 simulated sessions, at most 5 at once; whether Serverless scales out under the real 5-judge burst is not shown here (the slow calls cluster in the same seconds across sessions, e.g. 10:02:12-16).
