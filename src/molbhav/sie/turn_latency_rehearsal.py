"""Turn speed from rehearsal run folders, no calls: tap-to-reply and where each turn's time goes, step by step.

`uv run python -m molbhav.sie.turn_latency_rehearsal DIR [DIR ...] [--out bench/results/turn-latency-<date>]`
DIR is a rehearsal folder such as ~/.cache/molbhav/rehearse/20261215-1851 (its live-*/ run folders are read).

Per message: arrival (the message's own `ts`; the tap for a phone message) -> pickup (the `message_in` event) -> reply
(the next `message_out` event in the thread). The `timings` events carry each turn's spans (step, start, end, in seconds
from the turn's start), from which the critical path is attributed: at every moment the turn waits on the active span
that ends last. `sie_usage.jsonl` gives each SIE call's model, local or Serverless, and model time. Writes results.json
and SUMMARY.md. Caveat printed in the summary: steps of concurrent turns share one usage log, so per-step model time is
aggregated over the folders, not joined turn by turn."""

from __future__ import annotations

import json
import sqlite3
import statistics as st
import sys
from datetime import UTC, date, datetime
from pathlib import Path


def _t(s: str) -> float:
    return datetime.fromisoformat(s).astimezone(UTC).timestamp()


def _pct(xs: list[float], p: float) -> float | None:
    if not xs:
        return None
    xs = sorted(xs)
    k = (len(xs) - 1) * p
    lo, hi = int(k), min(int(k) + 1, len(xs) - 1)
    return round(xs[lo] + (xs[hi] - xs[lo]) * (k - lo), 2)


def _stats(xs: list[float]) -> dict:
    return {"n": len(xs), "p50": _pct(xs, .5), "p95": _pct(xs, .95), "max": round(max(xs), 2) if xs else None,
            "sum": round(sum(xs), 2)}


def critical_path(spans: list[list], turn_s: float) -> dict[str, float]:
    """Seconds of the turn charged to each step: the active span that ends last owns each stretch; uncovered time is 'other'."""
    spans = [s for s in spans if s[2] > s[1]]
    cuts = sorted({0.0, turn_s, *[s[1] for s in spans], *[s[2] for s in spans]})
    out: dict[str, float] = {}
    for a, b in zip(cuts, cuts[1:]):  # noqa: RUF007 CI lint: behaviour-neutral, 2026-12-19
        act = [s for s in spans if s[1] <= a and s[2] >= b]
        who = max(act, key=lambda s: s[2])[0] if act else "other"
        out[who] = out.get(who, 0.0) + (b - a)
    return out


def load_run(db: Path) -> tuple[list[dict], list[dict]]:
    d = sqlite3.connect(db)
    ev = d.execute("select ts,kind,thread_id,ref,body from events order by ts").fetchall()
    outs = [(r[0], r[2]) for r in ev if r[1] == "message_out"]
    timings = {r[3]: (r[0], json.loads(r[4])) for r in ev if r[1] == "timings"}
    msgs, turns = [], []
    for ts, kind, thread, ref, body in ev:
        if kind != "message_in":
            continue
        b = json.loads(body)
        pick = _t(ts)
        rep = next((_t(o[0]) for o in outs if o[1] == thread and _t(o[0]) > pick), None)
        human = "-h" in ref
        arr = _t(b["ts"]) if b.get("ts") else pick
        if arr > pick:  # a clock written later than the pickup: no arrival information  # noqa: PLR1730 CI lint: behaviour-neutral, 2026-12-19
            arr = pick
        m = {"msg": ref, "thread": thread[-3:], "kind": b.get("kind"), "human": human, "arrival_to_pickup_s": round(pick - arr, 2),
             "pickup_to_reply_s": None if rep is None else round(rep - pick, 2),
             "tap_to_reply_s": None if rep is None else round(rep - arr, 2)}
        msgs.append(m)
    for ref, (ts, tm) in timings.items():
        if "spans" in tm:
            turns.append({"msg": ref, "kind": tm.get("kind"), "turn_s": tm["turn_s"], "wait_supplier": tm.get("wait_supplier"),
                          "spans": tm["spans"], "crit": critical_path(tm["spans"], tm["turn_s"]), "end_ts": ts})
        else:
            turns.append({"msg": ref, "kind": tm.get("kind"), "turn_s": tm.get("turn_s"), "wait_supplier": tm.get("wait_supplier"),
                          "spans": [], "crit": {k: v for k, v in tm.items() if isinstance(v, (int, float)) and k not in ("turn_s", "wait_supplier")},
                          "end_ts": ts})
    return msgs, turns


