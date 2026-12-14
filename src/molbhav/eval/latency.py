"""Latency profile of a run, by phase, measured from outside the agent.

`molbhav eval latency-run -- <molbhav run args>` runs the normal `molbhav run` in this process with
`subprocess.run` timed for the `claude -p` calls (classified as agent or simulator by the calling
module), writes the events to <results>/<run_id>/latency-events.jsonl, and `molbhav eval latency
<run_id>` joins them with the run's audit log (turn boundaries) and the SIE usage log (model
latencies) into a table. No agent code is changed or patched on disk.

A *turn* here is the time between two consecutive `decision` audit events of a run: one inbound
message handled (reading, extraction, rules, drafting, claim check, guard) plus the simulated
supplier's reply that follows. Audit timestamps have one-second resolution."""

from __future__ import annotations

import itertools
import json
import statistics
import subprocess
import time
import traceback
from datetime import datetime
from pathlib import Path

ROOT = Path(__file__).resolve().parents[3]
RESULTS = ROOT / "bench" / "results"
SIE_LOG = ROOT / "bench" / "sie_usage.jsonl"


def _caller(stack: list[traceback.FrameSummary]) -> str:
    for fr in reversed(stack):
        f = fr.filename
        if "/molbhav/sim/" in f or "/molbhav/world/" in f:
            return "simulator"
        if "/molbhav/negotiate/" in f or "/molbhav/agent/" in f or "/molbhav/intake/" in f:
            return "agent"
    return "other"


def argv_run_id(argv: list[str]) -> str:
    return argv[argv.index("--run-id") + 1] if "--run-id" in argv else "latency-run"


def run_probed(argv: list[str], run_id: str) -> int:
    from molbhav.cli import main

    events: list[dict] = []
    real = subprocess.run

    def timed(cmd, *a, **kw):
        is_claude = isinstance(cmd, list | tuple) and cmd and str(cmd[0]).endswith("claude")
        t0, w0 = time.time(), time.perf_counter()
        try:
            return real(cmd, *a, **kw)
        finally:
            if is_claude:
                events.append(
                    {
                        "kind": "llm",
                        "who": _caller(traceback.extract_stack()[:-1]),
                        "start": t0,
                        "dur": round(time.perf_counter() - w0, 3),
                    }
                )

    subprocess.run = timed  # type: ignore[assignment]
    t_start = time.time()
    try:
        code = main(argv)
    finally:
        subprocess.run = real  # type: ignore[assignment]
        out = RESULTS / run_id
        out.mkdir(parents=True, exist_ok=True)
        with (out / "latency-events.jsonl").open("w") as fh:
            fh.write(
                json.dumps({"kind": "run", "start": t_start, "end": time.time(), "argv": argv})
                + "\n"
            )
            for e in events:
                fh.write(json.dumps(e) + "\n")
    return int(code or 0)


def _ts(s: str) -> float:
    return datetime.fromisoformat(s).timestamp()


def load(run_id: str, results: Path = RESULTS, sie_log: Path = SIE_LOG) -> dict:
    base = results / run_id
    ev = [json.loads(x) for x in (base / "latency-events.jsonl").read_text().splitlines()]
    run = ev[0]
    llm = [e for e in ev[1:] if e["kind"] == "llm"]
    sie = []
    if sie_log.exists():
        for line in sie_log.read_text().splitlines():
            try:
                r = json.loads(line)
            except json.JSONDecodeError:
                continue
            t = _ts(r["ts"])  # logged at completion
            if run["start"] <= t <= run["end"] + 1:
                lat = r.get("latency_s") or 0.0
                sie.append(
                    {
                        "kind": "sie",
                        "model": r["model"],
                        "call": r["call"],
                        "cached": bool(r.get("cached")),
                        "dur": lat,
                        "start": t - lat,
                        "input": r.get("input"),
                    }
                )
    audit = []
    for d in sorted(p for p in base.iterdir() if p.is_dir()):
        ap = d / "audit.jsonl"
        if ap.exists():
            audit += [json.loads(x) for x in ap.read_text().splitlines()]
    return {"run": run, "llm": llm, "sie": sie, "audit": audit}


def _within(events: list[dict], a: float, b: float) -> list[dict]:
    return [e for e in events if a <= e["start"] + e["dur"] <= b + 1]


def turns(data: dict) -> list[dict]:
    dec = sorted(_ts(a["ts"]) for a in data["audit"] if a["tool"] == "decision")
    bounds = [data["run"]["start"], *dec]
    out = []
    for a, b in itertools.pairwise(bounds):
        llm = _within(data["llm"], a, b)
        sie = [e for e in _within(data["sie"], a, b) if not e["cached"]]
        t = {
            "length_s": round(b - a, 1),
            "agent_llm_s": round(sum(e["dur"] for e in llm if e["who"] == "agent"), 1),
            "sim_llm_s": round(sum(e["dur"] for e in llm if e["who"] == "simulator"), 1),
            "sie_s": round(sum(e["dur"] for e in sie), 1),
            "llm_calls": len(llm),
            "sie_calls": len(sie),
        }
        t["other_s"] = round(
            max(0.0, t["length_s"] - t["agent_llm_s"] - t["sim_llm_s"] - t["sie_s"]), 1
        )
        out.append(t)
    return out


