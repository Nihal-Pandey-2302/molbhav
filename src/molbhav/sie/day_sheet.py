"""FS34: the one-page SIE sheet for the day of the final. `uv run python -m molbhav.sie.day_sheet [--out bench/results/sie-sheet-<date>]`
writes SIE-DAY-SHEET.md. Thresholds and defaults are read from the code that enforces them (preflight, serverless, client, cascade), so the
sheet cannot drift from what the tools do."""

from __future__ import annotations

import json
import sys
from datetime import date
from pathlib import Path

RES = Path("bench/results")


def _load(rel: str) -> dict | None:
    try:
        return json.loads((RES / rel).read_text())
    except (OSError, ValueError):
        return None


def _extra() -> str:
    """Sections 5-8: figures come from the result files the scripts wrote (rule 2); a missing file says so instead of a number."""
    from molbhav.intake.read import read_version

    vn = (_load("voice-numbers-2026-12-14/results.json") or {}).get("classes", {})
    vn = f"{vn.get('whisper', '?')} of {sum(vn.values()) or '?'}"
    fs36, fs43, fs44 = _load("fs36-2026-12-14/results.json"), _load("fs43-2026-12-14/results.json"), _load("fs44-measure-2026-12-14/results.json")
    out = ["", "## 5. Cost per session and the five-judge projection (FS36)", ""]
    if fs36:
        t = fs36["total"]
        per = t["credits_per_session"]
        out += [f"Measured on {t['sessions']} simulated sessions on the final routes: {t['credits']:,.0f} credits = ${t['usd']:.4f}, **{per:,.0f} credits (${per * 1e-5:.4f}) per session**"  # noqa: ISC004 CI lint: behaviour-neutral, 2026-12-19
                " (`bench/results/fs36-2026-12-14/results.json`; the frontier's Anthropic spend is separate). Five judges:", "",
                "| sessions per judge | sessions | credits | USD |", "|---|---|---|---|"]
        out += [f"| {k} | {5 * k} | {per * 5 * k:,.0f} | ${per * 5 * k * 1e-5:.2f} |" for k in (2, 4, 8)]
        out += ["", "Voice and PDF uploads cost the most per call (per-call credits in `bench/results/fs36-2026-12-14/results.json`), so a day of mostly uploads costs more than this mix."]
    else:
        out.append("(bench/results/fs36-2026-12-14/results.json is missing: rerun `uv run python -m molbhav.sie.final_routes`)")
    out += ["", "## 6. Latency notes (FS43, FS44)", ""]
    if fs43:
        out.append("- FS43 (`bench/results/fs43-2026-12-14/`): the gliner2 and docling tails are queueing under concurrency (3+ same-model calls in flight), not cold start;"
                   " a warm-up or a hedge would not help. The docling tail is the background evidence prefetch, not a turn's path.")
    if fs44:
        pr, rd = fs44.get("prefetch_serverless") or {}, fs44.get("pdf_read_serverless") or {}
        out.append(f"- FS44 (the evidence prefetch is one in flight machine-wide and waits while a read runs), measured on the FH48 drill (`bench/results/fs44-measure-2026-12-14/results.json`):"
                   f" PDF reads p50 {rd.get('p50')} s (max {rd.get('max')} s, the first cold read), prefetch p50 {pr.get('p50')} s / max {pr.get('max')} s,"
                   f" {fs44.get('prefetch_overlapping_a_read')} of {fs44.get('prefetch_calls')} prefetches overlapped a read, {sum((fs44.get('log_hits') or {}).values())} lines with 429/503/scale-out in the drill log.")
    out += ["- The one local call a judge can feel in live mode is `gliclass-multilang-ultra` (about 7 s per call in the FS36 table; the warm command loads it).",
            "- Serverless scale-out under a real five-judge burst has not been shown; the drills ran up to five simulated sessions at once.", "",
            "## 7. Whisper limits (voice notes)", "",
            f"- Voice quality is Whisper's: on the dev voice inputs, {vn} wrong numbers were mishearings (`bench/results/voice-numbers-2026-12-14/`); intake's number-word parser had no errors there.",
            "- A language hint does not fix them (no fix in the 11 inputs tried before the study was stopped, `bench/results/whisper-hints-2026-12-14/partial.log`) and SIE's Whisper has no vocabulary prompt (it accepts only `language`, `temperature`, `timestamp_granularities`).",
            "- The safeguard is the agent's read-back of the number to the supplier, not a better transcript. Whisper is also the slowest Serverless call (latencies in the FS36 table).", "",
            "## 8. Reader freeze: checks at h2 and freeze 2", "",
            f"- `uv run python -c \"from molbhav.intake.read import read_version as r; print(r())\"` must print `{read_version()}` (derived from the reader's source, models and route maps).",
            "- `git status --short src/molbhav/intake/read.py src/molbhav/sie/serverless.py` is empty, and `git log --oneline -1 -- src/molbhav/intake/read.py` is `293b87d`.",
            "- The h2 fill runs with `fill_cache --mode live` on the fresh roots; `cache_audit.read_version_status(<h2 roots>)` must say OK (NO-GO at h2 if any read is missing).",
            "- Not covered by the version hash: `voice_prep.py`, `route()` and `SIE_SERVERLESS_SUBSTITUTES`, `lang.detect`; see `bench/results/reader-freeze-check-2026-12-14.md`.",
            "- `route()` keeps `ocr` on in live mode whatever `SIE_SERVERLESS_SUBSTITUTES` says (only `-ocr` turns it off), so the env line above cannot put photo reads on the refused local OCR (`tests/sie/test_day_sheet_env.py`)."]
    out += ["", "## 9. Pre-warm for the final (FS50; decision 22:45)", ""] + _prewarm_lines()
    return "\n".join(out) + "\n"