HEDGE_S = 6.0  # cascade.HEDGE_S: past this the frontier read starts


def derive(msgs: list[dict], turns: list[dict], usage: list[dict]) -> dict:
    """Candidate cuts, each computed from the rows: the escalation tail, the wait for extraction, the cold document read."""
    text = [t for t in turns if t["kind"] == "text" and t["spans"] and t["turn_s"]]
    esc = [t["turn_s"] for t in text if any(x[0] == "extract" and x[2] - x[1] > HEDGE_S for x in t["spans"])]
    non = [t["turn_s"] for t in text if not any(x[0] == "extract" and x[2] - x[1] > HEDGE_S for x in t["spans"])]
    slack = []  # how long the turn waits on extraction after intent and directed (they run beside it) have finished
    for t in text:
        end = {x[0]: x[2] for x in t["spans"]}
        if "extract" in end and ("intent" in end or "directed" in end):
            slack.append(max(0.0, end["extract"] - max(end.get("intent", 0.0), end.get("directed", 0.0))))
    docs = [r for r in usage if r.get("step") == "read" and "docling" in (r.get("model") or "") and not r.get("cached")]
    dl = [r["latency_s"] for r in docs]
    med = st.median(dl) if dl else 0.0
    slow = [x for x in dl if x > max(5.0, 3 * med)]
    ocr = [r for r in usage if r.get("step") == "read" and "OCR" in (r.get("model") or "") and not r.get("cached")]
    human = [m for m in msgs if m["human"]]
    hum_turns = {t["msg"]: t for t in turns}
    return {
        "escalation": {"hedge_s": HEDGE_S, "escalated_text_turns": _stats(esc), "other_text_turns": _stats(non),
                       "share_of_text_turns_pct": round(100 * len(esc) / len(text), 1) if text else None},
        "extract_wait_after_intent": _stats(slack),
        "docling_read": {**_stats(dl), "slow_reads": len(slow), "excess_over_p50_s": round(sum(x - med for x in slow), 2),
                         "credits_per_call": (docs[0]["credits_debited"] if docs else None)},
        "ocr_read": _stats([r["latency_s"] for r in ocr]),
        "phone_messages": [{**m, "turn_s": (hum_turns.get(m["msg"]) or {}).get("turn_s"),
                            "critical_path": {k: round(v, 2) for k, v in sorted((hum_turns.get(m["msg"]) or {"crit": {}})["crit"].items(), key=lambda kv: -kv[1])[:4]}} for m in human],
    }


def _row(*c) -> str:
    return "| " + " | ".join("" if x is None else str(x) for x in c) + " |"


