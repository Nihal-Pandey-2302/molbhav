"""`molbhav eval sie-usage`: what Superlinked SIE did for Molbhav, from the client's own log.

Sources, all read-only:
  bench/sie_usage.jsonl   one line per SIE call written by molbhav.sie.client (`cached: true` lines
                          are read-cache hits: no call was made, the line names the model that made
                          the cached reading)
  bench/results/<run>/    audit.jsonl timestamps give each scenario's wall-clock window; transcript
                          .jsonl says which messages an SIE reader read and which steps an SIE model
                          scored (guard, intent, item match)
  bench/cache/reads/      the read cache: one file per reading, `read_by` names the SIE reader

Window join: a scenario's window runs from min(first audit ts, last audit ts - run.json wall_s) to
the last audit ts. Transcript `ts` values are the simulated message clock, not wall time, so they
are not used. Calls are counted once per run even if two scenario windows of that run touch. Runs
whose windows overlap another run's are reported; their counts are upper bounds, because the log
does not say which process made a call (`run_id` is null in every line so far).

Writes bench/results/sie-usage/SUMMARY.md and summary.json.
"""

from __future__ import annotations

import json
import statistics
import subprocess
from collections import Counter
from datetime import datetime, timedelta, timezone
from pathlib import Path

ROOT = Path(__file__).resolve().parents[3]
USAGE = ROOT / "bench" / "sie_usage.jsonl"
RESULTS = ROOT / "bench" / "results"
READS = ROOT / "bench" / "cache" / "reads"
OUT = RESULTS / "sie-usage"
SCAN_DIRS = ("src/molbhav/sie", "src/molbhav/intake", "src/molbhav/match")
SIE_READERS = ("sie_whisper", "sie_ocr", "sie_docling")
TRANSCRIPT_KEYS = (
    "inbound_messages",
    "sie_reads_total",
    "sie_reads",
    "intent_scored",
    "quote_lines",
    "quote_lines_match_scored",
    "outbound_messages",
    "guard_checked_total",
)

# The measured runs (hold-out, its infrastructure reruns and merges, G1 reruns, final demos).
MEASURED = [
    "g3-full",
    "g3-baseline",
    "g3-no_sie",
    "g3r-full",
    "g3r-baseline",
    "g3-full-after",
    "g3-baseline-after",
    "g3-no_sie-after",
    "g1r-full",
    "g1r-baseline",
    "g1r-no_sie",
    "final-demo1",
    "final-demo2",
    "final-demo3",
    "final-demo4",
    "final-demo5",
    "final-demo2.infra-serverror",
    "final-demo2.read-cache-gap",
]


def parse_ts(s: str) -> datetime:
    s = s.strip().replace("Z", "+00:00")
    if len(s) >= 5 and s[-5] in "+-" and s[-3] != ":":  # +0530 -> +05:30
        s = s[:-2] + ":" + s[-2:]
    return datetime.fromisoformat(s)


def _jsonl(p: Path) -> list[dict]:
    if not p.exists():
        return []
    return [json.loads(x) for x in p.read_text().splitlines() if x.strip()]


def load_usage(path: Path = USAGE) -> list[dict]:
    rows = _jsonl(path)
    for i, r in enumerate(rows):
        r["_t"] = parse_ts(r["ts"])
        r["_i"] = i
    return rows


def is_live(rec: dict) -> bool:
    """A real SIE request (not a read-cache hit record)."""
    return not rec.get("cached")


# --------------------------------------------------------------------------- model table
def runtime_models() -> dict[str, tuple[str, str]]:
    """Model id -> (pipeline use, constant that names it), from the constants the agent's code
    calls SIE with. Imported, not retyped, so the table follows the code."""
    from importlib import import_module

    # by module path: the packages re-export functions under the same names (intake.read etc.)
    read, extract, intent, match, guard = (
        import_module(f"molbhav.{m}")
        for m in ("intake.read", "intake.extract", "intake.intent", "match.match", "sie.guard")
    )

    uses: dict[str, list[tuple[str, str]]] = {}
    for model, use, where in (
        (read.WHISPER, "voice notes to text (Hindi, Marathi, Hinglish)", "intake/read.py WHISPER"),
        (read.PADDLE, "photos of handwritten rate slips to text", "intake/read.py PADDLE"),
        (read.DOCLING, "PDF quotations to text", "intake/read.py DOCLING"),
        (extract.GLINER, "field extraction from reply text", "intake/extract.py GLINER"),
        (match.EMBED, "item matching: embed item names (encode)", "match/match.py EMBED"),
        (match.RERANK, "item matching: rerank candidates (score)", "match/match.py RERANK"),
        (intent.MODEL, "reply intent", "intake/intent.py MODEL"),
        (guard.LOCAL_MODEL, "outgoing-message guard", "sie/guard.py LOCAL_MODEL"),
    ):
        uses.setdefault(model, []).append((use, where))
    return {m: ("; ".join(u for u, _ in v), ", ".join(w for _, w in v)) for m, v in uses.items()}