def report(run_id: str, results: Path = RESULTS, sie_log: Path = SIE_LOG) -> str:
    d = load(run_id, results, sie_log)
    ts = turns(d)
    wall = d["run"]["end"] - d["run"]["start"]
    agent_calls = [e for e in d["llm"] if e["who"] == "agent"]
    sim_calls = [e for e in d["llm"] if e["who"] == "simulator"]
    sie_real = [e for e in d["sie"] if not e["cached"]]
    L = [
        f"# Latency profile: {run_id}",
        "",
        (
            "Generated by `molbhav eval latency`; do not edit. Timed from outside the agent "
            "(`subprocess.run` for `claude -p`, SIE usage log by time window). `other` is wall time "
            "not covered by any timed call."
        ),
        "",
        (
            f"Wall time of the run: {wall:.0f} s. Agent `claude -p` calls: {len(agent_calls)}, "
            f"{sum(e['dur'] for e in agent_calls):.0f} s. Simulated suppliers' `claude -p` calls: "
            f"{len(sim_calls)}, {sum(e['dur'] for e in sim_calls):.0f} s. SIE calls not served from "
            f"the read cache: {len(sie_real)}, {sum(e['dur'] for e in sie_real):.0f} s; served from the "
            f"cache: {len(d['sie']) - len(sie_real)}."
        ),
        "",
    ]
    if ts:
        L += [
            "## Turns (interval between consecutive decisions)",
            "",
            "| # | length s | agent LLM s | simulator LLM s | SIE s | other s | LLM calls | SIE calls |",
            "|---|---|---|---|---|---|---|---|",
        ]
        for i, t in enumerate(ts, 1):
            L.append(
                f"| {i} | {t['length_s']} | {t['agent_llm_s']} | {t['sim_llm_s']} | {t['sie_s']} "
                f"| {t['other_s']} | {t['llm_calls']} | {t['sie_calls']} |"
            )
        lens = [t["length_s"] for t in ts]
        own = [t["length_s"] - t["sim_llm_s"] for t in ts]
        L += [
            "",
            (
                f"Median turn {statistics.median(lens):.1f} s; median without the simulated "
                f"supplier's own reply {statistics.median(own):.1f} s; slowest {max(lens):.1f} s."
            ),
            "",
        ]
    by_model: dict[str, list[float]] = {}
    for e in sie_real:
        by_model.setdefault(f"{e['model']} ({e['call']})", []).append(e["dur"])
    if by_model:
        L += [
            "## SIE calls by model (not from the cache)",
            "",
            "| model | calls | total s | median s | max s |",
            "|---|---|---|---|---|",
        ]
        for m, v in sorted(by_model.items(), key=lambda kv: -sum(kv[1])):
            L.append(
                f"| {m} | {len(v)} | {sum(v):.1f} | {statistics.median(v):.1f} | {max(v):.1f} |"
            )
        L.append("")
    if agent_calls:
        slow = sorted((e["dur"] for e in agent_calls), reverse=True)[:5]
        L += ["## Slowest agent `claude -p` calls", "", ", ".join(f"{x:.1f} s" for x in slow), ""]
    return "\n".join(L)


AGENT_NOTE = ROOT / "coord" / "inbox" / "coord" / "done" / "20261214-0140-agent-fa3-runs.md"


