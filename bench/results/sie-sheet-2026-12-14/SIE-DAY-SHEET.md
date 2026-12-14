# SIE sheet for the day

Run these from the repo root. A line that is **GO** needs nothing. Order: preflight, then warm, then the final.

## 1. Before you start

```
uv run molbhav sie preflight          # prints GO / WARN / NO-GO per line, exit 1 on any NO-GO
uv run molbhav sie warm --final &     # keeps the models loaded and Serverless warm every 240 s while you present (stop: Ctrl-C, or `--stop-file F` and create F)
uv run molbhav sie cost <session dir> # credits and dollars of a finished session, next to SIE's own price quote
```

## 2. What to do on each preflight line

| line | GO when | on WARN / NO-GO |
|---|---|---|
| SIE_API_KEY present | key in `.env` | NO-GO: add `SIE_API_KEY=...` to `.env` (never paste it in a chat or a commit) |
| Serverless credit balance | at least $5 available | NO-GO: top up at the SIE console; WARN: the API did not answer, the final still runs but check the balance in the console |
| read cache matches the reader | the read cache is complete for the dev roots and was filled by the current reader (`cache_audit.read_version_status`) | WARN: the reader changed since the fill, or reads are missing; for the demo a missing read is read live, for h2 this is NO-GO: rerun `fill_cache` |
| Serverless spend stop | spent is under $15 (`SIE_STOP_USD`) | NO-GO: Serverless calls stop and every step takes its local path; raise `SIE_STOP_USD` only if you accept more spend |
| container precedent-sie | running, no restart in the last 10 min | WARN not running: `docker start precedent-sie`, wait a minute; the final still works on Serverless but the local reranker stand-in is used |
| resident set loaded | the three text-turn models are loaded | WARN: run `uv run molbhav sie warm --final` and wait for the first line |
| job lock free | nobody holds the SIE job lock | WARN: someone is running a measurement; wait or ask which role holds it (`uv run python -m molbhav.sie.book status`) |
| Serverless bge-m3 embed / gliner2 extract / gemma chat / whisper | under 5 s | WARN: cold or busy; run the warm command and re-run preflight; it fires a 6-wide burst on its first round |
| Serverless photo OCR | under 12 s | WARN: same; the OCR route falls back to docling text if it fails |
| Serverless rerank | under 5 s (shown only when the rerank substitute is on) | WARN: warm as above; if it stays slow, unset the substitute and the local reranker is used |
| disk free on / | at least 150 GB | NO-GO: free space before starting (delete caches under `bench/cache`, never Docker volumes) |
| RAM available | at least 10 GB | WARN: close other heavy programs; the local container needs room |

## 3. Env lines for the final's launch

```
MOLBHAV_SIE_MODE=live                  # live session: Serverless routing on, local text set kept warm
MOLBHAV_CASCADE=on                     # Gemma reads first, frontier only on a doubt (the final config: combined_read OFF, guard_skip OFF)
# session settings (not env): engine real, combined_read off, guard_skip off (the defaults); judge_driver: --engine real
SIE_SERVERLESS_SUBSTITUTES=ocr,rerank   # ocr: photo reads on LightOnOCR (the var replaces the live default, so rerank alone leaves photos on the refused local OCR)
MOLBHAV_HEDGE_S=6                      # frontier read starts if Gemma has not answered in this many seconds
MOLBHAV_SERVERLESS_DEADLINE_S=3        # per-call limit on bge-m3 and GLiNER2 before the local container answers (0 = off)
SIE_STOP_USD=15                         # Serverless spend stop in dollars
```

## 4. If Serverless fails, what each step does

| step | fallback |
|---|---|
| read: voice | any failed Serverless call is retried once on the local container (slower, heavy model; it may not fit in RAM); if that fails too the voice note stays unread and the agent asks the supplier to write it |
| read: photo | the OCR model (LightOnOCR in live mode), then the same model locally, then docling's OCR; if all fail the slip stays unread and the agent asks |
| read: PDF | docling on Serverless, then docling on the local container |
| match | bge-m3 and the reranker answer from the local container (a slow Serverless call is served locally after the deadline) |
| extract | Gemma on Serverless; any failure or doubt sends that message to the frontier reader (the hedge starts it early when Gemma is slow) |
| intent and guard | Gemma; if unavailable, GLiClass locally and the rule checks (language, claims) still run: an unclear message is held, not sent |
| Purchases Ask | facts come from code; if Gemma is unavailable the answer is a code-written template with the same numbers |
| money | never a model: plain Python in every case |

