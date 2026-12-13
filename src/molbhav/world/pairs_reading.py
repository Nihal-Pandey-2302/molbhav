"""Slot-8 analysis: paired reading of judge-driver arms (FW30 format).

    uv run python -m molbhav.world.pairs_reading --a world/cache/fw30/final-r2 world/cache/fw30/final-r3 \\
        --b world/cache/fw30/gskip-r1 world/cache/fw30/gskip-r2 --label-a final --label-b gskip --out world/results/fw30-slot8

Per arm folder: turn seconds p50/p95/max (the driver's own measure, findings.json `turn_s_all`) and the agent-side
`timings` audit lines joined to the `cascade` audit lines by msg_id. Pools the folders of each side, then gives the
difference B-A in p50 and p95 with a cluster bootstrap 95% CI (seeded; whole sessions are resampled, pooled across runs). By-path split: gemma (cascade answered by Gemma), after_doubt
(frontier after the cascade doubted Gemma: ungrounded, rate_disagrees, hedge...), direct (frontier by input kind:
voice, photo). Also reports the cascade's `gemma_dropped` field names and `text_chars` per turn (what sie needs).
"""

from __future__ import annotations

import argparse
import collections
import glob
import json
import random
import re
import sqlite3
from pathlib import Path


def pct(v: list[float], p: float) -> float | None:
    """The judge driver's method (judge_driver.py summary): sorted[min(n-1, int(p*n))]. Used everywhere, so the
    figures are comparable with the findings.json and SUMMARY.md rows."""
    if not v:
        return None
    v = sorted(v)
    return round(v[min(len(v) - 1, int(p * len(v)))], 2)


def stats(v: list[float]) -> dict:
    return {"n": len(v), "p50": pct(v, 0.5), "p95": pct(v, 0.95), "max": round(max(v), 2) if v else None}


def driver_sessions(folder: Path) -> list[list[float]]:
    """Per session: the driver's own per-turn seconds (findings.turn_s_all)."""
    out: list[list[float]] = []
    for p in sorted(folder.glob("session-*.json")):
        f = json.loads(p.read_text()).get("findings") or {}
        out.append(list(f.get("turn_s_all", [])) if isinstance(f, dict) else [])
    return out


def agent_turns(folder: Path) -> list[dict]:
    """One row per supplier text/PDF/voice/photo turn: msg_id, seconds, path, reasons, gemma_dropped, text_chars."""
    rows = []
    for db in sorted(glob.glob(str(folder / "live/live-*/run.db"))):
        c = sqlite3.connect(db)
        casc, tim, grd = {}, {}, {}
        for tool, body in c.execute("select tool, body from audit where tool in ('cascade','timings','grounding')"):
            a = json.loads(body).get("args", {})
            {"cascade": casc, "timings": tim, "grounding": grd}[tool][a.get("msg_id")] = (a, json.loads(body).get("result_digest", ""))
        for mid, (a, digest) in tim.items():
            m = re.search(r"turn ([\d.]+)s", digest or "")
            if not m:
                continue
            ca = dict(casc.get(mid, ({}, ""))[0])
            g = grd.get(mid, ({}, ""))[0]
            if not ca and g.get("cascade"):  # runs before the persisted `cascade` line: read it from the grounding line
                ca = {**g["cascade"], "gemma_dropped": sorted({str(d).rsplit(":", 1)[-1] for d in g.get("dropped") or []})}
            by, reasons = ca.get("answered_by"), ca.get("reasons", [])
            if by == "gemma":
                path = "gemma"
            elif any(str(r).startswith("path:") for r in reasons) or (by is None and a.get("kind") in ("voice", "photo")):
                path = "direct"
            elif by == "frontier":
                path = "after_doubt"
            else:
                path = "no_cascade_record"
            rows.append({"msg_id": mid, "s": float(m.group(1)), "path": path, "reasons": reasons, "kind": a.get("kind"),
                         "gemma_dropped": ca.get("gemma_dropped"), "text_chars": ca.get("text_chars")})
    return rows


