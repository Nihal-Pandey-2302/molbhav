"""Spend ledger. One append-only file, `bench/spend.jsonl`, shared by every role.

HOW OTHER ROLES CALL IT
    from molbhav.eval import spend

    spend.check("claude-sonnet-5-5", est_in=20_000, est_out=2_000)   # before the call
    ...call the model...
    spend.record(run_id, "claude-sonnet-5-5", tokens_in=usage.input_tokens,
                 tokens_out=usage.output_tokens, cache_read=usage.cache_read_input_tokens,
                 cache_write=usage.cache_creation_input_tokens, label="negotiate:S03")

    spend.record_sie(run_id, "Qwen/Qwen3Guard-Gen-0.6B", usd=0.0004, calls=1)   # Serverless only

`check` raises `BudgetExceeded` if the running total plus the estimate would pass the cap. Wrap
every LLM call site in check/record, or use `spend.metered(...)` below. `record` never raises on
the cap (the money is already spent), it only logs. Local SIE calls cost nothing and need not be
recorded; SIE Serverless calls must be, because the stop point is $15 (the user set it 2026-12-14; post-freeze runs set SIE_STOP_USD=11) (`SIE_STOP_USD`).
`claude -p` (headless) runs are recorded with model "claude-cli": tokens logged, USD 0, because
they are not billed to the API credit.

CLI: `molbhav eval spend` prints totals by model and role label.

Rates: USD per million tokens from the project's recorded rates (2026-12-01). Not stated there, and
therefore ASSUMPTIONS: Haiku cache read = 10% of its input rate; cache writes = 1.25x input rate.
Both are labelled in each ledger line (`rates_assumed`). Update `RATES` when DECISIONS changes.

The ledger path is resolved from this file's location, not the working directory, so every role
writes to the same file. Appends are guarded by an advisory file lock, so the check-then-record
sequence of concurrent sessions can't interleave a torn line (two sessions can still both pass
`check` just before either records; the 10% margin between the $180 cap and the $200 credit is
what absorbs that).
"""

from __future__ import annotations

import fcntl
import json
import os
import threading
import time
from pathlib import Path

CAP_USD = 180.0
SIE_STOP_USD = float(
    os.environ.get("SIE_STOP_USD", "15")
)  # 15 (user, 2026-12-14); post-freeze runs set SIE_STOP_USD=11
DEFAULT_MODEL = "claude-sonnet-5-5"
CLI_MODEL = "claude-cli"
# model: (input, output, cache_read, cache_write), USD per MTok
RATES: dict[str, tuple[float, float, float, float]] = {
    "claude-opus-5-5": (4.0, 20.0, 0.20, 5.0),
    "claude-sonnet-5-5": (2.0, 10.0, 0.10, 2.5),
    "claude-haiku-5-5": (0.10, 0.50, 0.01, 0.125),
    "claude-fable-5-2": (8.0, 40.0, 0.80, 10.0),
}
ASSUMED = {"claude-haiku-5-5": "cache_read", "*": "cache_write"}
_ROOT = Path(__file__).resolve().parents[3]
LEDGER = Path(os.environ.get("MOLBHAV_SPEND_LEDGER", _ROOT / "bench" / "spend.jsonl"))


class BudgetExceeded(RuntimeError):
    pass


def cost_usd(
    model: str, tokens_in: int = 0, tokens_out: int = 0, cache_read: int = 0, cache_write: int = 0
) -> float:
    """`tokens_in` is uncached input only (the SDK's `input_tokens`); cache tokens are separate."""
    if model == CLI_MODEL:
        return 0.0
    if model not in RATES:
        raise KeyError(f"no rate for model {model!r}; add it to RATES from the recorded rates")
    ri, ro, rr, rw = RATES[model]
    return (tokens_in * ri + tokens_out * ro + cache_read * rr + cache_write * rw) / 1_000_000


def live_root() -> Path:
    """Where live sessions keep their files, outside the repo (coord decision 2026-12-13)."""
    return Path(os.environ.get("MOLBHAV_LIVE_DIR") or Path.home() / ".cache" / "molbhav" / "live")


