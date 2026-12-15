"""Metered SIE client: one place for encode / score / extract / chat (molbhav).

Local or Serverless is chosen by `SIE_BASE_URL` (default http://localhost:8080). Every call appends
one line to `bench/sie_usage.jsonl`: ts, model, call, items, latency_s, base_url, serverless,
credits_debited (as returned by the gateway, raw units) and est_cost_usd. Serverless spend is
estimated from `SIE_USD_PER_CREDIT` if set; otherwise est_cost_usd stays null and the raw credits
are what to read off. Local calls cost 0.
"""

from __future__ import annotations

import contextlib
import contextvars
import fcntl
import json
import os
import re
import subprocess
import threading
import time
from pathlib import Path
from typing import Any

import httpx
from sie_sdk import SIEClient
from sie_sdk.types import Item

from molbhav.sie import serverless as sl

USAGE_PATH = Path(os.environ.get("SIE_USAGE_PATH", "bench/sie_usage.jsonl"))
_IMPORT_USAGE_PATH = USAGE_PATH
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
CONTAINER = os.environ.get("SIE_CONTAINER", "precedent-sie")
GB = 1024**3
HEADROOM = 1.5 * GB
# Memory a model needs while loading and running, with the load spike (measured: whisper alone
# took the container to ~10 GB; bge-m3, the reranker, gliclass and gliner2 together sit at ~11.6 GB).
NEED_GB = {
    "openai/whisper": 10.0,
    "PaddlePaddle/PaddleOCR": 4.0,
    "docling": 3.0,
    "knowledgator/gliclass-multilang-ultra": 5.5,  # measured: 5.3 -> 10.7 GB when it loads
}
LIGHT_NEED_GB = 3.0
BATCH = int(os.environ.get("SIE_CLIENT_BATCH", "16"))
_held = threading.local()  # this thread already holds the exclusive lock (re-entrancy)
_lockinfo = (
    threading.local()
)  # how the last sie_lock was entered: {'load': bool, 'restarted': bool}


class ServerMemoryError(RuntimeError):
    """The model cannot fit in the SIE container even when it is empty."""


DEADLINE_MODELS = ("BAAI/bge-m3", "fastino/gliner2-large-v1")  # light, and resident in the local container


class RestartThrash(ServerMemoryError):
    """The container was restarted less than RESTART_MIN_GAP_S ago and `model` needs room again: a second
    restart would unload what the last one loaded. The caller uses Serverless for this model if it has an
    equivalent, otherwise `_make_room` waits out the gap."""


RESTART_MIN_GAP_S = float(os.environ.get("SIE_RESTART_MIN_GAP_S", "600"))
RESTART_STAMP = LOCK_PATH.parent / "last-restart"


def _since_restart() -> float:
    """Seconds since this project last restarted the container to make room (any process), or inf."""
    try:
        return time.time() - float(RESTART_STAMP.read_text())
    except (OSError, ValueError):
        return float("inf")


def is_heavy(model: str) -> bool:
    return model.startswith(HEAVY_PREFIXES)


_resident_seen: dict[str, float] = {}
RESIDENT_TTL_S = float(os.environ.get("SIE_RESIDENT_TTL_S", "30"))


def is_resident(model: str) -> bool:
    """Is `model` loaded in the server right now? Asked of the server itself (11 ms when idle): another
    process may have restarted it, or its idle evictor may have unloaded the model, so no process
    can know this from its own history. Unreachable server: not resident (the safe answer).
    Live mode: a "loaded" answer is trusted for RESIDENT_TTL_S and a question gets 1 s, not 3. A busy
    container (a PaddleOCR load, a restart) answers this GET slowly, and a live turn was seen waiting 7 s
    on two of them; a model evicted inside the window fails its call and `_retry` handles it."""
    live = sl.live_mode()
    if live and time.time() - _resident_seen.get(model, -1e9) < RESIDENT_TTL_S:
        return True
    try:
        r = httpx.get(f"{base_url()}/v1/models/{model}", timeout=1 if live else 3)
        ok = r.status_code == 200 and bool(r.json().get("loaded"))
    except (httpx.HTTPError, ValueError, OSError):
        return False
    if ok:
        _resident_seen[model] = time.time()
    else:
        _resident_seen.pop(model, None)
    return ok