def summary(r: dict) -> str:
    L = ["# Turn latency from the 15 Dec rehearsal", "",
         f"Generated by `molbhav.sie.turn_latency_rehearsal` from {len(r['runs'])} run folders ({', '.join(r['runs'])}). "  # noqa: ISC004 CI lint: behaviour-neutral, 2026-12-19
         f"{r['messages']} inbound messages, {r['turns_with_spans']} turns with spans. Every number is computed from `run.db` events and `sie_usage.jsonl`; nothing here was run against a model.", "",
         "## Tap-to-reply", "",
         "Arrival is the message's own timestamp (the tap, for a phone message); reply is the next outgoing message in the thread. "  # noqa: ISC004 CI lint: behaviour-neutral, 2026-12-19
         "Simulated suppliers' arrival stamps are second-resolution and their messages wait for the agent's loop, so 'all messages' includes queueing that a person on the phone does not see; the phone row is the real tap but has few samples.", "",
         _row("messages", "n", "p50 s", "p95 s", "max s"), _row("---", "---", "---", "---", "---")]
    for k, label in (("tap_to_reply_phone", "phone taps (human)"), ("tap_to_reply_all", "all messages, arrival to reply"),
                     ("arrival_to_pickup", "of which arrival to pickup (queue)"), ("pickup_to_reply", "of which pickup to reply (the turn)"),
                     ("turn_s_text", "text turns, turn time")):
        d = r[k]
        L.append(_row(label, d["n"], d["p50"], d["p95"], d["max"]))
    L += ["", "By message kind (all messages, tap to reply):", "", _row("kind", "n", "p50 s", "p95 s", "max s"), _row("---", "---", "---", "---", "---")]
    for k, d in r["tap_to_reply_by_kind"].items():
        L.append(_row(k, d["n"], d["p50"], d["p95"], d["max"]))
    L += ["", "Phone messages:", "", _row("message", "kind", "tap to reply s", "queue s", "turn s", "critical path (s)"), _row("---", "---", "---", "---", "---", "---")]
    for m in r["phone_messages"]:
        L.append(_row(m["msg"], m["kind"], m["tap_to_reply_s"], m["arrival_to_pickup_s"], m["turn_s"], ", ".join(f"{k} {v}" for k, v in m["critical_path"].items())))
    L += ["", "## Where a turn's time goes", "",
          "Critical path: at each moment the turn is charged to the active step that ends last, so parallel steps (intent, directed, extract) are not double counted. "  # noqa: ISC004 CI lint: behaviour-neutral, 2026-12-19
          "'span' is the step's own duration.", "",
          _row("step", "spans", "span p50 s", "span p95 s", "critical-path s (all turns)", "share of turn time %"), _row("---", "---", "---", "---", "---", "---")]
    for n, d in sorted(r["steps"].items(), key=lambda kv: -kv[1]["critical_path_s"]["sum"]):
        L.append(_row(n, d["span"]["n"], d["span"]["p50"], d["span"]["p95"], d["critical_path_s"]["sum"], d["share_of_turn_pct"]))
    L += ["", "## SIE side: model, where it ran, model time", "",
          "Model time is the call's own latency. A step's span minus its model time is the wait (lock, queue, retries). "  # noqa: ISC004 CI lint: behaviour-neutral, 2026-12-19
          "Rows with step `cascade` wrap the extract calls (the local-flagged Gemma row and the frontier row), so they repeat the `extract` rows and are not added up. "
          "Calls of concurrent turns share one usage log, so model time is aggregated, not joined turn by turn.", "",
          _row("step", "model", "where", "calls", "p50 s", "p95 s", "max s", "slow outliers (>5 s and >3x median)"), _row("---", "---", "---", "---", "---", "---", "---", "---")]
    for x in r["sie_calls"]:
        L.append(_row(x["step"], x["model"], x["where"], x["n"], x["p50"], x["p95"], x["max"], x["slow_outliers"]))
    L += ["", f"Fallback or escalation rows in the usage logs: {r['fallback_rows']}.", "",
          "Slow calls (cold replica or busy; the logs do not say which):", ""]
    L += [f"- {c['step']} · {c['model']} · {c['where']}: {c['latency_s']} s" for c in r["slow_calls"]] or ["- none"]
    e, w, d, o = r["escalation"], r["extract_wait_after_intent"], r["docling_read"], r["ocr_read"]
    if r.get("agent_side"):
        L += ["", "## LLM drafting and guard side (agent's `dev/turn-latency/analyze.py`, copied in unchanged)", "",
              _row("file", "turns", "turn p50 s", "turn p95 s", "overlap saved p50 s", "guard p50 s", "guard p95 s", "draft p50 s (ran)", "Sonnet cache-hit rate"), _row("---", "---", "---", "---", "---", "---", "---", "---", "---")]
        for fn, ag in r["agent_side"].items():
            g, dr = ag["stages"]["guard"], ag["stages"]["draft"]
            hit = next((v["cache_hit_rate"] for k, v in ag["llm"].items() if k.startswith("llm|live")), None)
            L.append(_row(fn, ag["turns"], round(ag["turn_s"]["median"], 2), round(ag["turn_s"]["p95"], 2), round(ag["turn_s"]["overlap_saved_median"], 2),
                          round(g["median"], 2), round(g["p95"], 2), f"{round(dr['median'], 2)} ({dr['ran']})", None if hit is None else round(hit, 3)))
    L += ["", "## Slowest turns", "", _row("message", "run", "kind", "turn s", "critical path (s)"), _row("---", "---", "---", "---", "---")]
    for t in r["slowest_turns"]:
        L.append(_row(t["msg"], t["run"], t["kind"], t["turn_s"], ", ".join(f"{k} {v}" for k, v in t["critical_path"].items())))
    nt = r["turns_with_spans"] or 1
    lw = r["steps"].get("lock_wait", {})
    ticks = int(3 * 3600 / 240)
    cr = d["credits_per_call"] or 0
    L += ["", "## Top 3 cuts before freeze 2", "",
          "Seconds are computed from the rows above; 'risk' is a judgement.", "",
          _row("#", "cut", "expected seconds saved", "risk"), _row("---", "---", "---", "---"),
          _row(1, "Keep the Docling replica warm (add Docling to every `sie warm --final` tick and the pre-warm; one tiny call, like photo OCR).",
               f"a cold PDF read: up to {round((d['max'] or 0) - (d['p50'] or 0), 1)} s (max {d['max']} s against median {d['p50']} s); {d['slow_reads']} of {d['n']} reads were slow in these runs, {d['excess_over_p50_s']} s in all. "
               f"Cost: {cr} credits a call, {ticks} ticks in a 3 h final = {cr * ticks} credits = ${cr * ticks * 0.00001:.4f}.",
               "none for behaviour (warm-up only); costs credits; does not help text turns"),
          _row(2, "Shorten the extraction call so it ends with intent and directed (smaller output schema or fewer tokens, or answer from GLiNER2 first and let Gemma fill the gaps).",
               f"the wait after intent and directed: p50 {w['p50']} s, p95 {w['p95']} s per text turn (extract is {r['steps'].get('extract', {}).get('share_of_turn_pct')}% of critical-path time).",
               "medium to high: it changes the extraction path (cascade, announced to coord first), needs the eval cells re-run, and read_version must not change"),
          _row(3, "Remove the lock wait from the critical path (agent side: the `lock_wait` span sits between the intent join and the draft).",
               f"mean {round(lw.get('critical_path_s', {}).get('sum', 0) / nt, 2)} s per turn, p95 span {lw.get('span', {}).get('p95')} s.",
               "low to medium: agent's lane, shared state"), ""]
    L += ["", "## Candidate cuts (computed)", "",
          f"1. **Extraction that waits past the hedge.** {e['escalated_text_turns']['n']} of the text turns ({e['share_of_text_turns_pct']}%) had an extract span over {e['hedge_s']:g} s (the frontier read started): "  # noqa: ISC004 CI lint: behaviour-neutral, 2026-12-19
          f"their turn p50 {e['escalated_text_turns']['p50']} s, p95 {e['escalated_text_turns']['p95']} s, against p50 {e['other_text_turns']['p50']} s, p95 {e['other_text_turns']['p95']} s for the rest.",
          f"2. **The turn waits on extraction after intent and directed are done.** Extraction finishes after the other two by p50 {w['p50']} s, p95 {w['p95']} s (n={w['n']} text turns); "  # noqa: ISC004 CI lint: behaviour-neutral, 2026-12-19
          f"extract is {r['steps'].get('extract', {}).get('share_of_turn_pct')}% of all turn time on the critical path.",
          f"3. **Cold document reads.** Docling reads: {d['n']} calls, p50 {d['p50']} s, p95 {d['p95']} s, max {d['max']} s; {d['slow_reads']} slow ones add {d['excess_over_p50_s']} s over the median; "  # noqa: ISC004 CI lint: behaviour-neutral, 2026-12-19
          f"{d['credits_per_call']} credits per call. Photo OCR reads: {o['n']} calls, p50 {o['p50']} s, p95 {o['p95']} s, max {o['max']} s.", ""]
    return "\n".join(L)