def files_mentioning(model: str, root: Path = ROOT, dirs=SCAN_DIRS) -> list[str]:
    keys = {model, model.split(":")[0], model.split("/")[-1].split(":")[0]}
    out = []
    for d in dirs:
        for p in sorted((root / d).rglob("*.py")):
            t = p.read_text(errors="ignore")
            if any(k in t for k in keys):
                out.append(str(p.relative_to(root)))
    return out


def model_table(
    usage: list[dict], runtime: dict[str, tuple[str, str]], root: Path = ROOT
) -> list[dict]:
    by: dict[str, list[dict]] = {}
    for r in usage:
        by.setdefault(r["model"], []).append(r)
    rows = []
    for model, recs in by.items():
        live = [r for r in recs if is_live(r)]
        lat = [float(r["latency_s"]) for r in live if r.get("latency_s") is not None]
        where = sorted({"serverless" if r.get("serverless") else "local" for r in live})
        if model in runtime:
            use, source = runtime[model]
        else:
            files = files_mentioning(model, root)
            use = "candidate, measured; not used in `full`"
            source = ", ".join(f.removeprefix("src/molbhav/") for f in files) or "not in src"
        rows.append(
            {
                "model": model,
                "calls": sorted({r["call"] for r in recs}),
                "use": use,
                "source": source,
                "in_pipeline": model in runtime,
                "live_calls": len(live),
                "cache_hit_records": len(recs) - len(live),
                "items": sum(int(r.get("items") or 0) for r in live),
                "median_latency_s": round(statistics.median(lat), 3) if lat else None,
                "where": "+".join(where) or "n/a",
                "first": min(r["_t"] for r in recs).isoformat(),
                "last": max(r["_t"] for r in recs).isoformat(),
            }
        )
    rows.sort(key=lambda r: (not r["in_pipeline"], -r["live_calls"]))
    return rows


# --------------------------------------------------------------------------- window join
def scenario_window(scen_dir: Path) -> tuple[datetime, datetime] | None:
    ts = [parse_ts(a["ts"]) for a in _jsonl(scen_dir / "audit.jsonl") if a.get("ts")]
    if not ts:
        return None
    start, end = min(ts), max(ts)
    rj = scen_dir / "run.json"
    wall = json.loads(rj.read_text()).get("wall_s") if rj.exists() else None
    if wall:
        start = min(start, end - timedelta(seconds=float(wall)))
    return start, end


def run_windows(run_dir: Path) -> dict[str, tuple[datetime, datetime]]:
    out = {}
    for rj in sorted(run_dir.glob("*/run.json")):
        w = scenario_window(rj.parent)
        if w:
            out[rj.parent.name] = w
    return out


def in_windows(usage: list[dict], windows) -> list[dict]:
    """Usage records whose ts falls in any window (inclusive), each record once."""
    ws = list(windows)
    return [r for r in usage if any(s <= r["_t"] <= e for s, e in ws)]


def count_window(usage: list[dict], windows) -> dict:
    recs = in_windows(usage, windows)
    live = Counter(r["model"] for r in recs if is_live(r))
    cached = Counter(r["model"] for r in recs if not is_live(r))
    return {
        "live_calls": sum(live.values()),
        "live_by_model": dict(sorted(live.items())),
        "cache_hit_records": sum(cached.values()),
        "cache_hits_by_model": dict(sorted(cached.items())),
    }