def need_bytes(model: str) -> float:
    """What loading this model may add to the container: 0 if it is resident."""
    if is_resident(model):
        return 0.0
    for prefix, gb in NEED_GB.items():
        if model.startswith(prefix):
            return gb * GB
    return LIGHT_NEED_GB * GB


def server_memory() -> tuple[float, float] | None:
    """(used, limit) in bytes for the SIE container from its cgroup, or None if unreadable.
    `used` is anonymous plus kernel memory: page cache is reclaimable and does not cause OOM."""
    try:
        cid = subprocess.run(["docker", "inspect", "-f", "{{.Id}}", CONTAINER],
                             capture_output=True, text=True, timeout=10, check=True).stdout.strip()  # fmt: skip
        d = Path(f"/sys/fs/cgroup/system.slice/docker-{cid}.scope")
        limit = float((d / "memory.max").read_text())
        stat = dict(ln.split() for ln in (d / "memory.stat").read_text().splitlines())
        return float(stat["anon"]) + float(stat["kernel"]), limit
    except (OSError, subprocess.SubprocessError, KeyError, ValueError):
        return None


def fits(model: str) -> bool:
    mem = server_memory()
    return True if mem is None else mem[0] + need_bytes(model) + HEADROOM <= mem[1]


READY_S = 60.0  # a healthy restart answers in ~8 s; 60 s without an answer means it is stuck
RESTART_TRIES = 3
HANG_AFTER_S = 45.0  # in-flight calls and /healthz silent this long: the server is hung
WATCH_EVERY_S = 5.0
_inflight = 0
_inflight_lock = threading.Lock()
_watchdog_started = False


class ServerNotReady(RuntimeError):
    """The SIE container did not answer after several restarts."""


def healthy(timeout: float = 5.0) -> bool:
    try:
        httpx.get(f"{base_url()}/healthz", timeout=timeout).raise_for_status()
        return True
    except (httpx.HTTPError, OSError):
        return False


def wait_ready(wait_s: float = READY_S) -> bool:
    """True once /healthz and /v1/models both answer."""
    t0 = time.time()
    while time.time() - t0 < wait_s:
        try:
            httpx.get(f"{base_url()}/healthz", timeout=3).raise_for_status()
            httpx.get(f"{base_url()}/v1/models", timeout=5).raise_for_status()
            return True
        except (httpx.HTTPError, OSError):
            time.sleep(1)
    return False


def _refuse_if_live() -> None:
    from molbhav.sie import book

    live = book.live_active()
    if live and os.environ.get("SIE_RESTART_DURING_LIVE", "off") != "on":
        raise RestartRefused(f"{CONTAINER} is not restarted while live session(s) run: {[a['run_id'] for a in live]}")


def restart_server(wait_s: float = READY_S, tries: int = RESTART_TRIES) -> None:
    """Unload everything by restarting the SIE container (the server has no unload call, and its
    own memory monitor measures the host's RAM, not the container's limit). Weights stay on the
    volume, so models reload on demand. Waits for real readiness (/healthz and /v1/models) and, if
    the server does not answer within `wait_s` (once seen: a first-load deadlock), restarts it
    again, up to `tries` times, then raises ServerNotReady. Hold the lock exclusively when calling
    this unless recovering a hung server."""
    _refuse_if_live()
    for k in range(tries):
        print(f"[sie] restarting {CONTAINER} (attempt {k + 1}/{tries})", flush=True)
        subprocess.run(
            ["docker", "restart", CONTAINER], check=True, capture_output=True, timeout=120
        )
        if wait_ready(wait_s):
            return
    state = subprocess.run(["docker", "inspect", "-f", "{{.State.Status}}/{{.State.Health.Status}}", CONTAINER],
                           capture_output=True, text=True, check=False).stdout.strip()  # fmt: skip
    raise ServerNotReady(
        f"{CONTAINER} did not answer /healthz and /v1/models within {wait_s:.0f}s after {tries} "
        f"restarts (container state {state}). Check `docker logs {CONTAINER}`."
    )


