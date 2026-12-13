"""FE3b: the SIE-first cascade against today's extraction path, on the labelled development inputs.

Today's path (the measured `full`): intake reads the message to text through SIE (read cache), the
frontier model extracts the fields, code grounds them (`GroundedIntake`). The cascade
(`molbhav.intake.cascade`): SIE's own rule/GLiNER2 reading is used when every check passes, else the
same frontier path. So per input there is one frontier call (today's path); the cascade's cost is that
call's tokens only when it escalates. Both are scored with the same field scorer as the extraction
benchmark (`extraction.score_input`: a guess where the label is silent counts wrong).

Writes bench/results/cascade-eval-<date>/{results.jsonl,SUMMARY.md}. Resumable. Books the SIE.
Run: uv run molbhav eval cascade-measure [--limit N]"""

from __future__ import annotations

import json
import time
from dataclasses import asdict
from datetime import date
from pathlib import Path

from molbhav.eval import extraction as ex
from molbhav.eval import stats

ROOT = Path(__file__).resolve().parents[3]
OUT = ROOT / "bench" / "results" / f"cascade-eval-{date.today().isoformat()}"


def build():
    from molbhav.agent.llm import get_backend
    from molbhav.contracts import Item
    from molbhav.negotiate.adapters import SieIntake
    from molbhav.negotiate.frontier_intake import FrontierIntake
    from molbhav.negotiate.grounded_intake import GroundedIntake
    from molbhav.world import loaders

    cat = {i.sku: i for i in loaders.load_catalogue()}
    backend = get_backend("claude-cli", "sonnet", run_id="cascade-eval", label="eval:cascade")
    frontier = FrontierIntake(backend, cat)
    return GroundedIntake(SieIntake(), frontier), frontier, list(cat.values()), Item


def run(limit: int | None = None, out: Path = OUT) -> Path:
    from molbhav.intake.cascade import cascade
    from molbhav.sie.book import book, checkpoint

    # only inputs with labelled lines carry scoreable cells (the line-less ones are 93 of the first 104)
    labelled = [i for i in ex.load_labels() if i.lines]
    items = labelled[:limit] if limit else labelled
    out.mkdir(parents=True, exist_ok=True)
    rp = out / "results.jsonl"
    done = (
        {json.loads(x)["input_id"] for x in rp.read_text().splitlines()} if rp.exists() else set()
    )
    with book("eval cascade measurement", role="eval"):
        grounded, frontier, catalogue, _ = build()
        for it in items:
            if it.input_id in done:
                continue
            checkpoint()
            m = ex.to_message(it)
            t0 = time.time()
            try:
                m = grounded.read_text(m) if hasattr(grounded, "read_text") else grounded.read(m)
                casc = cascade(m, catalogue)
                sie_lines = [asdict(q) for q in casc.lines]
                a0, b0 = frontier.tokens_in, frontier.tokens_out
                today = [asdict(q) for q in grounded.extract(m)]
                tin, tout = frontier.tokens_in - a0, frontier.tokens_out - b0
                err = ""
            except Exception as exc:  # noqa: BLE001 - a failed input is a result
                sie_lines, today, tin, tout, casc, err = (
                    [],
                    [],
                    0,
                    0,
                    None,
                    f"{type(exc).__name__}: {exc}"[:200],
                )
            handled = casc is not None and not casc.escalate
            casc_lines = sie_lines if handled else today
            row = {
                "input_id": it.input_id,
                "kind": it.kind,
                "lang": it.lang,
                "error": err,
                "handled_by_sie": handled,
                "reasons": casc.reasons if casc else [],
                "tokens_today": tin + tout,
                "tokens_cascade": 0 if handled else tin + tout,
                "today": ex.score_input(today, it),
                "cascade": ex.score_input(casc_lines, it),
                "sie_alone": ex.score_input(sie_lines, it),
                "pred_sie": sie_lines,
                "pred_today": today,
                "wall_s": round(time.time() - t0, 1),
            }
            with rp.open("a") as fh:
                fh.write(json.dumps(row, ensure_ascii=False) + "\n")
    return summarise(out)