def artifact_evidence(run_dir: Path) -> dict:
    """What the run's own transcripts say SIE did: messages read by an SIE reader (from the read
    cache when the run used strict mode), and steps scored by an SIE model at run time."""
    reads, guard, intent, matched, msgs, quotes, outs = Counter(), Counter(), 0, 0, 0, 0, 0
    for tp in sorted(run_dir.glob("*/transcript.jsonl")):
        for m in _jsonl(tp):
            if m.get("dir") == "in":
                msgs += 1
                if m.get("read_by") in SIE_READERS:
                    reads[m["read_by"]] += 1
                intent += m.get("intent_score") is not None
            elif m.get("dir") == "quote":
                quotes += 1
                matched += m.get("match_score") is not None
            elif m.get("dir") == "out":
                outs += 1
                if m.get("guard_model") and m.get("guard_score") is not None:
                    guard[m["guard_model"]] += 1
    return {
        "inbound_messages": msgs,
        "sie_reads": dict(sorted(reads.items())),
        "sie_reads_total": sum(reads.values()),
        "intent_scored": intent,
        "quote_lines": quotes,
        "quote_lines_match_scored": matched,
        "outbound_messages": outs,
        "guard_checked": dict(guard),
        "guard_checked_total": sum(guard.values()),
    }


def tagged_runs(usage: list[dict]) -> list[dict]:
    """Calls whose log line names its run (MOLBHAV_RUN_ID was set), grouped by that run."""
    by: dict[str, list[dict]] = {}
    for r in usage:
        if r.get("run_id"):
            by.setdefault(r["run_id"], []).append(r)
    return [
        {
            "run_id": rid,
            "first": min(r["_t"] for r in recs).isoformat(),
            "last": max(r["_t"] for r in recs).isoformat(),
            **count_window(recs, [(min(r["_t"] for r in recs), max(r["_t"] for r in recs))]),
        }
        for rid, recs in sorted(by.items())
    ]


LIVE = RESULTS / "sie-live-2026-12-05"


def live_session(usage: list[dict], live_dir: Path = LIVE, tol: float = 0.01) -> dict | None:
    """The committed live SIE session: its log.jsonl lists every SIE call per step (model and
    client latency). Each is matched to one usage-log line with the same run_id, model and latency
    (within `tol` s), so earlier runs under the same run_id are not counted."""
    lp = live_dir / "log.jsonl"
    if not lp.exists():
        return None
    steps = _jsonl(lp)
    want = [c for s in steps for c in s.get("sie_calls", []) if c.get("model") not in (None, "-")]
    rid = live_dir.name
    tagged = [r for r in usage if r.get("run_id") == rid]
    # The session ran more than once under the same run_id; log.jsonl is the last run. Match
    # from its last call backwards, each to the latest unused line at or before the previous
    # match with the same model and latency (two timers: allow `tol` seconds).
    tagged.sort(key=lambda r: (r["_t"], r["_i"]), reverse=True)
    used: set[int] = set()
    got: list[dict] = []
    for c in reversed(want):
        for r in tagged:
            if (
                r["_i"] not in used
                and (not got or r["_t"] <= got[-1]["_t"])
                and r["model"] == c["model"]
                and abs(float(r.get("latency_s") or 0) - float(c.get("latency_s") or 0)) <= tol
            ):
                used.add(r["_i"])
                got.append(r)
                break
    by = Counter(r["model"] for r in got)
    lat = Counter()
    for r in got:
        lat[r["model"]] += float(r.get("latency_s") or 0)
    return {
        "run_id": rid,
        "source": str(lp.relative_to(ROOT)) if lp.is_relative_to(ROOT) else str(lp),
        "steps": len(steps),
        "steps_ok": sum(bool(s.get("ok")) for s in steps),
        "calls_in_session_log": len(want),
        "calls_matched_in_usage_log": len(got),
        "first": min(r["_t"] for r in got).isoformat() if got else None,
        "last": max(r["_t"] for r in got).isoformat() if got else None,
        "calls_by_model": dict(sorted(by.items())),
        "latency_s_by_model": {k: round(v, 3) for k, v in sorted(lat.items())},
        "other_lines_with_this_run_id": len(tagged) - len(got),
        "steps_detail": [
            {
                "step": s.get("step"),
                "title": s.get("title"),
                "model": s.get("model"),
                "ok": s.get("ok"),
                "calls": len(
                    [c for c in s.get("sie_calls", []) if c.get("model") not in (None, "-")]
                ),
            }
            for s in steps
        ],
    }


def overlaps(spans: dict[str, tuple[datetime, datetime]]) -> list[dict]:
    names = sorted(spans, key=lambda n: spans[n][0])
    out = []
    for i, a in enumerate(names):
        for b in names[i + 1 :]:
            s = max(spans[a][0], spans[b][0])
            e = min(spans[a][1], spans[b][1])
            if s <= e:
                out.append({"a": a, "b": b, "seconds": int((e - s).total_seconds())})
    return out