## 5. Cost per session and the five-judge projection (FS36)

Measured on 20 simulated sessions on the final routes: 15,409 credits = $0.1541, **770 credits ($0.0077) per session** (`bench/results/fs36-2026-12-14/results.json`; the frontier's Anthropic spend is separate). Five judges:

| sessions per judge | sessions | credits | USD |
|---|---|---|---|
| 2 | 10 | 7,705 | $0.08 |
| 4 | 20 | 15,410 | $0.15 |
| 8 | 40 | 30,820 | $0.31 |

Voice and PDF uploads cost the most per call (per-call credits in `bench/results/fs36-2026-12-14/results.json`), so a day of mostly uploads costs more than this mix.

## 6. Latency notes (FS43, FS44)

- FS43 (`bench/results/fs43-2026-12-14/`): the gliner2 and docling tails are queueing under concurrency (3+ same-model calls in flight), not cold start; a warm-up or a hedge would not help. The docling tail is the background evidence prefetch, not a turn's path.
- FS44 (the evidence prefetch is one in flight machine-wide and waits while a read runs), measured on the FH48 drill (`bench/results/fs44-measure-2026-12-14/results.json`): PDF reads p50 1.69 s (max 11.8355 s, the first cold read), prefetch p50 1.25 s / max 4.2326 s, 5 of 8 prefetches overlapped a read, 0 lines with 429/503/scale-out in the drill log.
- The one local call a judge can feel in live mode is `gliclass-multilang-ultra` (about 7 s per call in the FS36 table; the warm command loads it).
- Serverless scale-out under a real five-judge burst has not been shown; the drills ran up to five simulated sessions at once.

## 7. Whisper limits (voice notes)

- Voice quality is Whisper's: on the dev voice inputs, 28 of 30 wrong numbers were mishearings (`bench/results/voice-numbers-2026-12-14/`); intake's number-word parser had no errors there.
- A language hint does not fix them (no fix in the 11 inputs tried before the study was stopped, `bench/results/whisper-hints-2026-12-14/partial.log`) and SIE's Whisper has no vocabulary prompt (it accepts only `language`, `temperature`, `timestamp_granularities`).
- The safeguard is the agent's read-back of the number to the supplier, not a better transcript. Whisper is also the slowest Serverless call (latencies in the FS36 table).

## 8. Reader freeze: checks at h2 and freeze 2

- `uv run python -c "from molbhav.intake.read import read_version as r; print(r())"` must print `auto-002547865781` (derived from the reader's source, models and route maps).
- `git status --short src/molbhav/intake/read.py src/molbhav/sie/serverless.py` is empty, and `git log --oneline -1 -- src/molbhav/intake/read.py` is `293b87d`.
- The h2 fill runs with `fill_cache --mode live` on the fresh roots; `cache_audit.read_version_status(<h2 roots>)` must say OK (NO-GO at h2 if any read is missing).
- Not covered by the version hash: `voice_prep.py`, `route()` and `SIE_SERVERLESS_SUBSTITUTES`, `lang.detect`; see `bench/results/reader-freeze-check-2026-12-14.md`.
- `route()` keeps `ocr` on in live mode whatever `SIE_SERVERLESS_SUBSTITUTES` says (only `-ocr` turns it off), so the env line above cannot put photo reads on the refused local OCR (`tests/sie/test_day_sheet_env.py`).

## 9. Pre-warm for the final (FS50; decision 22:45)

- Start: `MOLBHAV_PREWARM=1` on `molbhav ui public` (ship wires it in final_day), and `uv run molbhav sie warm --final` for the whole final. The pre-warm must finish before the first judge arrives.
- Measured with the local classifier path (`bench/results/prewarm-2026-12-14-rerun/`, n=2 warm arms): first message 11.8 s pre-warmed; guard 2.7 s. The pre-warm itself took 33-34 s wall.
- The cold arms of that run are not clean enough to quote a median (one was served by the live-mode fail-closed path, not a model); the earlier run's clean cold first message is in `bench/results/prewarm-2026-12-14/results.json`.
- In the final config the guard and intent run on Serverless Gemma (`negotiate/cli.py` LIVE_ENV); the local classifier is their fallback. The measurement script did not set those variables, so its 24-30 s guard load is the fallback's worst case, not the usual path. What the pre-warm removes on the usual path is the cold Serverless replica start (10-13 s per model on the pre-warm's own calls).