def _prewarm_lines() -> list[str]:
    import statistics

    d = _load("prewarm-2026-12-14-rerun/results.json")
    if not d:
        return ["- No pre-warm measurement file (`bench/results/prewarm-2026-12-14-rerun/results.json`)."]
    runs = d["runs"]

    def tot(arm, k="total"):
        return [r["first_message"][k] for r in runs if r["arm"] == arm]

    warm_pre = [(r["prewarm_s"] or {}).get("wall_s") for r in runs if r["arm"] == "warm"]
    return [
        "- Start: `MOLBHAV_PREWARM=1` on `molbhav ui public` (ship wires it in final_day), and `uv run molbhav sie warm --final` for the whole final. The pre-warm must finish before the first judge arrives.",
        f"- Measured with the local classifier path (`bench/results/prewarm-2026-12-14-rerun/`, n={len(tot('warm'))} warm arms): first message {statistics.median(tot('warm')):.1f} s pre-warmed; guard {statistics.median(tot('warm', 'guard')):.1f} s. The pre-warm itself took {min(warm_pre):.0f}-{max(warm_pre):.0f} s wall.",
        "- The cold arms of that run are not clean enough to quote a median (one was served by the live-mode fail-closed path, not a model); the earlier run's clean cold first message is in `bench/results/prewarm-2026-12-14/results.json`.",
        "- In the final config the guard and intent run on Serverless Gemma (`negotiate/cli.py` LIVE_ENV); the local classifier is their fallback. The measurement script did not set those variables, so its 24-30 s guard load is the fallback's worst case, not the usual path. What the pre-warm removes on the usual path is the cold Serverless replica start (10-13 s per model on the pre-warm's own calls).",
    ]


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
""" + _extra()


def main(argv: list[str]) -> int:
    out = Path(argv[argv.index("--out") + 1]) if "--out" in argv else Path(f"bench/results/sie-sheet-{date.today().isoformat()}")
    out.mkdir(parents=True, exist_ok=True)
    (out / "SIE-DAY-SHEET.md").write_text(build())
    print(out / "SIE-DAY-SHEET.md")
    return 0


if __name__ == "__main__":
    raise SystemExit(main(sys.argv[1:]))
