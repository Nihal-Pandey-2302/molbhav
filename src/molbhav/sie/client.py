"""Metered SIE client: one place for encode / score / extract / chat (molbhav).

Local or Serverless is chosen by `SIE_BASE_URL` (default http://localhost:8080). Every call appends
one line to `bench/sie_usage.jsonl`: ts, model, call, items, latency_s, base_url, serverless,
credits_debited (as returned by the gateway, raw units) and est_cost_usd. Serverless spend is
estimated from `SIE_USD_PER_CREDIT` if set; otherwise est_cost_usd stays null and the raw credits
are what to read off. Local calls cost 0.
"""

from __future__ import annotations

import contextlib
import fcntl
import json
import os
import re
import threading
import time
from pathlib import Path
from typing import Any

import httpx
from sie_sdk import SIEClient
from sie_sdk.types import Item

USAGE_PATH = Path(os.environ.get("SIE_USAGE_PATH", "bench/sie_usage.jsonl"))
_lock = threading.Lock()

DEFAULT_BASE_URL = "http://localhost:8080"


def base_url() -> str:
    return os.environ.get("SIE_BASE_URL", DEFAULT_BASE_URL).rstrip("/")


def is_serverless(url: str | None = None) -> bool:
    u = url or base_url()
    return not (u.startswith(("http://localhost", "http://127.")) or "://0.0.0.0" in u)


def _load_dotenv_key() -> str | None:
    key = os.environ.get("SIE_API_KEY")
    if key:
        return key
    env = Path(".env")
    if env.exists():
        for line in env.read_text().splitlines():
            if line.startswith("SIE_API_KEY=") and line.split("=", 1)[1].strip():
                return line.split("=", 1)[1].strip()
    return None


HEAVY_PREFIXES = ("openai/whisper", "PaddlePaddle/PaddleOCR", "docling")
LOCK_PATH = Path(os.environ.get("SIE_HEAVY_LOCK", "bench/.locks/sie-heavy.lock"))
_held = threading.local()  # this thread already holds the exclusive lock (re-entrancy)


def is_heavy(model: str) -> bool:
    return model.startswith(HEAVY_PREFIXES)


@contextlib.contextmanager
def sie_lock(model: str | None = None, *, exclusive: bool | None = None, timeout_s: float = 3600.0):
    """Reader/writer lock across every process on this machine.

    whisper (~10 GB resident), PaddleOCR-VL and docling take it exclusively; every other model
    takes it shared, so light calls run together but never alongside a heavy load (two heavy
    loads, or a heavy load on top of resident models, OOM the 14 GB container). Re-entrant for a
    thread that already holds it exclusively (see `exclusive()`).
    """
    ex = is_heavy(model or "") if exclusive is None else exclusive
    if getattr(_held, "ex", 0):
        yield
        return
    LOCK_PATH.parent.mkdir(parents=True, exist_ok=True)
    with LOCK_PATH.open("a") as f:
        t0, last = time.time(), 0.0
        while True:
            try:
                fcntl.flock(f, (fcntl.LOCK_EX if ex else fcntl.LOCK_SH) | fcntl.LOCK_NB)
                break
            except BlockingIOError:
                if time.time() - t0 > timeout_s:
                    raise TimeoutError(f"waited {timeout_s:.0f}s for {LOCK_PATH}") from None
                if time.time() - last > 30:
                    print(
                        f"[sie] waiting for the SIE lock ({model}), {time.time() - t0:.0f}s",
                        flush=True,
                    )
                    last = time.time()
                time.sleep(1)
        if ex:
            _held.ex = 1
        try:
            yield
        finally:
            if ex:
                _held.ex = 0
            fcntl.flock(f, fcntl.LOCK_UN)


def exclusive(timeout_s: float = 3600.0):
    """Hold the lock exclusively for a whole batch (e.g. the read-cache fill pass)."""
    return sie_lock(None, exclusive=True, timeout_s=timeout_s)


def run_tags() -> dict:
    """Which run and scenario this call belongs to (set by the agent's runner via env vars)."""
    return {
        "run_id": os.environ.get("MOLBHAV_RUN_ID"),
        "scenario": os.environ.get("MOLBHAV_SCENARIO"),
    }


def log_cache_hit(call: str, model: str, kind: str, key: str) -> None:
    """Record that a run relied on an earlier SIE read (read-cache hit): the model that read it,
    `cached: true`, no latency and no cost, so a run's SIE use counts what it depended on."""
    _log(
        {
            "ts": time.strftime("%Y-%m-%dT%H:%M:%S%z"),
            "call": call,
            "model": model,
            "items": 1,
            "latency_s": 0.0,
            "base_url": None,
            "serverless": False,
            "credits_debited": None,
            "est_cost_usd": 0.0,
            "cached": True,
            "input": kind,
            "cache_key": key[:16],
            **run_tags(),
        }
    )


def _log(rec: dict) -> None:
    USAGE_PATH.parent.mkdir(parents=True, exist_ok=True)
    with _lock, USAGE_PATH.open("a") as f:
        f.write(json.dumps(rec, sort_keys=True) + "\n")


def _credits(result: Any) -> int | None:
    items = result if isinstance(result, list) else [result]
    if not items:
        return None
    req = (items[0] or {}).get("request") or {}
    return req.get("credits_debited")