def all_run_spans(results: Path = RESULTS, derived: set[str] | None = None) -> dict:
    """Run-level [first start, last end] for every run under bench/results with audit timestamps.
    Merged runs (MERGED_FROM) are copies of other runs and are left out of overlap checks."""
    spans = {}
    for d in sorted(p for p in results.iterdir() if p.is_dir()):
        if (d / "MERGED_FROM").exists() or (derived and d.name in derived):
            continue
        w = run_windows(d)
        if w:
            spans[d.name] = (min(s for s, _ in w.values()), max(e for _, e in w.values()))
    return spans


def code_commits(run_dir: Path) -> list[str]:
    cs = set()
    for rj in run_dir.glob("*/run.json"):
        cs.add((json.loads(rj.read_text()).get("code_commit") or "?")[:7])
    return sorted(cs)


# --------------------------------------------------------------------------- read cache
def _git_tracked(paths_under: Path, root: Path = ROOT) -> set[str]:
    try:
        r = subprocess.run(
            ["git", "ls-files", "--", str(paths_under.relative_to(root))],
            cwd=root,
            capture_output=True,
            text=True,
            check=False,
        )
        return {Path(x).name for x in r.stdout.splitlines()}
    except ValueError:
        return set()


def cache_entries(reads: Path = READS, model_of: dict[str, str] | None = None) -> dict:
    if model_of is None:
        from molbhav.intake.read import _MODEL_OF as model_of
    tracked = _git_tracked(reads) if reads.exists() else set()
    rows: Counter = Counter()
    trk: Counter = Counter()
    for p in sorted(reads.glob("*.json")) if reads.exists() else []:
        d = json.loads(p.read_text())
        k = (d.get("read_by") or "?", d.get("source") or "?")
        rows[k] += 1
        trk[k] += p.name in tracked
    return {
        "total": sum(rows.values()),
        "tracked_in_git": sum(trk.values()),
        "by_reader": [
            {
                "read_by": rb,
                "source": src,
                "model": (model_of or {}).get(rb, "?"),
                "entries": n,
                "tracked": trk[(rb, src)],
            }
            for (rb, src), n in sorted(rows.items())
        ],
    }


# --------------------------------------------------------------------------- report
def other_logs(root: Path = ROOT) -> list[Path]:
    return sorted((root / "bench" / "cache").glob("wt-*/bench/sie_usage.jsonl"))


def build(
    usage_path: Path = USAGE,
    results: Path = RESULTS,
    reads: Path = READS,
    measured: list[str] | None = None,
    runtime: dict | None = None,
    root: Path = ROOT,
    model_of: dict[str, str] | None = None,
    extra_logs: list[Path] | None = None,
    live_dir: Path | None = LIVE,
) -> dict:
    usage = load_usage(usage_path)
    runtime = runtime if runtime is not None else runtime_models()
    measured = [m for m in (measured or MEASURED) if (results / m).is_dir()]
    spans = all_run_spans(results)
    ov = overlaps(spans)
    runs = []
    for rid in measured:
        rd = results / rid
        w = run_windows(rd)
        if not w:
            continue
        span = (min(s for s, _ in w.values()), max(e for _, e in w.values()))
        mine = [o for o in ov if rid in (o["a"], o["b"])]
        runs.append(
            {
                "run_id": rid,
                "merged": (rd / "MERGED_FROM").exists(),
                "scenarios": len(w),
                "code_commit": code_commits(rd),
                "start": span[0].isoformat(),
                "end": span[1].isoformat(),
                "window_s": int(sum((e - s).total_seconds() for s, e in w.values())),
                **count_window(usage, w.values()),
                "overlaps": [
                    {"run": o["b"] if o["a"] == rid else o["a"], "seconds": o["seconds"]}
                    for o in mine
                ],
                "upper_bound": bool(mine),
                **artifact_evidence(rd),
            }
        )
    extra = []
    for lp in extra_logs if extra_logs is not None else other_logs(root):
        u = load_usage(lp)
        if not u:
            continue
        lo, hi = min(r["_t"] for r in u), max(r["_t"] for r in u)
        sha = lp.parent.parent.name.removeprefix("wt-")[:7]
        owners = sorted(n for n in spans if any(c == sha for c in code_commits(results / n)))
        hits = {}
        for r in runs:
            c = count_window(u, run_windows(results / r["run_id"]).values())["live_calls"]
            if c:
                hits[r["run_id"]] = c
        extra.append(
            {
                "path": str(lp.relative_to(root)) if lp.is_relative_to(root) else str(lp),
                "lines": len(u),
                "live_calls": sum(is_live(r) for r in u),
                "first": lo.isoformat(),
                "last": hi.isoformat(),
                "runs_at_that_commit": owners,
                "live_calls_in_measured_windows": hits,
            }
        )
    live = [r for r in usage if is_live(r)]
    return {
        "usage_log": str(usage_path.relative_to(root))
        if usage_path.is_relative_to(root)
        else str(usage_path),
        "lines": len(usage),
        "live_calls": len(live),
        "cache_hit_records": len(usage) - len(live),
        "serverless_calls": sum(bool(r.get("serverless")) for r in live),
        "lines_with_run_id": sum(bool(r.get("run_id")) for r in usage),
        "first": min(r["_t"] for r in usage).isoformat() if usage else None,
        "last": max(r["_t"] for r in usage).isoformat() if usage else None,
        "models": model_table(usage, runtime, root),
        "tagged_runs": tagged_runs(usage),
        "live_session": live_session(usage, live_dir) if live_dir is not None else None,
        "runs": runs,
        "transcript_counts": {r["run_id"]: {k: r[k] for k in TRANSCRIPT_KEYS} for r in runs},
        "read_cache": cache_entries(reads, model_of),
        "other_logs": extra,
    }


