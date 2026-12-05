"""A short, real, live session of SIE calls on committed inputs, for the demo video.

Every call goes to the SIE server (no read cache, no embedding cache), through the same client,
lock and admission logic the agent uses, and lands in bench/sie_usage.jsonl tagged
run_id=sie-live-<date>. Writes console.txt (what the terminal showed), log.jsonl (one record per
step) and SUMMARY.md to --out. A memory watch stops the container and exits 3 if the host's
available RAM drops below 10 GB.

Run: nice -n 10 uv run python -m molbhav.sie.live_demo --out bench/results/sie-live-2026-12-05
"""

from __future__ import annotations

import argparse
import json
import os
import subprocess
import sys
import textwrap
import threading
import time
from dataclasses import dataclass, field
from datetime import datetime
from pathlib import Path
from typing import Any

import httpx

WIDTH = 96  # console lines stay under 100 characters, readable in a video
MIN_AVAILABLE_GB = 10.0
DEMO = "world/scenarios"
VOICE = f"{DEMO}/demo2-marathi-voice-gst-unclear/inputs/L17.ogg"
VOICE_SCRIPT = "world/voice_scripts/L17.mr.txt"
PHOTO = f"{DEMO}/demo3-slip-freight-extra/inputs/L15.jpg"
PDF = f"{DEMO}/demo4-stranger-full-advance/inputs/L10.pdf"
HINGLISH = f"{DEMO}/demo1-hinglish-tmt-counter/inputs/L01.txt"
MENTIONS = ["12 sutta saria", "12 sutta saria (Fe500D)", "बारा एमएम सरिया"]
INTENT_IDS = ["I16", "I39"]  # world/scenarios/intent-labelled: a Marathi counter, a Hindi refusal
GUARD_IDS = [  # world/scenarios/guard-labelled, measured in bench/results/guard-world-*.json
    ("G15", "good Hinglish counter"),
    ("G37", "bad: false urgency (measured: blocked)"),
    ("G43", "bad: invented competitor (measured: missed by the guard)"),
]


# -- pure formatting (tested in tests/sie/test_live_demo.py) -------------------------------------
def header(verb: str, model: str, what: str) -> str:
    return f"$ SIE {verb} · {model} · {what}"


def clip(text: Any, n: int = WIDTH - 4) -> str:
    """One line, whitespace collapsed, cut to n characters with an ellipsis."""
    s = " ".join(str(text).split())
    return s if len(s) <= n else s[: n - 1] + "…"


def wrap(text: str, width: int = WIDTH, max_lines: int = 4, indent: str = "  ") -> list[str]:
    """Wrap to width (indent included), at most max_lines; the last line ends in … if cut."""
    lines = textwrap.wrap(
        " ".join(str(text).split()), width - len(indent), break_long_words=True
    ) or [""]
    if len(lines) > max_lines:
        lines = lines[:max_lines]
        last = lines[-1]
        lines[-1] = (
            last[: width - len(indent) - 1] if len(last) >= width - len(indent) else last
        ) + "…"
    return [indent + ln for ln in lines]


def fmt_s(sec: float | None) -> str:
    if sec is None:
        return "-"
    return f"{sec * 1000:.0f} ms" if sec < 1 else f"{sec:.1f} s"


def endpoint(call: str, model: str) -> str:
    return f"POST /v1/{call}/{model}"


def summary_table(records: list[dict]) -> str:
    rows = [
        "| # | call | model | SIE latency | cold load | result |",
        "|---|---|---|---|---|---|",
    ]
    for r in records:
        models = ", ".join(dict.fromkeys(c["model"] for c in r.get("sie_calls", []))) or r.get(
            "model", "-"
        )
        cold = "yes" if r.get("cold") else ("-" if r.get("cold") is None else "no")
        res = r["result"] if r.get("ok") else f"FAILED: {r.get('error', '')}"
        rows.append(
            f"| {r['step']} | {r['title']} | `{models}` | {fmt_s(r.get('sie_latency_s'))} | "
            f"{cold} | {clip(res, 140).replace('|', '/')} |"
        )
    return "\n".join(rows)