class Sie:
    def __init__(self, url: str | None = None, api_key: str | None = None, timeout_s: float = 600):
        self.url = (url or base_url()).rstrip("/")
        self.serverless = is_serverless(self.url)
        self.api_key = api_key or (_load_dotenv_key() if self.serverless else None)
        if self.serverless and not self.api_key:
            raise RuntimeError("SIE_BASE_URL is not local but SIE_API_KEY is not set")
        self.timeout_s = timeout_s
        self._c = (
            SIEClient(self.url, api_key=self.api_key, timeout_s=timeout_s)
            if self.api_key
            else SIEClient(self.url, timeout_s=timeout_s)
        )

    # -- metering -----------------------------------------------------------------------------
    def _meter(self, call: str, model: str, n: int, t0: float, result: Any = None, **extra) -> None:
        credits = _credits(result) if result is not None else extra.pop("credits", None)
        usd = None
        if not self.serverless:
            usd = 0.0
        elif credits is not None and os.environ.get("SIE_USD_PER_CREDIT"):
            usd = credits * float(os.environ["SIE_USD_PER_CREDIT"])
        _log(
            {
                "ts": time.strftime("%Y-%m-%dT%H:%M:%S%z"),
                "call": call,
                "model": model,
                "items": n,
                "latency_s": round(time.time() - t0, 4),
                "base_url": self.url,
                "serverless": self.serverless,
                "credits_debited": credits,
                "est_cost_usd": usd,
                "cached": False,
                **run_tags(),
                **extra,
            }
        )

    def _retry(self, fn, *args, tries: int = 6, **kw):
        """The server evicts and reloads models under its memory cap; a call that lands while its
        model is (un)loading fails with a transient error. Wait and retry those only."""
        for k in range(tries):
            try:
                return fn(*args, **kw)
            except Exception as e:
                if k == tries - 1 or not re.search(r"unloading|is loading|MODEL_LOADING", str(e)):
                    raise
                time.sleep(10 * (k + 1))

    # -- primitives ---------------------------------------------------------------------------
    def encode(
        self,
        model: str,
        texts: list[str] | str,
        *,
        output_types=None,
        is_query=None,
        instruction=None,
        options=None,
    ):
        single = isinstance(texts, str)
        items = Item(text=texts) if single else [Item(text=t) for t in texts]
        t0 = time.time()
        kw = {
            k: v
            for k, v in {
                "output_types": output_types,
                "is_query": is_query,
                "instruction": instruction,
                "options": options,
            }.items()
            if v is not None
        }
        with sie_lock(model):
            res = self._retry(self._c.encode, model, items, **kw)
        self._meter("encode", model, 1 if single else len(texts), t0, res)
        return res

    def score(self, model: str, query: str, texts: list[str], *, instruction=None):
        t0 = time.time()
        kw = {"instruction": instruction} if instruction else {}
        with sie_lock(model):
            res = self._retry(
                self._c.score,
                model,
                Item(text=query),
                [Item(text=t, id=str(i)) for i, t in enumerate(texts)],
                **kw,
            )
        self._meter("score", model, len(texts), t0, res)
        return res

    def extract(
        self,
        model: str,
        texts: list[str] | str,
        *,
        labels=None,
        output_schema=None,
        instruction=None,
        options=None,
    ):
        single = isinstance(texts, str)
        items = Item(text=texts) if single else [Item(text=t) for t in texts]
        t0 = time.time()
        kw = {
            k: v
            for k, v in {
                "labels": labels,
                "output_schema": output_schema,
                "instruction": instruction,
                "options": options,
            }.items()
            if v is not None
        }
        with sie_lock(model):
            res = self._retry(self._c.extract, model, items, **kw)
        self._meter("extract", model, 1 if single else len(texts), t0, res, labels=labels)
        return res

    def extract_item(
        self,
        model: str,
        item: dict,
        *,
        options=None,
        labels=None,
        output_schema=None,
        tag: str | None = None,
    ):
        """extract() for non-text items: item is a dict such as {"audio": {...}} or {"images": [...]}."""
        t0 = time.time()
        kw = {
            k: v
            for k, v in {
                "options": options,
                "labels": labels,
                "output_schema": output_schema,
            }.items()
            if v is not None
        }
        with sie_lock(model):
            res = self._retry(self._c.extract, model, Item(**item), **kw)
        self._meter("extract", model, 1, t0, res, input=tag or ",".join(item))
        return res

    def chat(
        self,
        model: str,
        messages: list[dict],
        *,
        max_tokens: int = 256,
        temperature: float = 0.0,
        **extra,
    ) -> dict:
        """OpenAI-compatible /v1/chat/completions. Needs a generation-capable server."""
        t0 = time.time()
        headers = {"Authorization": f"Bearer {self.api_key}"} if self.api_key else {}
        r = httpx.post(
            f"{self.url}/v1/chat/completions",
            headers=headers,
            timeout=self.timeout_s,
            json={
                "model": model,
                "messages": messages,
                "max_tokens": max_tokens,
                "temperature": temperature,
                **extra,
            },
        )
        r.raise_for_status()
        out = r.json()
        usage = out.get("usage") or {}
        self._meter(
            "chat",
            model,
            1,
            t0,
            tokens_in=usage.get("prompt_tokens"),
            tokens_out=usage.get("completion_tokens"),
        )
        return out

    def list_models(self):
        return self._c.list_models()

    def close(self) -> None:
        self._c.close()
