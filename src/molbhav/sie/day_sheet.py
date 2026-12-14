"""FS34: the one-page SIE sheet for the day of the final. `uv run python -m molbhav.sie.day_sheet [--out bench/results/sie-sheet-<date>]`
writes SIE-DAY-SHEET.md. Thresholds and defaults are read from the code that enforces them (preflight, serverless, client, cascade), so the
sheet cannot drift from what the tools do."""

from __future__ import annotations

import sys
from datetime import date
from pathlib import Path


def build() -> str:
    from molbhav.intake import cascade
    from molbhav.sie import preflight as p
    from molbhav.sie import serverless as sl

    return f"""# SIE sheet for the day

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
| Serverless credit balance | at least ${p.MIN_CREDITS_USD:g} available | NO-GO: top up at the SIE console; WARN: the API did not answer, the final still runs but check the balance in the console |
| read cache matches the reader | the read cache is complete for the dev roots and was filled by the current reader (`cache_audit.read_version_status`) | WARN: the reader changed since the fill, or reads are missing; for the demo a missing read is read live, for h2 this is NO-GO: rerun `fill_cache` |
| Serverless spend stop | spent is under ${sl.stop_usd():g} (`SIE_STOP_USD`) | NO-GO: Serverless calls stop and every step takes its local path; raise `SIE_STOP_USD` only if you accept more spend |
| container precedent-sie | running, no restart in the last 10 min | WARN not running: `docker start precedent-sie`, wait a minute; the final still works on Serverless but the local reranker stand-in is used |
| resident set loaded | the three text-turn models are loaded | WARN: run `uv run molbhav sie warm --final` and wait for the first line |
| job lock free | nobody holds the SIE job lock | WARN: someone is running a measurement; wait or ask which role holds it (`uv run python -m molbhav.sie.book status`) |
| Serverless bge-m3 embed / gliner2 extract / gemma chat / whisper | under {p.MAX_WARM_S:g} s | WARN: cold or busy; run the warm command and re-run preflight; it fires a 6-wide burst on its first round |
| Serverless photo OCR | under {p.MAX_WARM_OCR_S:g} s | WARN: same; the OCR route falls back to docling text if it fails |
| Serverless rerank | under {p.MAX_WARM_S:g} s (shown only when the rerank substitute is on) | WARN: warm as above; if it stays slow, unset the substitute and the local reranker is used |
| disk free on / | at least {p.MIN_DISK_GB} GB | NO-GO: free space before starting (delete caches under `bench/cache`, never Docker volumes) |
| RAM available | at least {p.MIN_RAM_GB} GB | WARN: close other heavy programs; the local container needs room |

## 3. Env lines for the final's launch

```
MOLBHAV_SIE_MODE=live                  # live session: Serverless routing on, local text set kept warm
MOLBHAV_CASCADE=on                     # Gemma reads first, frontier only on a doubt (the final config: combined_read OFF, guard_skip OFF)
# session settings (not env): engine real, combined_read off, guard_skip off (the defaults); judge_driver: --engine real
SIE_SERVERLESS_SUBSTITUTES=ocr,rerank   # ocr: photo reads on LightOnOCR (the var replaces the live default, so rerank alone leaves photos on the refused local OCR)
MOLBHAV_HEDGE_S={cascade.HEDGE_S:g}                      # frontier read starts if Gemma has not answered in this many seconds
MOLBHAV_SERVERLESS_DEADLINE_S=3        # per-call limit on bge-m3 and GLiNER2 before the local container answers (0 = off)
SIE_STOP_USD={sl.stop_usd():g}                         # Serverless spend stop in dollars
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
"""


def main(argv: list[str]) -> int:
    out = Path(argv[argv.index("--out") + 1]) if "--out" in argv else Path(f"bench/results/sie-sheet-{date.today().isoformat()}")
    out.mkdir(parents=True, exist_ok=True)
    (out / "SIE-DAY-SHEET.md").write_text(build())
    print(out / "SIE-DAY-SHEET.md")
    return 0


if __name__ == "__main__":
    raise SystemExit(main(sys.argv[1:]))