def main(argv: list[str]) -> int:
    out = Path(argv[argv.index("--out") + 1]) if "--out" in argv else Path(f"bench/results/turn-latency-{date.today().isoformat()}")
    agent_files = [Path(argv[i + 1]) for i, a in enumerate(argv) if a == "--agent" and i + 1 < len(argv)]
    dirs = [Path(a).expanduser() for i, a in enumerate(argv) if not a.startswith("--") and (i == 0 or argv[i - 1] not in ("--out", "--agent"))]
    msgs: list[dict] = []
    turns: list[dict] = []
    usage: list[dict] = []
    runs = []
    for d in dirs:
        for run in sorted(d.glob("live-*")):
            if not (run / "run.db").exists():
                continue
            m, t = load_run(run / "run.db")
            for x in m + t:
                x["run"] = f"{d.name}/{run.name[-4:]}"
            msgs += m
            turns += t
            if (run / "sie_usage.jsonl").exists():
                usage += [json.loads(l) for l in (run / "sie_usage.jsonl").read_text().splitlines() if l.strip()]
            runs.append(f"{d.name}/{run.name}")
    ttr = [m["tap_to_reply_s"] for m in msgs if m["tap_to_reply_s"] is not None]
    ttr_h = [m["tap_to_reply_s"] for m in msgs if m["tap_to_reply_s"] is not None and m["human"]]
    ptr = [m["pickup_to_reply_s"] for m in msgs if m["pickup_to_reply_s"] is not None]
    a2p = [m["arrival_to_pickup_s"] for m in msgs]
    by_kind = {k: _stats([m["tap_to_reply_s"] for m in msgs if m["kind"] == k and m["tap_to_reply_s"] is not None]) for k in sorted({m["kind"] for m in msgs if m["kind"]})}
    steps: dict[str, dict] = {}
    names = sorted({k for t in turns for k in t["crit"]})
    for n in names:
        span = [s[2] - s[1] for t in turns for s in t["spans"] if s[0] == n]
        crit = [t["crit"].get(n, 0.0) for t in turns if t["spans"]]
        steps[n] = {"span": _stats(span), "critical_path_s": _stats(crit), "share_of_turn_pct": None}
    tot = sum(t["turn_s"] for t in turns if t["spans"] and t["turn_s"])
    for n in steps:  # noqa: PLC0206 CI lint: behaviour-neutral, 2026-12-19
        steps[n]["share_of_turn_pct"] = round(100 * steps[n]["critical_path_s"]["sum"] / tot, 1) if tot else None
    turn_all = [t["turn_s"] for t in turns if t["turn_s"] is not None]
    turn_text = [t["turn_s"] for t in turns if t["turn_s"] is not None and t["kind"] == "text"]
    # SIE calls
    calls: dict[tuple, list[float]] = {}
    for r in usage:
        if r.get("cached"):
            continue
        key = (r.get("step") or r.get("call"), (r.get("model") or "").split("/")[-1].split(":")[0], "Serverless" if r.get("serverless") else "local")
        calls.setdefault(key, []).append(r["latency_s"])
    sie_rows = []
    cold = []
    for (step, model, where), xs in sorted(calls.items(), key=lambda kv: -sum(kv[1])):
        s = _stats(xs)
        med = st.median(xs)
        slow = [x for x in xs if x > max(5.0, 3 * med)]
        sie_rows.append({"step": step, "model": model, "where": where, **s, "slow_outliers": len(slow)})
        cold += [{"step": step, "model": model, "where": where, "latency_s": round(x, 2)} for x in slow]
    fb = [r for r in usage if r.get("fallback") or r.get("fell_back")]
    slowest = sorted((t for t in turns if t["turn_s"]), key=lambda t: -t["turn_s"])[:5]
    res = {"runs": runs, "messages": len(msgs), "turns_with_spans": sum(1 for t in turns if t["spans"]),
           "tap_to_reply_all": _stats(ttr), "tap_to_reply_phone": _stats(ttr_h), "pickup_to_reply": _stats(ptr),
           "arrival_to_pickup": _stats(a2p), "tap_to_reply_by_kind": by_kind, "turn_s_all": _stats(turn_all), "turn_s_text": _stats(turn_text),
           "steps": steps, "sie_calls": sie_rows, "slow_calls": cold, "fallback_rows": len(fb),
           "slowest_turns": [{"msg": t["msg"], "run": t["run"], "kind": t["kind"], "turn_s": t["turn_s"], "critical_path": {k: round(v, 2) for k, v in sorted(t["crit"].items(), key=lambda kv: -kv[1])[:5]}} for t in slowest]}
    res.update(derive(msgs, turns, usage))
    res["agent_side"] = {f.name: json.loads(f.read_text()) for f in agent_files if f.exists()}
    out.mkdir(parents=True, exist_ok=True)
    (out / "results.json").write_text(json.dumps(res, indent=2, ensure_ascii=False))
    (out / "SUMMARY.md").write_text(summary(res))
    print(out / "results.json")
    print(out / "SUMMARY.md")
    return 0


if __name__ == "__main__":
    raise SystemExit(main(sys.argv[1:]))
