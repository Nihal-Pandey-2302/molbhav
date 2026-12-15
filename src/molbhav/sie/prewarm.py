"""FS50: cold-start pre-warm for judge sessions, behind a flag (`MOLBHAV_PREWARM=1`, or `--run`).

Why: the FH48 judge drill had a phone tap-to-reply p95 of 26.1 s, the slowest being each batch's first replies, when
Serverless replicas and the local models were cold. `sie warm --final` keeps things warm for a whole final but has to
be started by hand; this starts once when the public guard starts (or on the first page load) and is idempotent.

What a judge session needs, in the order its first message needs it (the order below is the order of the first call
in a session, from the FH48 session card's `by_step`: cascade -> directed/intent/guard -> extract -> match -> read):

  1. Gemma chat (Serverless)   cascade read, intent, guard, directed reply: most calls of a session
  2. gliner2 extract (Serverless)  the text reader's entity pass
  3. bge-m3 embed + reranker substitute (Serverless)  item matching
  4. gliclass (LOCAL container)  the intent fallback; the only local call of a text session (FS36). Loaded by
     `warm.touch_local`, which calls each local copy directly (not through Serverless routing) one at a time under a cross-process flock
  5. the agent's drafter prompt (`molbhav.agent.live.prewarm.prewarm`): one throwaway metered wording call that primes the
     model connection and the prompt cache the live drafter uses; its tokens are returned and written to the spend ledger
  6. photo OCR (PaddleOCR-VL route, LightOnOCR in live mode): always warmed. The photo read has no deadline, and a cold
     first photo took 7-136 s in the logs; the call costs 26 credits.
  7. the Docling PDF read (a one-page PDF, 40 credits): always warmed, for the same reason as the photo.
  8. media, only with `--media`: whisper (voice). A rare input, so off unless asked.

Steps 1-3 are independent Serverless calls: they run together (the burst also brings several replicas up, as
`warm_final` does). The local step runs beside them in its own thread. Nothing here restarts the container
(`c._warming.on` allows light loads only), so it is safe beside a running session. The plan prints before anything is
called: each step's estimated credits come from a session card, never from a typed number.

Measured RAM and time are NOT in this file: they come from `molbhav sie prewarm --run --measure` while the SIE lock is
booked (`molbhav.sie.book`), written to bench/results/prewarm-<date>/.
"""

from __future__ import annotations

import json
import os
import threading
import time
from pathlib import Path

ROOT = Path(__file__).resolve().parents[3]
CARD = ROOT / "bench/results/sie-ablation-2026-12-14/fh48-session-card.json"
FLAG = "MOLBHAV_PREWARM"

# (name, where, model(s) as the card names them, needs media flag)
STEPS = [
    ("gemma chat", "serverless", ["google/gemma-4-31B-it"], False),
    ("gliner2 extract", "serverless", ["fastino/gliner2-large-v1"], False),
    ("bge-m3 embed + rerank", "serverless", ["BAAI/bge-m3", "BAAI/bge-reranker-v2-m3"], False),
    ("gliclass (local)", "local", ["knowledgator/gliclass-multilang-ultra"], False),
    ("agent drafter prompt (LLM)", "llm", [], False),
    ("photo OCR", "serverless", ["PaddlePaddle/PaddleOCR-VL-1.5:transformers"], False),
    ("docling PDF", "serverless", ["docling"], False),
    ("whisper", "serverless", ["openai/whisper-large-v3-turbo"], True),
]

_started = threading.Lock()
_done = False


def enabled() -> bool:
    return os.environ.get(FLAG, "").lower() in ("1", "true", "yes", "on")


def _card() -> dict:
    try:
        return json.loads(CARD.read_text())
    except (OSError, ValueError):
        return {}


def plan(media: bool = False) -> list[dict]:
    """The ordered steps with the credits one warm call costs, per call, read from the session card (None when the card
    has no such model). A warm call is one small request, so the per-call average of a real session is its estimate."""
    by = {m["model"]: m for m in _card().get("by_model", [])}
    out = []
    for name, where, models, needs_media in STEPS:
        if needs_media and not media:
            continue
        per = [by[m]["credits"] / by[m]["calls"] for m in models if m in by and by[m].get("calls")]
        out.append({"step": name, "where": where, "models": models,
                    "est_credits_per_call": round(sum(per), 2) if per else None})
    return out


def _serverless_calls(media: bool) -> list[tuple[str, object]]:
    from molbhav.sie.client import _load_dotenv_key
    from molbhav.sie.preflight import warm_calls

    key = _load_dotenv_key()
    if not key:
        return []
    keep = ("gemma chat", "gliner2 extract", "bge-m3 embed", "rerank (Serverless)")
    media_names = ("whisper",)  # photo OCR and the Docling PDF read are always warmed: a cold read has no deadline (photo 7-136 s, PDF up to 13.6 s observed)
    always = ("photo OCR", "docling PDF")
    return [(n, f) for n, f in warm_calls(key) if n in keep or n in always or (media and n in media_names)]