def _extra_roots() -> list[Path]:
    """Other places a session may have put its own ledger: the repo's gitignored caches (world/cache holds
    simulated judge sessions), bench/cache (pinned worktrees), the sessions' scratch directories, and any
    path in MOLBHAV_SPEND_EXTRA_ROOTS (colon separated)."""
    if os.environ.get("MOLBHAV_SPEND_EXTRA", "on") == "off":  # tests
        return []
    extra = [_ROOT / "world" / "cache", _ROOT / "bench" / "cache", Path("/tmp/claude-1000")]
    extra += [Path(x) for x in os.environ.get("MOLBHAV_SPEND_EXTRA_ROOTS", "").split(":") if x]
    return [p for p in extra if p.is_dir()]


def ledgers() -> list[Path]:
    """Every ledger that counts against the cap: the committed measured-runs ledger, one `spend.jsonl` per
    live session under the live root, and any other `spend.jsonl` found under `_extra_roots()`. Files are
    de-duplicated by resolved path; identical lines found in two files are counted once (`entries`)."""
    seen: set[Path] = set()
    out: list[Path] = []

    def add(p: Path) -> None:
        r = p.resolve()
        if r not in seen:
            seen.add(r)
            out.append(p)

    add(LEDGER)
    root = live_root()
    if root.is_dir():
        for p in sorted(root.glob("*/spend.jsonl")):
            add(p)
    for r in _extra_roots():
        for p in sorted(r.rglob("spend.jsonl")):
            add(p)
    return out


def entries(ledger: Path | None = None) -> list[dict]:
    """One ledger if given, else all of `ledgers()`, identical lines counted once."""
    rows: list[dict] = []
    seen: set[str] = set()
    for p in [ledger] if ledger else ledgers():
        if p.exists():
            for x in p.read_text().splitlines():
                if not x.strip():
                    continue
                k = x.strip()
                if ledger is None and k in seen:
                    continue
                seen.add(k)
                try:
                    row = json.loads(k)
                except ValueError:
                    continue
                if (
                    isinstance(row, dict) and {"usd", "stream"} <= row.keys()
                ):  # a spend line, not a stray file
                    rows.append(row)
    return rows


def total(ledger: Path | None = None, stream: str | None = None) -> float:
    return sum(e["usd"] for e in entries(ledger) if stream is None or e["stream"] == stream)


# The cap checks run on every model call, so they read a cached running total instead of re-reading every
# ledger (33k+ lines, about 0.9 s). The cache lives `_TTL_S` seconds (MOLBHAV_SPEND_TTL, default 5; 0 = always
# re-read) and is topped up with this process's own appended records, so the cap can be under-counted only by what
# other processes spend inside one TTL window. `total()` itself stays exact (reports, alerts, tests).
_CACHE: dict[
    tuple[str, str | None], list
] = {}  # (ledger key, stream) -> [read at (monotonic), total, own appends]
_LOCK = threading.Lock()


def _ttl() -> float:
    try:
        return float(os.environ.get("MOLBHAV_SPEND_TTL", "5"))
    except ValueError:
        return 5.0


def fast_total(ledger: Path | None = None, stream: str | None = None) -> float:
    """`total()` through the short-TTL cache plus this process's own appends since the last read."""
    key = (str(ledger) if ledger else "*", stream)
    now = time.monotonic()
    with _LOCK:
        hit = _CACHE.get(key)
        if hit and now - hit[0] < _ttl():
            return hit[1] + hit[2]
    value = total(ledger, stream)  # outside the lock: slow
    with _LOCK:
        _CACHE[key] = [now, value, 0.0]
    return value


def _note_append(path: Path, line: dict) -> None:
    usd = float(line.get("usd") or 0.0)
    if not usd:
        return
    with _LOCK:
        for (lk, stream), hit in _CACHE.items():
            if (lk == "*" or lk == str(path)) and (stream is None or stream == line.get("stream")):
                hit[2] += usd


ALERTS_USD = (60.0, 120.0)  # tell the coordinator when the API total passes these


def alerts(ledger: Path | None = None) -> list[float]:
    t = total(ledger, "llm")
    return [a for a in ALERTS_USD if t >= a]


def _append(line: dict, ledger: Path | None) -> None:
    p = ledger or LEDGER
    p.parent.mkdir(parents=True, exist_ok=True)
    with p.open("a") as fh:
        fcntl.flock(fh, fcntl.LOCK_EX)
        fh.write(json.dumps(line, sort_keys=True, ensure_ascii=False) + "\n")
        fcntl.flock(fh, fcntl.LOCK_UN)
    _note_append(p, line)


