"""Live judges' round: where does a supplier's photo, voice note or PDF get read, and what is the wait with N judges at once?

Facts from the code (`client.Sie._do`, `serverless.route`, `serverless.enabled`):
- In live mode (MOLBHAV_SIE_MODE=live or a registered live process) Whisper, PaddleOCR/LightOnOCR and Docling go to Serverless, in parallel,
  with no local lock; a failed Serverless call may NOT fall back to the local heavy model (`LocalHeavyRefused`), the read errors instead.
- Outside live mode, or once the Serverless stop is reached, the same read runs on the local container under an exclusive lock: one at a time,
  tens of seconds each. That is the queue five judges would meet.
`reads_route()` reports which of the two applies right now (a preflight check: a final that starts in the wrong mode is found before judges
arrive); `simulate()` is a mock of N simultaneous reads, with latencies drawn from the measured Serverless and local samples in
bench/sie_usage.jsonl, for the expected wait per read.
Run: uv run python -m molbhav.sie.live_round [--judges 5] [--trials 2000]  -> bench/results/live-round-routing-<date>/{results.json,SUMMARY.md}
"""

from __future__ import annotations

import json
import random
import sys
from datetime import date
from pathlib import Path

READ_MODELS = {
    "voice": "openai/whisper-large-v3-turbo",
    "photo": "PaddlePaddle/PaddleOCR-VL-1.5",
    "pdf": "docling",
}


def reads_route() -> dict[str, str]:
    """Per read kind: "serverless" (parallel, metered) or "local" (exclusive lock, one at a time) as of now."""
    from molbhav.sie import serverless as sl

    on = sl.enabled() and sl.budget_ok()
    routed = sl.route()
    out = {}
    for kind, model in READ_MODELS.items():
        hit = any(k.startswith(model) or v.startswith(model) for k, v in routed.items())
        out[kind] = "serverless" if on and hit else "local"
    return out


def check_routing() -> list[str]:
    """Problems that would put a judge's read on the local queue; empty = all reads go to Serverless."""
    import os

    from molbhav.sie import serverless as sl

    bad = []
    if not sl.enabled():
        bad.append("Serverless routing is off (MOLBHAV_SIE_MODE=live is not set for this process)")
    if not os.environ.get("SIE_API_KEY") and not _has_key():
        bad.append("no SIE_API_KEY: reads cannot go to Serverless")
    if not sl.budget_ok():
        bad.append("the Serverless stop is reached: reads fall back to the local queue or fail")
    for kind, where in reads_route().items():
        if where == "local" and not bad:
            bad.append(f"{kind} reads would run on the local container")
    return bad


def _has_key() -> bool:
    try:
        from molbhav.sie import client as c

        return bool(c._load_dotenv_key())
    except Exception:  # noqa: BLE001
        return False


def samples(path: Path = Path("bench/sie_usage.jsonl"), since: str = "2026-12-14") -> dict[str, dict[str, list[float]]]:
    """{kind: {"serverless": [...], "local": [...]}} latencies (s) of uncached read calls."""
    out: dict[str, dict[str, list[float]]] = {k: {"serverless": [], "local": []} for k in READ_MODELS}
    for line in path.open():
        try:
            x = json.loads(line)
        except ValueError:
            continue
        if x.get("call") != "extract" or x.get("cached") or x.get("ts", "") < since or x.get("latency_s") is None:
            continue
        m = x.get("model", "")
        for kind, model in READ_MODELS.items():
            if m.startswith(model):
                out[kind]["serverless" if x.get("serverless") else "local"].append(float(x["latency_s"]))
    return out


def pct(v: list[float], p: float) -> float:
    v = sorted(v)
    return round(v[min(len(v) - 1, int(p * len(v)))], 2) if v else 0.0


def simulate(judges: int, trials: int, s: dict, mix=(("photo", 0.5), ("voice", 0.4), ("pdf", 0.1)), seed: int = 7, draw=None) -> dict:
    """N judges each send one read at t=0. Serverless: reads run in parallel, each draws its own latency. Local: one at a time (exclusive
    lock), in arrival order, each draws a latency from the local samples. Returns p50/p95/max of the time until each read is visible."""
    rng = random.Random(seed)
    kinds = [k for k, _ in mix]
    weights = [w for _, w in mix]
    res: dict[str, list[float]] = {"serverless": [], "local": []}
    for _ in range(trials):
        batch = rng.choices(kinds, weights, k=judges)
        res["serverless"] += [rng.choice(s[k]["serverless"]) for k in batch]
        t = 0.0
        for k in batch:
            t += rng.choice(s[k]["local"])
            res["local"].append(t)
    return {w: {"n": len(v), "p50": pct(v, 0.5), "p95": pct(v, 0.95), "max": round(max(v), 1)} for w, v in res.items()}


def main(argv: list[str]) -> int:
    judges = int(argv[argv.index("--judges") + 1]) if "--judges" in argv else 5
    trials = int(argv[argv.index("--trials") + 1]) if "--trials" in argv else 2000
    s = samples()
    out = Path(f"bench/results/live-round-routing-{date.today().isoformat()}")
    out.mkdir(parents=True, exist_ok=True)
    sim = {str(n): simulate(n, trials, s) for n in (1, 3, judges)}
    counts = {k: {w: len(v) for w, v in d.items()} for k, d in s.items()}
    (out / "results.json").write_text(json.dumps({"samples": counts, "simulation": sim, "judges": judges, "trials": trials}, indent=1))
    L = ["# Live round: time until a judge's read is visible, N at once", "",
         "Mock, no SIE calls. Latencies are drawn from the measured read calls in `bench/sie_usage.jsonl` (counts in `results.json`). Mix: half photos, "  # noqa: ISC004 CI lint: behaviour-neutral, 2026-12-19
         "40% voice, 10% PDF; every judge sends at the same instant (worst case). `serverless` = live mode (parallel); `local` = what the same reads "
         "would meet on the local container's exclusive one-at-a-time lock (seconds until the read is visible, queue included). Excludes the agent's "
         "extract/match/draft after the read. Limit: the Serverless samples come from mostly one-at-a-time calls, so five at once is not modelled as slower; the "
         "text-turn concurrency run (`bench/results/sie-concurrency-2026-12-13/SUMMARY.md`) saw p90 rise by a third at five sessions and no errors.", "", "| judges at once | path | reads | p50 s | p95 s | max s |", "|---|---|---|---|---|---|"]
    for n, r in sim.items():
        for w in ("serverless", "local"):
            L.append(f"| {n} | {w} | {r[w]['n']} | {r[w]['p50']} | {r[w]['p95']} | {r[w]['max']} |")
    L += ["", "What this means: in live mode the local queue never holds a read; `check_routing()` (run at final start) names any condition that would put "  # noqa: ISC004 CI lint: behaviour-neutral, 2026-12-19
          "reads on it (live mode off, no key, Serverless stop reached). The Serverless tail is what remains: cold replicas and capacity retries."]
    (out / "SUMMARY.md").write_text("\n".join(L) + "\n")
    print((out / "SUMMARY.md").read_text())
    return 0


if __name__ == "__main__":
    raise SystemExit(main(sys.argv[1:]))