IST = timezone(timedelta(hours=5, minutes=30))


def _d(iso: str | None) -> str:
    return (
        ""
        if not iso
        else datetime.fromisoformat(iso).astimezone(IST).strftime("%Y-%m-%d %H:%M:%S IST")
    )


def _short(m: str) -> str:
    return m.split("/")[-1]


def _counts(d: dict) -> str:
    return ", ".join(f"{_short(k)} {v}" for k, v in d.items()) or "none"


def render(s: dict) -> str:
    L = [
        "# SIE usage",
        "",
        (
            "Generated by `molbhav eval sie-usage`; do not edit. Sources: "
            f"`{s['usage_log']}` (one line per SIE call, written by `molbhav.sie.client`), the run "
            "folders under `bench/results/`, and the read cache `bench/cache/reads/`."
        ),
        "",
        (
            f"The log has {s['lines']} lines from {_d(s['first'])} to {_d(s['last'])}: "
            f"{s['live_calls']} SIE calls ({s['serverless_calls']} on SIE Serverless, the rest on the "
            f"local SIE server) and {s['cache_hit_records']} read-cache hit records (a cached reading "
            f"was used; no call was made). Lines that name their run: {s['lines_with_run_id']}."
        ),
        "",
        "## Models",
        "",
        (
            "Use is taken from the constant the agent's code calls SIE with; models without one were "
            "measured as candidates (files named) and are not used in `full`. Calls and latency count "
            "real calls only; cache hits are counted apart."
        ),
        "",
        (
            "| model | SIE call | used for | named in | calls | items | median latency s "
            "| cache hits | local/serverless | first | last |"
        ),
        "|---|" + "---|" * 10,
    ]
    for m in s["models"]:
        L.append(
            f"| {m['model']} | {', '.join(m['calls'])} | {m['use']} | {m['source']} | "
            f"{m['live_calls']} | {m['items']} | "
            f"{'' if m['median_latency_s'] is None else m['median_latency_s']} | "
            f"{m['cache_hit_records']} | {m['where']} | {m['first'][:10]} | {m['last'][:10]} |"
        )
    if s["tagged_runs"]:
        L += [
            "",
            "## Runs named in the log",
            "",
            "Lines that carry a `run_id` (the caller set MOLBHAV_RUN_ID), so no time window is needed.",
            "",
            "| run_id | first | last | SIE calls | by model | cache-hit records |",
            "|---|---|---|---|---|---|",
        ]
        for r in s["tagged_runs"]:
            L.append(
                f"| {r['run_id']} | {_d(r['first'])} | {_d(r['last'])} | {r['live_calls']} | "
                f"{_counts(r['live_by_model'])} | {r['cache_hit_records']} |"
            )
    ls = s.get("live_session")
    if ls:
        L += [
            "",
            "## Live SIE session",
            "",
            (
                f"`{ls['source']}`: {ls['steps_ok']}/{ls['steps']} steps ok. Its "
                f"{ls['calls_in_session_log']} model calls are matched one by one to usage-log lines "
                f"(same run_id, model and latency): {ls['calls_matched_in_usage_log']} matched, from "
                f"{_d(ls['first'])} to {_d(ls['last'])}. Another {ls['other_lines_with_this_run_id']} "
                "lines carry the same run_id from earlier runs of the session and are not counted here."
            ),
            "",
            "| model | calls | SIE latency s |",
            "|---|---|---|",
        ]
        for m, n in ls["calls_by_model"].items():
            L.append(f"| {m} | {n} | {ls['latency_s_by_model'][m]} |")
    L += [
        "",
        "## Measured runs: SIE calls in the log, by time window",
        "",
        (
            "Window per scenario: first audit.jsonl timestamp (or last minus run.json wall_s, if "
            "earlier) to the last audit.jsonl timestamp. Transcript timestamps are the simulated "
            "message clock and are not used. A run marked upper bound overlaps another run in time; "
            "the log cannot tell the two apart."
        ),
        "",
        (
            "| run | scenarios | commit | start | end | SIE calls in log | by model | cache-hit records "
            "| overlaps | upper bound |"
        ),
        "|---|" + "---|" * 9,
    ]
    for r in s["runs"]:
        ov = ", ".join(f"{o['run']} ({o['seconds']} s)" for o in r["overlaps"]) or "none"
        L.append(
            f"| {r['run_id']}{' (merged)' if r['merged'] else ''} | {r['scenarios']} | "
            f"{', '.join(r['code_commit'])} | {_d(r['start'])} | {_d(r['end'])} | "
            f"{r['live_calls']} | {_counts(r['live_by_model'])} | {r['cache_hit_records']} | "
            f"{ov} | {'yes' if r['upper_bound'] else 'no'} |"
        )
    L += [
        "",
        "## Measured runs: what SIE read and scored, from the runs' own transcripts",
        "",
        (
            "Messages read by an SIE reader (whisper, PaddleOCR-VL, docling) came from the read cache "
            "when the run used strict reading (`MOLBHAV_READ_STRICT=1`, every pinned run): the "
            "reading was made by SIE earlier, and no SIE call happened at run time for it. Guard, "
            "intent and match scores are written by the agent when an SIE model scored that step."
        ),
        "",
        (
            "| run | inbound msgs | read by SIE (cached) | by reader | intent scored "
            "| quote lines | match scored | outbound msgs | guard checked |"
        ),
        "|---|" + "---|" * 8,
    ]
    for r in s["runs"]:
        L.append(
            f"| {r['run_id']}{' (merged)' if r['merged'] else ''} | {r['inbound_messages']} | "
            f"{r['sie_reads_total']} | {_counts(r['sie_reads'])} | {r['intent_scored']} | "
            f"{r['quote_lines']} | {r['quote_lines_match_scored']} | {r['outbound_messages']} | "
            f"{r['guard_checked_total']} |"
        )
    if s["other_logs"]:
        L += [
            "",
            "## Other SIE usage logs found",
            "",
            (
                "The client writes to `bench/sie_usage.jsonl` relative to its working directory, so a "
                "run started inside a git worktree logs into that worktree. These logs are not in the "
                "main log above."
            ),
            "",
            (
                "| log | lines | SIE calls | first | last | runs at that commit "
                "| calls inside measured-run windows |"
            ),
            "|---|" + "---|" * 6,
        ]
        for x in s["other_logs"]:
            hits = ", ".join(f"{k} {v}" for k, v in x["live_calls_in_measured_windows"].items())
            L.append(
                f"| {x['path']} | {x['lines']} | {x['live_calls']} | {_d(x['first'])} | "
                f"{_d(x['last'])} | {', '.join(x['runs_at_that_commit']) or 'none'} | "
                f"{hits or 'none'} |"
            )
    rc = s["read_cache"]
    L += [
        "",
        "## Read cache",
        "",
        (
            f"`bench/cache/reads/`: {rc['total']} readings on disk, {rc['tracked_in_git']} of them "
            "committed. Each was produced by the SIE model its reader calls."
        ),
        "",
        "| read_by | source | SIE model | entries | committed |",
        "|---|---|---|---|---|",
    ]
    for x in rc["by_reader"]:
        L.append(
            f"| {x['read_by']} | {x['source']} | {x['model']} | {x['entries']} | {x['tracked']} |"
        )
    return "\n".join(L) + "\n"