def check(
    model: str,
    est_in: int = 0,
    est_out: int = 0,
    cache_read: int = 0,
    ledger: Path | None = None,
    cap: float = CAP_USD,
) -> float:
    """Raise BudgetExceeded if spent + this call's estimate passes the cap. Returns the estimate."""
    est = cost_usd(model, est_in, est_out, cache_read)
    spent = fast_total(ledger, "llm")
    if spent + est > cap:
        raise BudgetExceeded(
            f"refusing: spent ${spent:.2f} + estimate ${est:.2f} > cap ${cap:.2f} ({model})"
        )
    return est


def check_run(
    n_calls: int, est_per_call: float, ledger: Path | None = None, cap: float = CAP_USD
) -> float:
    """Gate for a whole batch (a scorer run): n_calls x est_per_call USD. Returns the estimate."""
    est = n_calls * est_per_call
    spent = fast_total(ledger, "llm")
    if spent + est > cap:
        raise BudgetExceeded(
            f"refusing to start: spent ${spent:.2f} + estimate ${est:.2f} "
            f"({n_calls} calls x ${est_per_call:.3f}) > cap ${cap:.2f}"
        )
    return est


def record(
    run_id: str,
    model: str,
    tokens_in: int = 0,
    tokens_out: int = 0,
    cache_read: int = 0,
    cache_write: int = 0,
    label: str = "",
    ledger: Path | None = None,
) -> float:
    """Append one LLM call. Returns USD. `label` says who/what, e.g. "sim:S03" or "agent:S03"."""
    usd = cost_usd(model, tokens_in, tokens_out, cache_read, cache_write)
    _append(
        {
            "ts": time.strftime("%Y-%m-%dT%H:%M:%S%z"),
            "stream": "llm",
            "run_id": run_id,
            "model": model,
            "label": label,
            "tokens_in": tokens_in,
            "tokens_out": tokens_out,
            "cache_read": cache_read,
            "cache_write": cache_write,
            "usd": round(usd, 6),
            "rates_assumed": [
                k
                for k in ("cache_read", "cache_write")
                if (ASSUMED.get(model) == k or ASSUMED["*"] == k)
                and (cache_read if k == "cache_read" else cache_write)
            ],
        },
        ledger,
    )
    return usd


def record_sie(
    run_id: str, model: str, usd: float, calls: int = 1, label: str = "", ledger: Path | None = None
) -> float:
    """Append one SIE Serverless charge (the metered client computes `usd` from the response)."""
    _append(
        {
            "ts": time.strftime("%Y-%m-%dT%H:%M:%S%z"),
            "stream": "sie",
            "run_id": run_id,
            "model": model,
            "label": label,
            "calls": calls,
            "usd": round(usd, 6),
        },
        ledger,
    )
    return usd


def sie_stop_reached(ledger: Path | None = None) -> bool:
    """True once SIE Serverless spend reaches the $15 stop-and-ask point."""
    return fast_total(ledger, "sie") >= SIE_STOP_USD


def usage_record(
    run_id: str, model: str, usage, label: str = "", ledger: Path | None = None
) -> float:
    """Record from an Anthropic SDK `usage` object, whatever cache fields it has."""
    g = lambda k: int(getattr(usage, k, 0) or 0)
    return record(
        run_id,
        model,
        g("input_tokens"),
        g("output_tokens"),
        g("cache_read_input_tokens"),
        g("cache_creation_input_tokens"),
        label,
        ledger,
    )


def status(ledger: Path | None = None) -> dict:
    by_model: dict[str, float] = {}
    by_label: dict[str, float] = {}
    for e in entries(ledger):
        by_model[e["model"]] = by_model.get(e["model"], 0.0) + e["usd"]
        lab = (e.get("label") or "").split(":")[0] or "unlabelled"
        by_label[lab] = by_label.get(lab, 0.0) + e["usd"]
    llm, sie = total(ledger, "llm"), total(ledger, "sie")
    return {
        "llm_usd": round(llm, 4),
        "llm_cap_usd": CAP_USD,
        "llm_remaining_usd": round(CAP_USD - llm, 4),
        "sie_serverless_usd": round(sie, 4),
        "sie_stop_usd": SIE_STOP_USD,
        "by_model": {k: round(v, 4) for k, v in sorted(by_model.items())},
        "by_label": {k: round(v, 4) for k, v in sorted(by_label.items())},
    }