def _watchdog(max_loops: int | None = None) -> None:
    """While any call is in flight, check /healthz; if it stays silent for HANG_AFTER_S the server
    is hung (nothing else will unblock the callers), so restart it. One process does this at a
    time (non-blocking flock). The blocked callers then fail with a connection error and `_retry`
    waits for readiness and tries again."""
    silent_since = None
    loops = 0
    while max_loops is None or loops < max_loops:
        loops += 1
        time.sleep(WATCH_EVERY_S)
        if _inflight <= 0:
            silent_since = None
            continue
        if healthy():
            silent_since = None
            continue
        silent_since = silent_since or time.time()
        if time.time() - silent_since < HANG_AFTER_S:
            continue
        LOCK_PATH.parent.mkdir(parents=True, exist_ok=True)
        with (LOCK_PATH.parent / "sie-recover.lock").open("a") as f:
            try:
                fcntl.flock(f, fcntl.LOCK_EX | fcntl.LOCK_NB)
            except BlockingIOError:
                continue  # another process is recovering it
            if not healthy():  # still hung after taking the lock
                print(
                    f"[sie] server silent for {HANG_AFTER_S:.0f}s with calls in flight: restarting",
                    flush=True,
                )
                try:
                    restart_server()
                except (ServerNotReady, RestartRefused, subprocess.SubprocessError) as e:
                    print(f"[sie] recovery failed: {e}", flush=True)
            fcntl.flock(f, fcntl.LOCK_UN)
        silent_since = None


def start_watchdog() -> None:
    global _watchdog_started
    if not _watchdog_started:
        _watchdog_started = True
        threading.Thread(target=_watchdog, daemon=True, name="sie-watchdog").start()


class LiveNotResident(RuntimeError):
    """Live mode: a light model is not loaded in the local container. The call does not wait for a load (or a
    restart): a background warm-up starts and the caller falls back (Serverless chat model, stand-in, or asks)."""


class RestartRefused(RuntimeError):
    """A live session is registered: the container is not restarted (it would evict the warm models mid-turn).
    Set SIE_RESTART_DURING_LIVE=on to override."""


_warming = threading.local()
_warm_started: dict[str, float] = {}


def _kick_warm(model: str) -> None:
    """Load `model` in the background (never a restart, never in the caller's thread)."""
    if time.time() - _warm_started.get(model, 0) < 60:
        return
    _warm_started[model] = time.time()

    def go() -> None:
        _warming.on = True
        try:
            from molbhav.sie.warm import _probe

            _probe(Sie(), model)
        except Exception as e:  # noqa: BLE001 - a failed warm-up is retried by the next call
            print(f"[sie] background warm-up of {model} failed: {type(e).__name__}", flush=True)

    threading.Thread(target=go, daemon=True, name=f"sie-warm-{model.split('/')[-1]}").start()


class LocalHeavyRefused(RuntimeError):
    """Live mode: a heavy model (whisper, OCR, docling) was asked for on the local container, which
    would restart it and evict the warm light set mid-session. Read the input another way (Serverless,
    or ask the supplier to type it); set SIE_LIVE_LOCAL_HEAVY=on to allow it anyway."""


def _wait_for_live_sessions() -> None:
    """A non-live process is about to restart the container (unload everything): wait until no live
    session runs, so a measurement can never take the warm models away from a live turn."""
    if sl.live_mode():
        return
    from molbhav.sie import book

    if book.live_active():
        print(
            "[sie] a live session is running: waiting before restarting the container", flush=True
        )
        book.checkpoint()


def _serverless_equivalent(model: str) -> bool:
    return sl.enabled() and sl.budget_ok() and (model in sl.route() or model in sl.LIVE_STANDIN)