def write(s: dict, out: Path = OUT) -> Path:
    out.mkdir(parents=True, exist_ok=True)
    (out / "summary.json").write_text(json.dumps(s, indent=2, sort_keys=True) + "\n")
    (out / "SUMMARY.md").write_text(render(s))
    return out


# --------------------------------------------------------------------------- summary refresh
def refresh_summary(run_dir: Path, usage: list[dict], write_files: bool = True) -> dict:
    """Fill the SIE calls column of an existing scored run from the usage log, without re-judging:
    the judged rows are taken from its summary.json as they are. Writes only if nothing but the
    SIE fields would change; returns {"changed": bool, "problems": [...]}."""
    from molbhav.eval import score

    sj, sm = run_dir / "summary.json", run_dir / "SUMMARY.md"
    old = json.loads(sj.read_text())
    old_md = sm.read_text()
    new = json.loads(json.dumps(old))
    for row in new["rows"]:
        sd = run_dir / row["scenario_id"]
        rj = json.loads((sd / "run.json").read_text()) if (sd / "run.json").exists() else {}
        row["sie_calls"], row["sie_calls_source"] = score.sie_calls_for(sd, rj, usage)
    for c, agg in new["by_config"].items():
        agg["sie_calls"] = score.sum_sie([r for r in new["rows"] if r["config"] == c])
    new_md = score.render(new)
    problems = compare(old, new, old_md, new_md)
    if write_files and not problems:
        sj.write_text(json.dumps(new, indent=2, sort_keys=True))
        sm.write_text(new_md)
    return {"changed": new_md != old_md, "problems": problems}


