"""One metered chat call to a Serverless chat model, with 503/429 retry (Retry-After).

Used where a prompted chat model beats the local classifiers (reply intent, guard, screen, field
extraction). Every caller falls back to the local path on `ChatUnavailable` (no key, budget stop,
HTTP error, timeout), so a Serverless outage never stops a turn.
"""

from __future__ import annotations

import collections
import os
import time

import httpx

from molbhav.sie import serverless as sl
from molbhav.sie.client import _load_dotenv_key

GEMMA = "google/gemma-4-31B-it:h100-96k-hires-out8k-no-spec"  # listed only with a profile suffix


class ChatUnavailable(RuntimeError):
    pass


STATS: collections.Counter = (
    collections.Counter()
)  # retries by status code and failures, for the concurrency measurement


def log_call(
    call: str,
    model: str,
    t0: float,
    reader: str,
    *,
    credits: int | None = None,
    fallback: str | None = None,
    **extra,
) -> None:
    """One usage line per call (bench/sie_usage.jsonl): `reader` says who read it, e.g.
    "gemma-4-31B-it via SIE Serverless" or "GLiClass local (fallback)"; `fallback` is the reason."""
    from molbhav.sie.client import _log, run_tags

    rec = {"ts": time.strftime("%Y-%m-%dT%H:%M:%S%z"), "call": call, "model": model, "items": 1,
           "latency_s": round(time.time() - t0, 4), "reader": reader, "cached": False, **run_tags(), **extra}  # fmt: skip
    if credits is not None:
        rec.update(serverless=True, credits_debited=credits, est_cost_usd=sl.usd(credits))
    if fallback:
        rec["fallback"] = fallback
    _log(rec)


def _chat_text(
    prompt: str,
    *,
    model: str = GEMMA,
    max_tokens: int = 600,
    system: str | None = None,
    attempts: int = 4,
    timeout: float = 60,
    deadline_s: float | None = None,
    tag: str | None = None,
    call: str | None = None,
) -> str:
    key = _load_dotenv_key()
    if not key:
        raise ChatUnavailable("no SIE_API_KEY")
    if not sl.budget_ok():
        raise ChatUnavailable(f"Serverless stop ${sl.stop_usd():g} reached")
    msgs = ([{"role": "system", "content": system}] if system else []) + [
        {"role": "user", "content": prompt}
    ]
    last = ""
    t0 = time.time()
    t_end = time.time() + deadline_s if deadline_s else None
    for i in range(attempts):
        left = (t_end - time.time()) if t_end else None
        if left is not None and left <= 0:
            raise ChatUnavailable(f"timeout {deadline_s:g}s")
        try:
            r = httpx.post(
                f"{sl.SERVERLESS_URL}/v1/chat/completions",
                headers={"Authorization": f"Bearer {key}"},
                json={"model": model, "messages": msgs, "max_tokens": max_tokens, "temperature": 0},
                timeout=min(timeout, left) if left else timeout,
            )
        except httpx.TimeoutException as e:
            raise ChatUnavailable(f"timeout {type(e).__name__}") from e
        except httpx.HTTPError as e:
            raise ChatUnavailable(f"{type(e).__name__}") from e
        STATS[f"http_{r.status_code}"] += 1
        if r.status_code in (429, 503) and i < attempts - 1:
            wait = min(float(r.headers.get("Retry-After", 2 * (i + 1))), 10)
            if t_end and time.time() + wait >= t_end:
                raise ChatUnavailable(f"HTTP {r.status_code}, no time to retry")
            time.sleep(wait)
            last = str(r.status_code)
            continue
        if r.status_code >= 400:
            raise ChatUnavailable(f"HTTP {r.status_code}")
        out = r.json()
        cr = sl.chat_credits(out) or 0
        sl.record(os.environ.get("MOLBHAV_RUN_ID") or tag or "dev", model, sl.usd(cr))
        if call:
            log_call(
                call,
                model,
                t0,
                f"{model.split('/')[-1].split(':')[0]} via SIE Serverless",
                credits=cr,
            )
        return (out["choices"][0]["message"]["content"] or "").strip()
    raise ChatUnavailable(f"HTTP {last}")


def chat_text(*args, **kw) -> str:
    """`_chat_text`, with one promise: it raises `ChatUnavailable` or nothing. Any other error (a ledger or accounting
    failure, a malformed reply) becomes `ChatUnavailable`, so every caller takes its fallback and no session dies of it."""
    try:
        return _chat_text(*args, **kw)
    except ChatUnavailable:
        raise
    except Exception as e:
        raise ChatUnavailable(f"{type(e).__name__}: {e}"[:160]) from e