def _make_room(model: str) -> None:
    """Called with the lock held exclusively: if `model` does not fit, unload everything; if it
    still does not fit on an empty server, refuse."""
    if fits(model):
        return
    _wait_for_live_sessions()
    gap = RESTART_MIN_GAP_S - _since_restart()
    if gap > 0:
        remote = _serverless_equivalent(model)
        print(
            f"[sie] {model} needs room but the container restarted {RESTART_MIN_GAP_S - gap:.0f}s ago: "
            + ("using Serverless for it" if remote else f"waiting {gap:.0f}s instead of a second restart"),
            flush=True,
        )
        if remote:
            raise RestartThrash(f"{model}: restart refused ({gap:.0f}s left of the {RESTART_MIN_GAP_S:.0f}s gap)")
        time.sleep(gap)
    restart_server()
    with contextlib.suppress(OSError):
        RESTART_STAMP.parent.mkdir(parents=True, exist_ok=True)
        RESTART_STAMP.write_text(str(time.time()))
    if not fits(model):
        mem = server_memory()
        free = f"{(mem[1] - mem[0]) / GB:.1f} GB free after a restart" if mem else "no room"
        raise ServerMemoryError(
            f"{model} needs ~{need_bytes(model) / GB:.1f} GB but the SIE container has {free}"
        )


def _flock(f, ex: bool, model: str | None, timeout_s: float) -> None:
    t0, last = time.time(), 0.0
    while True:
        try:
            fcntl.flock(f, (fcntl.LOCK_EX if ex else fcntl.LOCK_SH) | fcntl.LOCK_NB)
            return
        except BlockingIOError:
            if time.time() - t0 > timeout_s:
                raise TimeoutError(f"waited {timeout_s:.0f}s for {LOCK_PATH}") from None
            if time.time() - last > 30:
                print(
                    f"[sie] waiting for the SIE lock ({model}), {time.time() - t0:.0f}s", flush=True
                )
                last = time.time()
            time.sleep(1)


@contextlib.contextmanager
def sie_lock(model: str | None = None, *, exclusive: bool | None = None, timeout_s: float = 3600.0):
    """Reader/writer lock across every process on this machine, plus memory admission.

    A call to a model that is resident in the server (asked of the server, not guessed) takes the
    lock shared, so such calls run together. Anything that would load a model takes it exclusively
    and holds it through the call: whisper, PaddleOCR-VL and docling always (they are heavy), any
    other model when it is not resident. Inside the exclusive lock the memory is re-checked, since
    another process may have loaded or restarted things while this one waited; if the model would
    not fit, everything is unloaded first (restart), and the call is refused with
    ServerMemoryError if it does not fit even on an empty server. Re-entrant for a thread that
    already holds the lock exclusively (see `exclusive()`).
    """
    ex = is_heavy(model or "") if exclusive is None else exclusive
    if sl.live_mode() and model and exclusive is None:
        if ex and os.environ.get("SIE_LIVE_LOCAL_HEAVY", "off") != "on":
            raise LocalHeavyRefused(
                f"{model} would restart the local SIE container during a live session"
            )
        if not ex and is_resident(model):  # a resident light model: no lock, no queue behind anyone
            yield
            return
        if not ex and not getattr(_warming, "on", False):  # not loaded: never wait for a load or a restart
            _kick_warm(model)
            raise LiveNotResident(f"{model} is not loaded in the local container; warming it in the background")
    if not sl.live_mode() and not getattr(_held, "ex", 0):
        from molbhav.sie import book

        book.checkpoint()  # a live session runs: this call waits (before taking the lock), so a live call queues behind at most the call in flight
    if getattr(_held, "ex", 0):  # already exclusive (a batch hold): still make room for this model
        if model:
            _make_room(model)
        yield
        return
    LOCK_PATH.parent.mkdir(parents=True, exist_ok=True)
    with LOCK_PATH.open("a") as f:
        held_ex = False
        while True:
            if not ex:
                _flock(f, False, model, timeout_s)
                if is_resident(model or ""):  # a call to a resident model: shared, runs together
                    break
                fcntl.flock(f, fcntl.LOCK_UN)  # a load is coming: it must be alone and checked
            _flock(f, True, model, timeout_s)
            held_ex = True
            _lockinfo.load = not ex  # a shared-class call that had to load its model
            if exclusive is True and model is None:  # an explicit batch hold: no admission
                break
            if not is_resident(
                model or ""
            ):  # re-check inside the lock: another process may have loaded it
                _make_room(model or "")
            break
        if held_ex:
            _held.ex = 1
        try:
            yield
        finally:
            if held_ex:
                _held.ex = 0
            fcntl.flock(f, fcntl.LOCK_UN)


