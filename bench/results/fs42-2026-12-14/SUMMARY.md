# FS42: "5 intent fallbacks to local gliclass" (FS36)

**The premise was wrong: there were no intent fallbacks.** Source: world's pinned slot-8 usage logs (20 sessions,
`world/cache/fw30/*/live/*/sie_usage.jsonl`), re-read for this note.

| | count |
|---|---|
| intent calls (Gemma on Serverless) | 168 |
| intent calls with a `fallback` reason (3 s timeout or Serverless error) | **0** |
| local gliclass calls | 5, all in `final-r2`, all within 09:58:52-09:58:55 |

The 5 gliclass rows carry `labels: ["quote", "counter"]`: that is `warm._probe`, the warm-up `keep_warm()` runs when a live session starts. Five sessions started
within 3 s; the first probe loaded the model (`load: true`, model 5.6 s) and the other four queued on the container's lock (`lock_wait_s` 6.1-6.2 s, then 0.5-1.4 s of model time).
So the 6.2 s wait is real but it is a **background warm-up at session start**, not a judge's turn: in live mode intent and guard run on Serverless Gemma (p95 1.8 s and
1.1 s, FS36), and nothing in a text turn calls local gliclass.

## Change (`sie/warm.py`, 60e6c9d)
Warm-up is single-flight across processes (an `flock`): a session re-checks `is_resident` after taking the lock, so the first session loads the model and the others find it
resident and skip the probe. Test: `tests/sie/test_warm_single_flight.py` (5 racing threads, 1 probe).

## Before / after
- Fallback rate: 0 / 168 intent calls before; unchanged (nothing to change).
- Container probes at a 5-session start: 5 gliclass probes before, 1 after (by the test; **not measured on the live container**: evicting gliclass would restart the container the
  tunnel trial is using, so I did not).
- Added wait: the four waiting sessions' warm-up threads still wait about as long as the first load takes (they now wait on the file lock instead of the container's queue), so their
  background warm-up time is not shorter. What goes away is the four extra probes in the container's queue, which would delay any local call that arrives during those seconds.
- If a judge's turn needs local gliclass at that moment (only when `MOLBHAV_INTENT_MODEL` is unset): it would wait for the first load. In the final config it is set (serverless-chat).