def run(media: bool = False) -> dict:
    """Warm in the order above. Returns {step: seconds or 'FAILED: <type>'} and never raises."""
    from concurrent.futures import ThreadPoolExecutor

    os.environ["MOLBHAV_SIE_MODE"] = "live"
    from molbhav.sie import Sie
    from molbhav.sie import client as c
    from molbhav.sie.warm import TEXT_TURN_MODELS, touch_local

    c._warming.on = True  # light loads only, never a restart
    took: dict = {}

    def local() -> None:
        c._warming.on = True  # thread-local: it must be set in the thread that loads (live mode refuses loads otherwise: LiveNotResident)
        t = time.time()
        try:
            touch_local(Sie(timeout_s=120, local_only=True), TEXT_TURN_MODELS)  # local copies directly: keep_warm would probe bge-m3 and the reranker on Serverless in live routing
            took["local text set"] = round(time.time() - t, 2)
        except Exception as e:  # noqa: BLE001 (RestartRefused: no room without a restart)
            took["local text set"] = f"FAILED: {type(e).__name__}"

    def agent_side() -> None:  # the drafter's prompt cache and connection: one throwaway wording call (agent's prewarm())
        t = time.time()
        try:
            from molbhav.agent.live.prewarm import prewarm as agent_prewarm

            r = agent_prewarm()
            took["agent drafter prompt"] = {**r, "wall_s": round(time.time() - t, 2)}
        except Exception as e:  # noqa: BLE001
            took["agent drafter prompt"] = f"FAILED: {type(e).__name__}"

    th = threading.Thread(target=local, daemon=True)
    th.start()
    ag = threading.Thread(target=agent_side, daemon=True)
    ag.start()
    calls = _serverless_calls(media)

    def one(item) -> tuple[str, object]:
        name, fn = item
        t = time.time()
        try:
            fn()
            return name, round(time.time() - t, 2)
        except Exception as e:  # noqa: BLE001
            return name, f"FAILED: {type(e).__name__}"

    if calls:
        with ThreadPoolExecutor(len(calls)) as ex:
            for name, v in ex.map(one, calls):
                took[name] = v
    else:
        took["serverless"] = "skipped: no key"
    th.join(timeout=180)
    ag.join(timeout=180)
    return took


def start_background(media: bool = False, force: bool = False) -> threading.Thread | None:
    """Once per process, only when the flag is on (or `force`). The public guard / console server calls this at start and
    again from the first page load: the second call is a no-op. Returns the thread, or None when it did nothing."""
    global _done
    if not (force or enabled()):
        return None
    with _started:
        if _done:
            return None
        _done = True
    t = threading.Thread(target=run, kwargs={"media": media}, name="sie-prewarm", daemon=True)
    t.start()
    return t


def main(do_run: bool, media: bool, measure: bool, out: str | None) -> int:
    p = plan(media)
    print("prewarm plan (order of first use):")
    for s in p:
        est = "n/a" if s["est_credits_per_call"] is None else f"{s['est_credits_per_call']} credits/call"
        print(f"  {s['step']:<32} {s['where']:<10} {est}")
    if not do_run:
        print("plan only: pass --run to warm (flag " + FLAG + "=1 does the same from the server)")
        return 0
    res: dict = {"plan": p, "media": media}
    if measure:
        res["rss_before_mb"] = _container_mem()
    t = time.time()
    res["took_s"] = run(media)
    res["wall_s"] = round(time.time() - t, 2)
    if measure:
        res["rss_after_mb"] = _container_mem()
    print(json.dumps(res["took_s"], indent=1), "wall", res["wall_s"], "s")
    if out:
        Path(out).parent.mkdir(parents=True, exist_ok=True)
        Path(out).write_text(json.dumps(res, indent=1))
    return 0


def _container_mem() -> float | None:
    """The SIE container's memory in MB from `docker stats` (read-only), None when it can't be read."""
    import subprocess

    try:
        o = subprocess.run(["docker", "stats", "--no-stream", "--format", "{{.MemUsage}}", "precedent-sie"],
                           check=False, capture_output=True, text=True, timeout=20).stdout.split("/")[0].strip()
    except (OSError, subprocess.SubprocessError):
        return None
    for unit, mul in (("GiB", 1024), ("MiB", 1), ("KiB", 1 / 1024)):
        if o.endswith(unit):
            try:
                return round(float(o[:-len(unit)]) * mul, 1)
            except ValueError:
                return None
    return None