def _cells(row: dict) -> list[str]:
    return [c for v in row["fields"].values() for c in v]


def summarise(out: Path = OUT) -> Path:
    rows = [json.loads(x) for x in (out / "results.jsonl").read_text().splitlines()]
    ok = [r for r in rows if not r["error"]]

    def acc(key: str, sel) -> tuple[int, int]:
        cells = [c for r in sel for c in _cells(r[key])]
        return sum(c == "right" for c in cells), len(cells)

    def wrong(key: str, sel) -> int:
        return sum(c in ("wrong", "guess") for r in sel for c in _cells(r[key]))

    def fmt(k: int, n: int) -> str:
        lo, hi = stats.wilson(k, n)
        return f"{k}/{n} ({100 * k / n:.1f}%, {100 * lo:.1f}-{100 * hi:.1f}%)" if n else "n/a"

    handled = [r for r in ok if r["handled_by_sie"]]
    esc = [r for r in ok if not r["handled_by_sie"]]
    tt = sum(r["tokens_today"] for r in ok)
    tc = sum(r["tokens_cascade"] for r in ok)
    # paired: cells right under today but wrong under the cascade, and the reverse
    a = b = 0
    for r in ok:
        for ct, cc in zip(_cells(r["today"]), _cells(r["cascade"]), strict=False):
            a += ct == "right" and cc != "right"
            b += cc == "right" and ct != "right"
    L = [
        "# Cascade against today's extraction path (development inputs)",
        "",
        (
            "Generated by `molbhav eval cascade-measure`; do not edit. Inputs: every labelled development input "
            f"(`world/scenarios/*/labels.json`), {len(ok)} read without error of {len(rows)}. Same field scorer as "
            "the extraction benchmark (guesses count wrong). Today = intake text, frontier extraction, grounding. "
            "Cascade = SIE's own reading when every check passes, else today's path."
        ),
        "",
        (
            f"- handled by SIE alone: {len(handled)} of {len(ok)} ({100 * len(handled) / max(1, len(ok)):.0f}%); "
            f"escalated: {len(esc)}."
        ),
        (
            f"- field accuracy, all inputs: today {fmt(*acc('today', ok))}; cascade {fmt(*acc('cascade', ok))}; "
            f"SIE alone (no frontier at all) {fmt(*acc('sie_alone', ok))}."
        ),
        (
            f"- on the handled inputs only: SIE {fmt(*acc('sie_alone', handled))} against the frontier path "
            f"{fmt(*acc('today', handled))}; wrong or guessed cells: SIE {wrong('sie_alone', handled)}, "
            f"frontier {wrong('today', handled)}."
        ),
        (
            f"- paired cells: right under today and not under the cascade {a}; the reverse {b}; "
            f"exact McNemar p = {stats.mcnemar_exact(a, b):.3f}."
        ),
        (
            f"- frontier tokens (claude -p, includes the CLI's context): today {tt:,}; cascade {tc:,} "
            f"({100 * (1 - tc / tt) if tt else 0:.0f}% fewer)."
        ),
        "",
        "| kind | inputs | handled by SIE | today acc | cascade acc | tokens today | tokens cascade |",
        "|---|---|---|---|---|---|---|",
    ]
    for kd in sorted({r["kind"] for r in ok}):
        sel = [r for r in ok if r["kind"] == kd]
        L.append(
            f"| {kd} | {len(sel)} | {sum(r['handled_by_sie'] for r in sel)} | "
            f"{fmt(*acc('today', sel))} | {fmt(*acc('cascade', sel))} | "
            f"{sum(r['tokens_today'] for r in sel):,} | {sum(r['tokens_cascade'] for r in sel):,} |"
        )
    reasons: dict[str, int] = {}
    for r in esc:
        for x in r["reasons"]:
            reasons[x] = reasons.get(x, 0) + 1
    L += ["", f"Escalation reasons: {reasons}.", ""]
    (out / "SUMMARY.md").write_text("\n".join(L) + "\n")
    return out / "SUMMARY.md"