def fe1_summary(
    old_run: str = "lat-demo1", results: Path = RESULTS, note: Path = AGENT_NOTE
) -> str:
    """FE1: the old path's wall time by phase from the run's own timings (agent's `timings` in
    run.json), what can and cannot be known about waiting, and the new live path beside it with the
    figures taken from agent's note (a different setup, not re-measured here)."""
    import re

    scen = next(p for p in sorted((results / old_run).iterdir()) if p.is_dir())
    run = json.loads((scen / "run.json").read_text())
    t = run["timings"]
    ph = t["phases"]
    wall = run["wall_s"]
    order = sorted(ph.items(), key=lambda kv: -kv[1]["total_s"])
    steady = {k: v["median_s"] * v["n"] for k, v in ph.items()}
    outliers = {k: v["total_s"] - steady[k] for k, v in ph.items()}
    big = sum(v["max_s"] for k, v in ph.items() if k in ("extract", "intent", "match"))
    L = [
        "# FE1 latency profile (2026-12-13)",
        "",
        (
            "Generated by `molbhav.eval.latency.fe1_summary`; do not edit. Sources: "
            f"`bench/results/{old_run}/{scen.name}/run.json` (`timings`, written by agent's engine), "
            f"`bench/results/{old_run}/LATENCY.md` (external probe), the agent's FA3 run note of 2026-12-14 01:40 "
            "(the new path, as agent reported it)."
        ),
        "",
        "## Old path: demo 1, text only, `full`, `claude -p`, local SIE, one run",
        "",
        (
            f"Wall time {wall:.0f} s, {run['rounds']} rounds, commit `{run['code_commit'][:7]}`, deal ready for "
            f"approval. Turn time (supplier wait excluded): median {t['turn_s']['median']:.1f} s, worst "
            f"{t['turn_s']['max']:.0f} s, total {t['turn_s']['total']:.0f} s over {t['turns']} turns."
        ),
        "",
        "| phase | calls | total s | share of turn time | median s | longest call s | total if every call took the median |",
        "|---|---|---|---|---|---|---|",
    ]
    for k, v in order:
        L.append(
            f"| {k} | {v['n']} | {v['total_s']:.0f} | {100 * v['total_s'] / t['turn_s']['total']:.0f}% "
            f"| {v['median_s']:.1f} | {v['max_s']:.0f} | {steady[k]:.0f} |"
        )
    L += [
        "",
        (
            f"The three longest single calls (extract, intent, match) add up to {big:.0f} s of the "
            f"{t['turn_s']['total']:.0f} s of turn time, and the worst turn took "
            f"{t['turn_s']['max']:.0f} s. If every call had taken its phase median the turns would have "
            f"totalled about {sum(steady.values()):.0f} s; the other "
            f"{t['turn_s']['total'] - sum(steady.values()):.0f} s sits in {sum(1 for v in outliers.values() if v > 5)} "
            "phases' outlier calls."
        ),
        "",
        "### Waiting versus work: what can and cannot be known for this run",
        "",
        (
            "- The slow calls are the SIE calls (`extract` with gliner2, `intent` with gliclass, `match` with the "
            "reranker). `claude -p` itself was not the problem: the agent's 16 `claude -p` calls took "
            "104 s in total, median about 6.5 s (the CLI's fixed start-up and API round trip)."
        ),
        (
            "- A slow SIE call is one of three things: a model load (cold or after eviction), a wait on the "
            "container lock because another job held it, or real inference. This run's SIE usage lines carry "
            "no `lock_wait_s` or load field, so the split **cannot be recovered**; only the totals above are known."
        ),
        (
            "- What is known from outside: another SIE job (sie's label_variants) ran on the same container "
            "during the worst turn. The SIE usage log window for this run holds 60 gliclass and 14 gliner2 calls "
            "against the 8 intents, 5 guards and 8 extractions this run made, so most of the log lines in the "
            "window belong to that other job. For that reason `LATENCY.md`'s per-model SIE totals (which "
            "overlap and exceed the wall time) are an upper bound and not this run's work."
        ),
        (
            "- The machine was also busy (load average 10 to 20: a test suite, the SIE server and agent's live "
            "workers), so even the median calls are slower than on an idle laptop."
        ),
        "",
    ]
    txt = note.read_text() if note.exists() else ""
    m_wall = re.search(r"(\d+) s wall", txt)
    m_med = re.search(r"Median text turn \*\*([\d.]+) s\*\*, max ([\d.]+) s", txt)
    m_ph = re.findall(r"(intent|guard|extract|match|draft|supplier reply) ([\d.]+) s", txt)
    L += [
        "## New path: live session, Anthropic API, as agent reported (FA3)",
        "",
        (
            "Measured by `agent` on a different setup: typed request, `molbhav.agent.live`, 3 simulated suppliers "
            "(haiku, text only), the Anthropic API instead of `claude -p`, SIE as it was at that moment. "
            "Not the same scenario, not the same machine load, not re-measured by `eval` yet; "
            "the figures are read from that note."
        ),
    ]
    if m_wall and m_med:
        L += [
            "",
            (
                f"- Wall time {m_wall.group(1)} s; median text turn {m_med.group(1)} s, longest "
                f"{m_med.group(2)} s (turn = read, intent, extract, match, decide, draft, claim check, guard; "
                "supplier wait excluded)."
            ),
            "- Medians by phase: " + ", ".join(f"{a} {b} s" for a, b in m_ph) + ".",
        ]
    L += [
        "",
        "## Reading the two side by side",
        "",
        (
            f"The old path's median turn was {t['turn_s']['median']:.1f} s against a 20 s target; the new "
            f"path's reported median turn is {m_med.group(1) if m_med else 'n/a'} s. The difference is not a clean "
            "before and after: it mixes the API in place of `claude -p`, the concurrency inside a turn, "
            "an unshared container and a different scenario. `eval` repeats the profile on the same scenario "
            "after FA4 and FS1 for that."
        ),
    ]
    return "\n".join(L) + "\n"