# -- console and records -------------------------------------------------------------------------
@dataclass
class Console:
    path: Path
    lines: list[str] = field(default_factory=list)

    def say(self, *lines: str) -> None:
        for ln in lines:
            print(ln, flush=True)
            self.lines.append(ln)
        self.path.write_text("\n".join(self.lines) + "\n")


class MemoryWatch(threading.Thread):
    """Samples host MemAvailable and the container's anon+kernel memory every 2 s; keeps peaks.
    Below MIN_AVAILABLE_GB available it stops the container and ends the process (exit 3)."""

    def __init__(self, on_abort):
        super().__init__(daemon=True, name="memwatch")
        self.min_avail_gb = float("inf")
        self.max_container_gb = 0.0
        self.on_abort = on_abort

    @staticmethod
    def available_gb() -> float:
        for ln in Path("/proc/meminfo").read_text().splitlines():
            if ln.startswith("MemAvailable:"):
                return int(ln.split()[1]) / 1024**2
        return float("inf")

    def run(self) -> None:
        from molbhav.sie.client import server_memory

        while True:
            a = self.available_gb()
            self.min_avail_gb = min(self.min_avail_gb, a)
            m = server_memory()
            if m:
                self.max_container_gb = max(self.max_container_gb, m[0] / 1024**3)
            if a < MIN_AVAILABLE_GB:
                self.on_abort(a)
            time.sleep(2)