def boot_diff(a: list[list[float]], b: list[list[float]], q: float, n: int = 4000, seed: int = 7) -> dict:
    """Cluster bootstrap: draw whole sessions with replacement (pooled across runs of a side), difference B-A in the
    q-percentile of all turns of the drawn sessions."""
    a, b = [x for x in a if x], [x for x in b if x]
    if len(a) < 3 or len(b) < 3:
        return {"diff": None, "lo": None, "hi": None}
    rnd = random.Random(seed)
    flat = lambda ss: [t for x in ss for t in x]
    ds = []
    for _ in range(n):
        ra = flat(a[rnd.randrange(len(a))] for _ in a)
        rb = flat(b[rnd.randrange(len(b))] for _ in b)
        ds.append(pct(rb, q) - pct(ra, q))
    ds.sort()
    return {"diff": round(pct(flat(b), q) - pct(flat(a), q), 2), "lo": round(ds[int(0.025 * n)], 2),
            "hi": round(ds[int(0.975 * n)], 2)}


def side(folders: list[str]) -> dict:
    per, sess, rows = {}, [], []
    for f in folders:
        d = Path(f)
        ss = driver_sessions(d)
        r = agent_turns(d)
        per[d.name] = {"driver_turn_s": stats([t for x in ss for t in x]), "agent_turns": len(r), "sessions": len(ss)}
        sess += ss
        rows += r
    paths = {}
    for k in ("gemma", "after_doubt", "direct", "no_cascade_record"):
        v = [x["s"] for x in rows if x["path"] == k]
        if v:
            paths[k] = stats(v)
    dropped = collections.Counter(f for x in rows for f in (x["gemma_dropped"] or []))
    chars = [x["text_chars"] for x in rows if x["text_chars"] is not None]
    return {"per_arm": per, "driver_sessions": sess, "pooled": stats([t for x in sess for t in x]), "by_path": paths,
            "gemma_dropped": dict(dropped.most_common()), "text_chars": stats(chars) if chars else None,
            "rows": rows}


def main() -> None:
    ap = argparse.ArgumentParser()
    ap.add_argument("--a", nargs="+", required=True)
    ap.add_argument("--b", nargs="+", required=True)
    ap.add_argument("--label-a", default="A")
    ap.add_argument("--label-b", default="B")
    ap.add_argument("--out", help="folder for reading.md and reading.json")
    x = ap.parse_args()
    A, B = side(x.a), side(x.b)
    diff = {q: boot_diff(A["driver_sessions"], B["driver_sessions"], p) for q, p in (("p50", 0.5), ("p95", 0.95))}
    res = {x.label_a: {k: v for k, v in A.items() if k != "driver_sessions"},
           x.label_b: {k: v for k, v in B.items() if k != "driver_sessions"}, "difference_b_minus_a": diff}
    md = [f"# Paired reading: {x.label_a} vs {x.label_b}", ""]
    for lab, S in ((x.label_a, A), (x.label_b, B)):
        md += [f"## {lab}", "", "| arm folder | turns | p50 | p95 | max |", "|---|---|---|---|---|"]
        for n, d in S["per_arm"].items():
            t = d["driver_turn_s"]
            md.append(f"| {n} | {t['n']} | {t['p50']} | {t['p95']} | {t['max']} |")
        t = S["pooled"]
        md += [f"| **pooled** | {t['n']} | {t['p50']} | {t['p95']} | {t['max']} |", "",
               "By path (agent-side turn seconds): " + "; ".join(f"{k} n={v['n']} p50 {v['p50']} p95 {v['p95']}"
                                                                for k, v in S["by_path"].items()), "",
               f"gemma_dropped (field names): {S['gemma_dropped'] or 'none'}; text_chars: {S['text_chars']}", ""]
    md += [f"## Difference {x.label_b} minus {x.label_a} (seconds, cluster bootstrap 95% CI, whole sessions resampled with replacement, pooled across runs, 4000 resamples, seed 7)", "",
           "| | diff | CI low | CI high |", "|---|---|---|---|"]
    for q, d in diff.items():
        md.append(f"| {q} | {d['diff']} | {d['lo']} | {d['hi']} |")
    md += ["", "Percentile method everywhere: the judge driver's, sorted[min(n-1, int(p*n))], so figures match findings.json and SUMMARY.md. With few sessions per side the interval is wide; it is an interval, not a test."]
    text = "\n".join(md) + "\n"
    if x.out:
        o = Path(x.out)
        o.mkdir(parents=True, exist_ok=True)
        (o / "reading.md").write_text(text)
        (o / "reading.json").write_text(json.dumps(res, indent=1, ensure_ascii=False))
    print(text)


if __name__ == "__main__":
    main()