SIE_KEYS = {"sie_calls", "sie_calls_source"}


def _strip(o):
    if isinstance(o, dict):
        return {k: _strip(v) for k, v in o.items() if k not in SIE_KEYS}
    if isinstance(o, list):
        return [_strip(x) for x in o]
    return o


def _drop_note(lines: list[str]) -> list[str]:
    """Without the SIE note under the by-config table and the blank line before it."""
    out = list(lines)
    for i in [i for i, x in enumerate(out) if x.startswith("SIE calls:")][::-1]:
        lo = i - 1 if i and not out[i - 1] else i
        del out[lo : i + 1]
    return out


def compare(old: dict, new: dict, old_md: str, new_md: str) -> list[str]:
    """Problems if anything other than the SIE column (and its note) differs."""
    probs = []
    if _strip(old) != _strip(new):
        probs.append("summary.json differs outside the sie_calls fields")
    a, b = _drop_note(old_md.splitlines()), _drop_note(new_md.splitlines())
    if len(a) != len(b):
        return probs + [f"SUMMARY.md line count {len(a)} -> {len(b)} (outside the note)"]
    hdr = None
    per_scenario = next((i for i, x in enumerate(a) if x.startswith("## Per scenario")), len(a))
    for i, (x, y) in enumerate(zip(a, b, strict=True)):
        if x == y:
            continue
        if i >= per_scenario:
            probs.append(f"line {i + 1}: {x[:80]!r} -> {y[:80]!r}")
            continue
        cx, cy = x.split(" | "), y.split(" | ")
        if hdr is None and x.startswith("| config |"):
            hdr = next((j for j, c in enumerate(cx) if c.strip() == "SIE calls"), None)
            if (
                hdr is None
                or len(cx) != len(cy)
                or cx[:hdr] + cx[hdr + 1 :] != cy[:hdr] + cy[hdr + 1 :]
            ):
                probs.append(f"line {i + 1}: header differs outside the SIE column")
            continue
        if (
            hdr is not None
            and len(cx) == len(cy)
            and cx[:hdr] + cx[hdr + 1 :] == cy[:hdr] + cy[hdr + 1 :]
        ):
            continue
        probs.append(f"line {i + 1}: {x[:80]!r} -> {y[:80]!r}")
    return probs


def main(refresh: list[str] | None = None, write_out: bool = True) -> dict:
    s = build()
    if write_out:
        write(s)
    res = {}
    if refresh:
        usage = load_usage()
        for rid in refresh:
            d = RESULTS / rid
            if (d / "summary.json").exists() and (d / "SUMMARY.md").exists():
                res[rid] = refresh_summary(d, usage)
    return {"summary": str(OUT / "SUMMARY.md"), "refreshed": res}