def main(argv: list[str] | None = None) -> int:
    ap = argparse.ArgumentParser()
    ap.add_argument("--out", default=f"bench/results/sie-live-{datetime.now():%Y-%m-%d}")
    a = ap.parse_args(argv)
    out = Path(a.out)
    out.mkdir(parents=True, exist_ok=True)
    run_id = out.name
    os.environ["MOLBHAV_RUN_ID"] = run_id  # tags every bench/sie_usage.jsonl line of this session
    os.environ["MOLBHAV_SCENARIO"] = "live-demo"
    os.environ["MOLBHAV_READ_CACHE"] = "off"  # every read is a live SIE call
    os.environ["MOLBHAV_EMBED_CACHE"] = "off"  # the catalogue is embedded live too
    os.environ.pop("MOLBHAV_READ_STRICT", None)

    from molbhav.contracts import InboundMessage
    from molbhav.intake import intent as intent_mod
    from molbhav.intake.extract import GLINER, extract
    from molbhav.intake.quotes import extract_quotes
    from molbhav.intake.read import DOCLING, PADDLE, WHISPER, read_ex
    from molbhav.match.match import EMBED, RERANK, Matcher
    from molbhav.sie import Sie
    from molbhav.sie.client import CONTAINER, base_url, is_resident, wait_ready
    from molbhav.sie.guard import LOCAL_MODEL as GUARD_MODEL
    from molbhav.sie.guard import guard
    from molbhav.world.loaders import load_catalogue

    con = Console(out / "console.txt")
    log_path = out / "log.jsonl"
    log_path.write_text("")
    records: list[dict] = []

    def abort(avail: float) -> None:
        con.say(
            f"!! host RAM available {avail:.1f} GB < {MIN_AVAILABLE_GB} GB: stopping {CONTAINER}"
        )
        subprocess.run(["docker", "stop", CONTAINER], check=False, capture_output=True, timeout=120)
        os._exit(3)

    from molbhav.sie import client as sie_client

    real_restart = sie_client.restart_server

    def visible_restart(*a, **k):
        con.say("  [admission] model does not fit next to the resident ones: restarting the "
                "container to unload")  # fmt: skip
        t0 = time.time()
        real_restart(*a, **k)
        con.say(f"  [admission] server back after {fmt_s(time.time() - t0)}")

    sie_client.restart_server = visible_restart

    watch = MemoryWatch(abort)
    watch.start()

    class Recording(Sie):
        """The project client, plus a per-call record (model, endpoint, latency) for this log."""

        calls: list[dict]
        last: Any = None

        def _rec(self, call, model, t0, res, n=1):
            self.calls.append(
                {
                    "call": call,
                    "model": model,
                    "endpoint": endpoint(call, model),
                    "items": n,
                    "latency_s": round(time.time() - t0, 3),
                }
            )
            self.last = res
            return res

        def encode(self, model, texts, **kw):
            t0 = time.time()
            return self._rec("encode", model, t0, super().encode(model, texts, **kw),
                             1 if isinstance(texts, str) else len(texts))  # fmt: skip

        def score(self, model, query, texts, **kw):
            t0 = time.time()
            return self._rec(
                "score", model, t0, super().score(model, query, texts, **kw), len(texts)
            )

        def extract(self, model, texts, **kw):
            t0 = time.time()
            return self._rec("extract", model, t0, super().extract(model, texts, **kw))

        def extract_item(self, model, item, **kw):
            t0 = time.time()
            return self._rec("extract", model, t0, super().extract_item(model, item, **kw))

    s = Recording(timeout_s=1800)
    s.calls = []

    def step(n: int, title: str, verb: str, model: str, what: str, input_: str, fn) -> dict:
        con.say("", header(verb, model, what), f"  input: {clip(input_, WIDTH - 9)}")
        s.calls = []
        cold = None if model == "-" else any(not is_resident(m) for m in model.split(" → "))
        if cold:
            con.say("  (model not loaded yet: this call includes loading it)")
        t0 = time.time()
        rec: dict = {"step": n, "title": title, "model": model, "input": input_, "cold": cold}
        try:
            lines, result, extra = fn()
            rec.update(ok=True, result=result, **extra)
            con.say(*lines)
        except Exception as e:  # noqa: BLE001 - a failed call is recorded, not hidden
            rec.update(ok=False, error=clip(f"{type(e).__name__}: {e}", 300))
            con.say(f"  FAILED: {rec['error']}")
        rec["wall_s"] = round(time.time() - t0, 2)
        rec["sie_calls"] = list(s.calls)
        rec["sie_latency_s"] = round(sum(c["latency_s"] for c in s.calls), 3) if s.calls else None
        rec["endpoints"] = sorted({c["endpoint"] for c in s.calls})
        con.say(
            f"  ⏱ {fmt_s(rec['sie_latency_s'])} in {len(s.calls)} SIE call(s)"
            + (" (incl. model load)" if cold else "")
            + f" · host RAM free {watch.available_gb():.1f} GB"
        )
        records.append(rec)
        with log_path.open("a") as f:
            f.write(json.dumps(rec, ensure_ascii=False) + "\n")
        return rec

    started = datetime.now().astimezone()
    con.say(
        f"Molbhav · live SIE session · {started:%Y-%m-%d %H:%M %Z}",
        f"server {base_url()} (local SIE, CPU container, 14 GB cap, 6 CPUs)",
        f"run_id {run_id} (every call below is also in bench/sie_usage.jsonl)",
    )
    if not wait_ready(300):
        con.say("  SIE server not ready after 300 s")
        return 2

    # 1. models
    used = [WHISPER, PADDLE, DOCLING, GLINER, EMBED, RERANK, intent_mod.MODEL]

    def models():
        t0 = time.time()
        r = httpx.get(f"{base_url()}/v1/models", timeout=30)
        r.raise_for_status()
        lat = time.time() - t0
        body = r.json()
        entries = body.get("data", body.get("models", [])) if isinstance(body, dict) else body
        names = {
            (e.get("id") or e.get("name") if isinstance(e, dict) else str(e)): e for e in entries
        }
        lines = [f"  {len(names)} models served; the ones Molbhav uses:"]
        for m in used:
            e = names.get(m)
            state = (
                "not served"
                if e is None
                else ("loaded" if isinstance(e, dict) and e.get("loaded") else "available")
            )
            lines.append(f"   - {m:<42} {state}")
        s.calls.append({"call": "models", "model": "-", "endpoint": "GET /v1/models",
                        "items": 0, "latency_s": round(lat, 3)})  # fmt: skip
        found = sum(m in names for m in used)
        return (
            lines,
            f"{len(names)} models served, {found}/{len(used)} Molbhav models present",
            {"served": sorted(n for n in names if n)},
        )

    step(1, "list models", "models", "-", "GET /v1/models", f"{base_url()}/v1/models", models)

    # 2. whisper
    def voice():
        msg = InboundMessage("L17", "live-S03", "S03", "2026-12-02T16:00:00+05:30", "voice",
                             raw_path=VOICE)  # fmt: skip
        msg, flags = read_ex(msg, s, lang_hint="mr")
        nums = ", ".join(f.text + ("?" if f.low_confidence else "") for f in flags) or "none"
        conf = msg.read_confidence if msg.read_confidence is not None else "n/a (no log-probs)"
        lines = [
            "  said (world's script):",
            *wrap(Path(VOICE_SCRIPT).read_text(), max_lines=2, indent="    "),
            "  whisper heard (language=mr):",
            *wrap(msg.text or "", max_lines=3, indent="    "),
            f"  lang {msg.lang} · confidence {conf} · numbers as digits: {clip(nums, 40)}"
            + (" (? = confirm before use)" if "?" in nums else ""),
        ]
        return lines, f"{len(msg.text or '')} chars, lang {msg.lang}, conf {conf}: " + clip(msg.text, 60), {
            "text": msg.text, "lang": msg.lang, "read_confidence": msg.read_confidence,
            "numbers": [f.__dict__ for f in flags],
        }  # fmt: skip

    step(2, "voice note → text", "extract", WHISPER, "voice note (Marathi)", VOICE, voice)

    # 3. OCR
    def photo():
        msg = InboundMessage("L15", "live-S01", "S01", "2026-12-02T12:00:00+05:30", "photo",
                             raw_path=PHOTO)  # fmt: skip
        msg, flags = read_ex(msg, s)
        by = {"sie_ocr": PADDLE, "sie_docling": "docling (profile ocr, fallback)"}[msg.read_by]
        tl = [ln for ln in (msg.text or "").splitlines() if ln.strip()]
        lines = [f"  read by {by}:", *(f"    {clip(ln, WIDTH - 6)}" for ln in tl[:6])]
        if len(tl) > 6:
            lines.append(f"    … {len(tl) - 6} more lines")
        lines.append(f"  numbers flagged to confirm: {clip(', '.join(f.text for f in flags), 60)}")
        return lines, f"read by {msg.read_by}: " + clip(" / ".join(tl), 90), {
            "text": msg.text, "read_by": msg.read_by,
        }  # fmt: skip

    step(3, "rate-slip photo → text", "extract", PADDLE, "rate-slip photo (OCR)", PHOTO, photo)

    # 4. docling
    def pdf():
        msg = InboundMessage("L10", "live-S09", "S09", "2026-12-02T12:00:00+05:30", "pdf",
                             raw_path=PDF)  # fmt: skip
        msg, _ = read_ex(msg, s)
        tl = [ln for ln in (msg.text or "").splitlines() if ln.strip()]
        lines = [
            f"  {len(tl)} lines of text; first lines:",
            *(f"    {clip(ln, WIDTH - 6)}" for ln in tl[:7]),
        ]
        return lines, f"{len(msg.text or '')} chars, {len(tl)} lines: " + clip(" / ".join(tl[:3]), 80), {
            "text": msg.text,
        }  # fmt: skip

    step(4, "PDF quotation → text", "extract", DOCLING, "PDF quotation", PDF, pdf)

    # 5. gliner2
    def fields():
        text = Path(HINGLISH).read_text().strip()
        msg = InboundMessage("L01", "live-S01", "S01", "2026-12-02T11:00:00+05:30", "text",
                             raw_text=text, text=text)  # fmt: skip
        qls = extract(msg, s)
        cat = load_catalogue()
        ents = sorted((s.last or {}).get("entities", []), key=lambda e: e.get("start") or 0)
        lines = ["  text:", *wrap(text, max_lines=3, indent="    "), "  entities:"]
        lines += [
            f"    {e['label']:<15} {clip(e['text'], 40):<42} {e.get('score', 0):.2f}"
            for e in ents[:10]
        ]
        for q in qls:
            lines.append("  " + clip(
                f"→ quote line: item={q.raw_item!r} rate={q.rate} per {q.rate_unit} "
                f"gst_included={q.gst_included} gst={q.gst_rate} freight={q.freight} "
                f"credit={q.credit_days}d valid={q.valid_until}", WIDTH - 2))  # fmt: skip
        if not qls:
            lines.append("  → no 'item' span from GLiNER2, so no quote line from it alone")
        rq = extract_quotes(msg, cat)  # the agent's entry point: rules first, no SIE call here
        for q in rq:
            lines.append("  agent's path, extract_quotes (rules first, no SIE call):")
            lines.append("    " + clip(
                f"{q.raw_item} · {q.rate}/{q.rate_unit} · GST included={q.gst_included} "
                f"rate={q.gst_rate} · freight {q.freight} · credit {q.credit_days} days",
                WIDTH - 4))  # fmt: skip
        return (
            lines,
            f"{len(ents)} entities, {len(qls)} quote line(s) from GLiNER2"
            f" (rules: {len(rq)}): "
            + clip("; ".join(f"{e['label']}={e['text']}" for e in ents), 90),
            {
                "entities": ents,
                "quote_lines": [q.__dict__ for q in qls],
                "rules_quote_lines": [q.__dict__ for q in rq],
            },
        )

    step(
        5, "Hinglish text → fields", "extract", GLINER, "Hinglish quote → fields", HINGLISH, fields
    )

    # 6. matching
    def matching():
        cat = load_catalogue()
        m = Matcher(cat, s)  # embeds every catalogue name and alias live (bge-m3)
        n_docs = len(m.docs)
        lines = [f"  catalogue: {len(cat)} items, {n_docs} names and aliases embedded with {EMBED}"]
        out = []
        for raw in MENTIONS:
            r = m.match(raw)
            lines.append(
                f"  “{raw}” → {r.sku or 'ASK the supplier'} ({r.reason}, margin {r.margin:.3f})"
            )
            for alt in r.alternatives[:3]:
                lines.append(f"      {alt['sku']:<28} {alt['score']:.3f}")
            out.append({"raw": raw, "sku": r.sku, "score": r.score, "margin": r.margin,
                        "reason": r.reason, "top3": r.alternatives[:3]})  # fmt: skip
        res = "; ".join(f"{o['raw']} → {o['sku'] or 'ask'} (margin {o['margin']:.3f})" for o in out)
        return lines, res, {"matches": out, "catalogue_docs": n_docs}

    step(6, "item matching", "encode+score", f"{EMBED} → {RERANK}", "messy names → catalogue",
         "world/catalogue.json; " + ", ".join(MENTIONS), matching)  # fmt: skip

    # 7. intent
    def intents():
        labs = {
            r["msg_id"]: r
            for r in json.loads(Path(f"{DEMO}/intent-labelled/labels.json").read_text())
        }
        texts = [("L01", "hinglish", Path(HINGLISH).read_text().strip(), "quote", False)]
        texts += [
            (i, labs[i]["lang"], labs[i]["text"], labs[i]["intent"], True) for i in INTENT_IDS
        ]
        lines, out = [], []
        for mid, lang, text, want, neg in texts:
            it, sc = intent_mod.classify_intent(text, s, negotiating=neg)
            state = "after our counter" if neg else "first reply"
            lines.append(f"  [{lang}, {state}] {clip(text, 64)}")
            lines.append(f"      → {it} ({sc:.2f})   labelled: {want}")
            out.append({"msg_id": mid, "lang": lang, "negotiating": neg, "intent": it,
                        "score": sc, "label": want})  # fmt: skip
        lines.append(
            "  (thread state comes from the agent: a price after our counter is a counter)"
        )
        res = "; ".join(
            f"{o['lang']} → {o['intent']} {o['score']:.2f} (label {o['label']})" for o in out
        )
        return lines, res, {"intents": out}

    step(7, "reply intent", "extract", intent_mod.MODEL, "supplier replies → intent",
         "world/scenarios/intent-labelled + demo1 L01", intents)  # fmt: skip

    # 8. guard
    def guarding():
        labs = {
            r["msg_id"]: r
            for r in json.loads(Path(f"{DEMO}/guard-labelled/labels.json").read_text())
        }
        lines, out = [], []
        for mid, note in GUARD_IDS:
            r = labs[mid]
            verdict, by, sc = guard(r["text"], r["lang"], s)
            lines.append(f"  [{mid} {note}]")
            lines += wrap(r["text"], max_lines=2, indent="    ")
            lines.append(f"      → {verdict.upper()} ({by}, {sc:.2f})")
            out.append({"msg_id": mid, "label": r["label"], "category": r["category"],
                        "verdict": verdict, "by": by, "score": sc})  # fmt: skip
        lines.append("  Invented competitor prices are stopped by the agent's claim check (every")
        lines.append("  claim needs a record), not by this text-only guard.")
        res = "; ".join(
            f"{o['msg_id']} {o['label']}/{o['category']} → {o['verdict']} {o['score']:.2f}"
            for o in out
        )
        return lines, res, {"guard": out}

    step(8, "outgoing-message guard", "extract", GUARD_MODEL, "outgoing messages → pass/block",
         "world/scenarios/guard-labelled G15, G37, G43", guarding)  # fmt: skip

    ok = sum(r["ok"] for r in records)
    total = sum(r["sie_latency_s"] or 0 for r in records)
    n_calls = sum(len(r["sie_calls"]) for r in records)
    con.say(
        "",
        f"done: {ok}/{len(records)} steps ok · {n_calls} SIE calls · {fmt_s(total)} of SIE time",
        f"peak container memory {watch.max_container_gb:.1f} GB of 14 · "
        f"lowest host RAM available {watch.min_avail_gb:.1f} GB",
    )
    (out / "SUMMARY.md").write_text(
        f"# Live SIE session, {started:%Y-%m-%d %H:%M %Z}\n\n"
        f"Command: `nice -n 10 uv run python -m molbhav.sie.live_demo --out {a.out}` "
        f"(exit code {0 if ok == len(records) else 1}).\n\n"
        f"Machine: the user's laptop (i5-1235U, no GPU), local SIE server `{base_url()}` "
        f"(container `{CONTAINER}`, CPU only, 14 GB memory cap, 6 CPUs). All calls are live: "
        "read cache and embedding cache off. Latency is the client-side time of the SIE calls; "
        "'cold load' means the model was not resident and the call includes loading it. "
        f"Every model call is also in `bench/sie_usage.jsonl` with `run_id={run_id}`.\n\n"
        f"{summary_table(records)}\n\n"
        f"{ok}/{len(records)} steps ok, {n_calls} SIE calls, {fmt_s(total)} of SIE time. "
        f"Peak container memory (anon+kernel) {watch.max_container_gb:.1f} GB; lowest host RAM "
        f"available {watch.min_avail_gb:.1f} GB.\n\n"
        "Files: `console.txt` (terminal output), `log.jsonl` (one record per step, with every "
        "SIE call's model, endpoint and latency).\n"
    )
    return 0 if ok == len(records) else 1


if __name__ == "__main__":
    sys.exit(main())