def exclusive(timeout_s: float = 3600.0):
    """Hold the lock exclusively for a whole batch (e.g. the read-cache fill pass)."""
    return sie_lock(None, exclusive=True, timeout_s=timeout_s)


_ctx: contextvars.ContextVar[dict | None] = contextvars.ContextVar("sie_usage_ctx", default=None)


@contextlib.contextmanager
def usage_context(msg_id: str | None = None, step: str | None = None, **extra):
    """Tag every SIE usage line made inside the block (this thread or task) with the message it is
    for and the pipeline step: `with usage_context(msg_id="M12", step="intent"): ...`. Steps the
    inspector knows: read, intent, extract, match, guard, screen. Nests; inner values win."""
    tags = {k: v for k, v in {"msg_id": msg_id, "step": step, **extra}.items() if v is not None}
    tok = _ctx.set({**(_ctx.get() or {}), **tags})
    try:
        yield
    finally:
        _ctx.reset(tok)


def step(name: str):
    """Decorator: usage lines made inside the function carry step=`name` (and the caller's msg_id)."""
    import functools

    def deco(fn):
        @functools.wraps(fn)
        def wrapper(*a, **kw):
            with usage_context(step=name):
                return fn(*a, **kw)

        return wrapper

    return deco


def run_tags() -> dict:
    """Which run, scenario, message and step this call belongs to (run and scenario from the agent's
    env vars; msg_id and step from `usage_context`)."""
    return {
        "run_id": os.environ.get("MOLBHAV_RUN_ID"),
        "scenario": os.environ.get("MOLBHAV_SCENARIO"),
        **(_ctx.get() or {}),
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


def usage_path() -> Path:
    """Where usage lines go: SIE_USAGE_PATH as it is NOW (a live session sets it after import, so
    bench/sie_usage.jsonl is never written in live mode), unless USAGE_PATH was set in code."""
    if USAGE_PATH != _IMPORT_USAGE_PATH:
        return USAGE_PATH
    return Path(os.environ.get("SIE_USAGE_PATH") or USAGE_PATH)


def _log(rec: dict) -> None:
    path = usage_path()
    path.parent.mkdir(parents=True, exist_ok=True)
    with _lock, path.open("a") as f:
        f.write(json.dumps(rec, sort_keys=True) + "\n")


def _credits(result: Any) -> int | None:
    items = result if isinstance(result, list) else [result]
    if not items:
        return None
    req = (items[0] or {}).get("request") or {}
    return req.get("credits_debited")


_INFLIGHT = {"n": 0}
_INFLIGHT_LOCK = threading.Lock()


@contextlib.contextmanager
def busy(count: bool = True):
    """Mark a read or extract call as in flight in this process (background evidence prefetch is not counted)."""
    if not count:
        yield
        return
    with _INFLIGHT_LOCK:
        _INFLIGHT["n"] += 1
    try:
        yield
    finally:
        with _INFLIGHT_LOCK:
            _INFLIGHT["n"] -= 1


def inflight() -> int:
    """Reads and extracts in flight in this process right now."""
    return _INFLIGHT["n"]


class Sie:
    def __init__(
        self,
        url: str | None = None,
        api_key: str | None = None,
        timeout_s: float = 600,
        remote: Any = None,
        local_only: bool = False,
    ):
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
        # Serverless routing: only when the local server is the base (not already Serverless), a key
        # exists, and it is not switched off. `remote` lets tests inject a mock.
        key = _load_dotenv_key()
        self._remote = remote
        if self._remote is None and not self.serverless and key and sl.enabled() and not local_only:
            self._remote = SIEClient(sl.SERVERLESS_URL, api_key=key, timeout_s=timeout_s)
        self._served = threading.local()  # how the last call was served, read by _meter

    # -- metering -----------------------------------------------------------------------------
    def _meter(self, call: str, model: str, n: int, t0: float, result: Any = None, **extra) -> None:
        credits = _credits(result) if result is not None else extra.pop("credits", None)
        served = getattr(self._served, "info", None) or {}
        remote = bool(served.get("serverless"))
        usd = None
        if not (self.serverless or remote):
            usd = 0.0
        elif credits is not None:
            usd = sl.usd(credits)
        if remote:
            extra["served_model"] = served.get("model")
        if "lock_wait_s" in served:  # latency_s = lock_wait_s + model_s (+ a little client time)
            extra["lock_wait_s"], extra["model_s"], extra["load"] = (
                served["lock_wait_s"], served["model_s"], served["load"],
            )  # fmt: skip
        if served.get("fallback"):
            extra["fallback"] = served["fallback"]
        self._served.info = None
        _log(
            {
                "ts": time.strftime("%Y-%m-%dT%H:%M:%S%z"),
                "call": call,
                "model": model,
                "items": n,
                "latency_s": round(time.time() - t0, 4),
                "base_url": sl.SERVERLESS_URL if remote else self.url,
                "serverless": self.serverless or remote,
                "credits_debited": credits,
                "est_cost_usd": usd,
                "cached": False,
                **run_tags(),
                **extra,
            }
        )

    def _remote_ok(self, model: str) -> bool:
        if self._remote is None or not sl.budget_ok():
            return False
        if model in sl.route():
            return True
        # live mode: a local model that is not loaded is stood in for by Serverless instead of waiting for a load
        return sl.live_mode() and model in sl.LIVE_STANDIN and not is_resident(model)

    def _remote_call(self, op: str, model: str, remote_model: str, args: tuple, kw: dict):
        """The Serverless call. A light model that is also resident locally (bge-m3, GLiNER2) gets a deadline
        (MOLBHAV_SERVERLESS_DEADLINE_S, default 3 s, 0 = off): past it the call is served locally instead. d2's basket run saw
        25-33 s medians on Serverless while the same models answered in 1 s locally and in other processes."""
        limit = float(os.environ.get("MOLBHAV_SERVERLESS_DEADLINE_S", "3"))
        if not limit or model not in DEADLINE_MODELS or not is_resident(model):
            return getattr(self._remote, op)(remote_model, *args, **kw)
        import concurrent.futures as cf

        ex = cf.ThreadPoolExecutor(1)
        fut = ex.submit(getattr(self._remote, op), remote_model, *args, **kw)
        try:
            return fut.result(timeout=limit)
        except cf.TimeoutError:
            raise TimeoutError(f"Serverless {remote_model} took more than {limit:g}s; served locally") from None
        finally:
            ex.shutdown(wait=False)

    def _do(self, op: str, model: str, *args, **kw):
        """Run one SDK call: on Serverless when routed (no local lock or memory admission, metered,
        recorded in the spend ledger), else on the local container under the lock. A failed
        Serverless call falls back to local for that call."""
        fallback = None
        if self._remote_ok(model):
            remote_model = sl.route().get(model) or sl.LIVE_STANDIN[model]
            try:
                res = self._remote_call(op, model, remote_model, args, kw)
                credits = _credits(res)
                sl.record(os.environ.get("MOLBHAV_RUN_ID") or "dev", remote_model, sl.usd(credits))
                self._served.info = {"serverless": True, "model": remote_model}
                return res
            except Exception as e:  # noqa: BLE001 - any Serverless failure falls back to local
                fallback = f"{type(e).__name__}: {e}"[:160]
        _lockinfo.load = False
        t_lock = time.time()
        try:
            with sie_lock(model):
                lock_wait = time.time() - t_lock  # waiting for other jobs, loading, memory admission
                t_call = time.time()
                res = self._retry(getattr(self._c, op), model, *args, **kw)
                model_s = time.time() - t_call
        except RestartThrash as e:
            if self._remote is None:
                raise
            remote_model = sl.route().get(model) or sl.LIVE_STANDIN[model]
            res = getattr(self._remote, op)(remote_model, *args, **kw)
            sl.record(os.environ.get("MOLBHAV_RUN_ID") or "dev", remote_model, sl.usd(_credits(res)))
            self._served.info = {"serverless": True, "model": remote_model, "fallback": f"RestartThrash: {e}"[:160]}
            return res
        info = {"serverless": False, "lock_wait_s": round(lock_wait, 3), "model_s": round(model_s, 3),
                "load": bool(getattr(_lockinfo, "load", False))}  # fmt: skip
        if fallback:
            info["fallback"] = fallback
        self._served.info = info
        return res

    def _chunked(self, op: str, model: str, items: list, **kw) -> tuple[list, int | None]:
        """Call in batches of BATCH items: the server's peak memory grows with the batch (40 short
        texts took the container to 11 GB). Returns (results in order, summed credits)."""
        out, credits = [], None
        for i in range(0, len(items), BATCH):
            res = self._do(op, model, items[i : i + BATCH], **kw)
            out.extend(res if isinstance(res, list) else [res])
            c = _credits(res)
            credits = (credits or 0) + c if c is not None else credits
        return out, credits

    def _retry(self, fn, *args, tries: int = 6, **kw):
        """The server evicts and reloads models under its memory cap; a call that lands while its
        model is (un)loading fails with a transient error: wait and retry those. A connection
        error (the server was restarted under us, by an unload or the watchdog) waits for
        readiness and retries too."""
        global _inflight
        start_watchdog()
        with _inflight_lock:
            _inflight += 1
        try:
            for k in range(tries):
                try:
                    return fn(*args, **kw)
                except Exception as e:
                    loading = re.search(r"unloading|is loading|MODEL_LOADING", str(e))
                    dropped = isinstance(e, (httpx.TransportError, ConnectionError)) or re.search(
                        r"Connection|ConnectError|ReadError|RemoteProtocol|reset by peer|refused",
                        type(e).__name__ + str(e),
                    )
                    if k == tries - 1 or not (loading or dropped):
                        raise
                    if dropped and not wait_ready(READY_S * 2):
                        raise ServerNotReady(
                            f"{CONTAINER} not answering after a dropped connection: {e}"
                        ) from e
                    time.sleep(2 if dropped else 10 * (k + 1))
        finally:
            with _inflight_lock:
                _inflight -= 1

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
        if single:
            res = self._do("encode", model, items, **kw)
            self._meter("encode", model, 1, t0, res)
        else:
            res, credits = self._chunked("encode", model, items, **kw)
            self._meter("encode", model, len(texts), t0, None, credits=credits)
        return res

    def score(self, model: str, query: str, texts: list[str], *, instruction=None):
        t0 = time.time()
        kw = {"instruction": instruction} if instruction else {}
        res = self._do(
            "score",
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
        with busy():
            if single:
                res = self._do("extract", model, items, **kw)
                self._meter("extract", model, 1, t0, res, labels=labels)
            else:
                res, credits = self._chunked("extract", model, items, **kw)
                self._meter("extract", model, len(texts), t0, None, credits=credits, labels=labels)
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
        with busy(tag != "evidence"):  # the background evidence prefetch yields to every other read, so it is not counted
            res = self._do("extract", model, Item(**item), **kw)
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
        remote = self._remote_ok(model)
        key = _load_dotenv_key() if remote else self.api_key
        headers = {"Authorization": f"Bearer {key}"} if key else {}
        r = httpx.post(
            f"{sl.SERVERLESS_URL if remote else self.url}/v1/chat/completions",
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
        if remote:
            cost = sl.usd(sl.chat_credits(out))
            sl.record(os.environ.get("MOLBHAV_RUN_ID") or "dev", model, cost)
            self._served.info = {"serverless": True, "model": sl.route().get(model, model)}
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
