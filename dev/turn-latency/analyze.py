"""Per-turn latency of the LLM side from rehearsal run dirs (read-only: run.db `timings` events, spend.jsonl, sie_usage.jsonl).
Usage: uv run python dev/turn-latency/analyze.py <rehearse dir>... > dev/turn-latency/out.json   (text table on stderr)
For each stage: turns that ran it, seconds (median/p95/max, sum), share of turn time. Serial vs parallel: `union` is the wall
time with at least one stage running, `stage_sum` the sum of stage seconds, so stage_sum-union is what overlap already saves;
`tail_serial` is the time after the last overlap, i.e. the stages that ran strictly one after another. Cache hit rate is
cache_read / (tokens_in + cache_read + cache_write) over the LLM rows of spend.jsonl, per label."""
import glob
import json
import sqlite3
import statistics as st
import sys
from collections import defaultdict
from pathlib import Path

STAGES = ["read", "directed", "intent", "extract", "match", "join_intent", "lock_wait", "draft", "claim_check", "guard", "decide"]


def pct(xs, q):
    xs = sorted(xs)
    return xs[min(len(xs) - 1, int(round(q * (len(xs) - 1))))] if xs else None


def union(iv):
    iv = sorted(iv)
    tot, end = 0.0, None
    for a, b in iv:
        if end is None or a > end:
            tot += b - a
            end = b
        elif b > end:
            tot += b - end
            end = b
    return tot


def main(dirs):
    stage = defaultdict(list)
    turns = []
    llm = defaultdict(lambda: defaultdict(float))
    sie = defaultdict(list)
    runs = 0
    for d in dirs:
        for p in sorted(glob.glob(str(Path(d).expanduser() / "live-*" / "run.db"))):
            runs += 1
            c = sqlite3.connect(f"file:{p}?mode=ro", uri=True)
            for (body,) in c.execute("select body from events where kind='timings' order by id"):
                b = json.loads(body)
                if "turn_s" not in b:
                    continue
                spans = b.get("spans") or []
                work = [(s[1], s[2]) for s in spans if s[2] - s[1] > 0.005]
                for name, a, z in spans:
                    stage[name].append(z - a)
                u = union(work)
                ssum = sum(z - a for a, z in work)
                last_start = max((a for a, z in work), default=0)
                turns.append({"kind": b.get("kind"), "turn_s": b["turn_s"], "wait_supplier": b.get("wait_supplier", 0), "union": u,
                              "stage_sum": ssum, "overlap_saved": ssum - u, "serial_tail": sum(z - a for a, z in work if a >= sorted(work)[0][1]) if work else 0})
            c.close()
            base = Path(p).parent
            for f in (base / "spend.jsonl",):
                if f.exists():
                    for line in f.read_text().splitlines():
                        r = json.loads(line)
                        k = (r.get("stream"), "sim" if str(r.get("label", "")).startswith("sim:") else r.get("label"), r.get("model"))
                        for f2 in ("tokens_in", "tokens_out", "cache_read", "cache_write", "usd"):
                            llm[k][f2] += r.get(f2, 0) or 0
                        llm[k]["calls"] += 1
            f = base / "sie_usage.jsonl"
            if f.exists():
                for line in f.read_text().splitlines():
                    r = json.loads(line)
                    if r.get("latency_s") is not None:
                        sie[(r.get("step") or r.get("call") or "?", (r.get("model") or "")[:32])].append(r["latency_s"])
    out = {"runs": runs, "turns": len(turns), "stages": {}, "turn_s": {}, "llm": {}, "sie_calls": {}}
    ts = [t["turn_s"] for t in turns]
    out["turn_s"] = {"median": st.median(ts), "p95": pct(ts, .95), "max": max(ts), "sum": sum(ts)} if ts else {}
    for k in ("wait_supplier", "union", "stage_sum", "overlap_saved"):
        v = [t[k] for t in turns]
        out["turn_s"][k + "_median"] = st.median(v) if v else None
    for name in STAGES:
        v = stage.get(name, [])
        run = [x for x in v if x > 0.005]
        out["stages"][name] = {"turns": len(v), "ran": len(run), "median": st.median(run) if run else 0, "p95": pct(run, .95) or 0,
                               "max": max(run) if run else 0, "sum": sum(run), "share_of_turn_time": sum(run) / sum(ts) if ts else None}
    for k, v in llm.items():
        tin, cr, cw = v["tokens_in"], v["cache_read"], v["cache_write"]
        out["llm"]["|".join(str(x) for x in k)] = {"calls": v["calls"], "tokens_in": tin, "tokens_out": v["tokens_out"], "cache_read": cr,
                                                    "cache_write": cw, "cache_hit_rate": cr / (tin + cr + cw) if (tin + cr + cw) else None, "usd": round(v["usd"], 4)}
    for k, v in sie.items():
        out["sie_calls"]["|".join(k)] = {"calls": len(v), "median_s": st.median(v), "p95_s": pct(v, .95), "sum_s": sum(v)}
    json.dump(out, sys.stdout, indent=1)
    print(f"{runs} runs, {len(turns)} turns, turn median {out['turn_s'].get('median', 0):.1f}s p95 {out['turn_s'].get('p95', 0):.1f}s", file=sys.stderr)
    for n, s in out["stages"].items():
        print(f"  {n:12s} ran {s['ran']:3d}/{s['turns']:3d} median {s['median']:.2f} p95 {s['p95']:.2f} max {s['max']:.2f} sum {s['sum']:.1f}", file=sys.stderr)


if __name__ == "__main__":
    main(sys.argv[1:] or [str(Path.home() / ".cache/molbhav/rehearse/20261215-1851")])
