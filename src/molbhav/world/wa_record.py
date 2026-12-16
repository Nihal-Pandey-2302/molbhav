"""Evidence record of a WhatsApp run: counts only, written by a script so public docs can cite it.

    uv run python -m molbhav.world.wa_record --live /tmp/wa-dry --run live-wa-dry [--label dryrun]

Writes world/results/wa-live-<date>[-label]/SUMMARY.md and summary.json: inbound counts by kind for the WhatsApp-mapped
suppliers, the bridge's outbound sent / failed / waiting / dropped counts and window-opening templates, the webhook
request counts by status from the guard's judge-side.jsonl, timestamps, and the git SHA. It never reads message text and
writes no phone numbers, message ids, hostnames or tokens.
"""
from __future__ import annotations

import argparse
import json
import sqlite3
import subprocess
from collections import Counter
from datetime import datetime
from pathlib import Path

ROOT = Path(__file__).resolve().parents[3]


def collect(live: Path, run: str, slots: list[str]) -> dict:
    d = Path(live) / run
    out: dict = {"run": "recorded", "inbound": {}, "outbound": {}, "webhook": {}, "timestamps": {}}
    ts: list[str] = []
    if (d / "run.db").exists():
        db = sqlite3.connect(f"file:{d / 'run.db'}?mode=ro", uri=True)
        cols = {r[1] for r in db.execute("pragma table_info(human_inbound)")}
        kind = "coalesce(kind,'text')" if "kind" in cols else "'text'"
        inb = Counter()
        for k, t in db.execute(f"select {kind}, ts from human_inbound where run_id=? and ("
                               + " or ".join("thread_id like ?" for _ in slots) + ")" if slots else
                               "select 1 where 0", (run, *[f"%-{s}" for s in slots]) if slots else ()):
            inb[k] += 1
            ts.append(t or "")
        out["inbound"] = {"total": sum(inb.values()), **{k: inb.get(k, 0) for k in ("text", "photo", "voice", "pdf")},
                          "other": sum(v for k, v in inb.items() if k not in ("text", "photo", "voice", "pdf"))}
        out["engine_sent_to_mapped_suppliers"] = None
    led = d / "wa_bridge.db"
    if led.exists():
        db = sqlite3.connect(f"file:{led}?mode=ro", uri=True)
        rows = db.execute("select out_id, state, ts from wa_out").fetchall()
        msgs = Counter(s for o, s, _ in rows if not o.startswith("template:"))
        tmpl = Counter(s for o, s, _ in rows if o.startswith("template:"))
        out["outbound"] = {"messages_sent": msgs.get("sent", 0), "messages_failed": msgs.get("failed", 0),
                           "messages_waiting": msgs.get("waiting", 0), "messages_dropped": msgs.get("dropped", 0),
                           "messages_unknown": msgs.get("unknown", 0),
                           "templates_sent": tmpl.get("sent", 0), "templates_failed": tmpl.get("failed", 0)}
        ts += [t for _, _, t in rows if t]
    log = Path(live) / "judge-side.jsonl"
    if log.exists():
        c: Counter = Counter()
        for line in log.read_text().splitlines():
            try:
                x = json.loads(line)
            except ValueError:
                continue
            if x.get("path") == "/wa/webhook":
                c[f"{x.get('m')} {x.get('status')}"] += 1
        out["webhook"] = {"requests": sum(c.values()), "by_method_and_status": dict(sorted(c.items()))}
    stamps = sorted(t for t in ts if t)
    out["timestamps"] = {"first": stamps[0] if stamps else None, "last": stamps[-1] if stamps else None}
    return out


def sha() -> dict:
    def git(*a):
        return subprocess.run(["git", *a], cwd=ROOT, capture_output=True, text=True, check=False).stdout.strip()

    return {"sha": git("rev-parse", "HEAD"), "tree_dirty": bool(git("status", "--porcelain", "--", "src", "tests"))}


def write(rec: dict, label: str = "", out_root: Path | None = None) -> Path:
    day = datetime.now().strftime("%Y-%m-%d")
    base = (out_root or ROOT / "world/results") / f"wa-live-{day}{'-' + label if label else ''}"
    p, n = base, 1
    while p.exists():
        n += 1
        p = base.with_name(f"{base.name}-{n}")
    p.mkdir(parents=True)
    rec = {**rec, "recorded_at": datetime.now().astimezone().isoformat(timespec="seconds"), "git": sha()}
    (p / "summary.json").write_text(json.dumps(rec, indent=1))
    i, o, w, t = rec["inbound"], rec["outbound"], rec["webhook"], rec["timestamps"]
    (p / "SUMMARY.md").write_text("\n".join([
        "# WhatsApp run record", "",
        "Written by `molbhav.world.wa_record` from the run's own database, the bridge ledger and the guard log.",
        "Counts only: no phone numbers, message ids, hostnames, tokens or message text.", "",
        f"- Recorded: {rec['recorded_at']}; code: `{rec['git']['sha'][:10]}`" + (" (tree had uncommitted changes)" if rec["git"]["tree_dirty"] else ""),
        f"- First and last event: {t.get('first')} to {t.get('last')}", "",
        "## Phone to agent (through the webhook)",
        f"- Messages received: {i.get('total', 0)} (text {i.get('text', 0)}, photo {i.get('photo', 0)}, voice {i.get('voice', 0)}, pdf {i.get('pdf', 0)}, other {i.get('other', 0)})",
        f"- Webhook requests at the guard: {w.get('requests', 0)} {json.dumps(w.get('by_method_and_status', {}))}", "",
        "## Agent to phone (through the bridge)",
        f"- Messages sent: {o.get('messages_sent', 0)}; failed: {o.get('messages_failed', 0)}; waiting for the 24 h window: {o.get('messages_waiting', 0)}; dropped: {o.get('messages_dropped', 0)}; unknown after a crash: {o.get('messages_unknown', 0)}",
        f"- Window-opening templates sent: {o.get('templates_sent', 0)}; failed: {o.get('templates_failed', 0)}", "",
        "Raw numbers: `summary.json` in this folder.", ""]))
    return p


if __name__ == "__main__":
    ap = argparse.ArgumentParser()
    ap.add_argument("--live", required=True)
    ap.add_argument("--run", required=True)
    ap.add_argument("--label", default="")
    ap.add_argument("--directory", help="directory file (default MOLBHAV_WA_DIRECTORY); only slot ids are read")
    a = ap.parse_args()
    import os

    from molbhav.world.transport import directory as dr

    from molbhav.world.transport.whatsapp import _dotenv

    dpath = Path(a.directory or os.environ.get("MOLBHAV_WA_DIRECTORY") or _dotenv().get("MOLBHAV_WA_DIRECTORY") or "").expanduser()
    slots = sorted(dr.load(dpath)) if dpath.is_file() else []
    print(write(collect(Path(a.live), a.run, slots), a.label).relative_to(ROOT))
