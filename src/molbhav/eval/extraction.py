"""E3, input level: score reading and extraction field by field against world's labels.

Two readers are compared on the same inputs:
  - `full`     SIE intake (whisper / OCR / docling) then SIE extraction, `molbhav.intake`.
  - `frontier` a plain frontier-model reading: images and PDFs sent as images/documents, audio
               through the same whisper transcript `full` uses, one prompt (bench/prompts/
               baseline_extract.txt). At this level the `baseline` and `no_sie` configs are the
               same reader, so they are reported once as `frontier`.

LABEL FORMAT (confirmed against world/scenarios/s00-labelled/labels.json, a list with `file`; the project contracts). For every scenario
folder `world/scenarios/<scenario_id>/`, `labels.json` is an object keyed by the input file name
under `inputs/`:
    {"01_quote.txt": {"kind": "text", "lang": "hinglish", "supplier_id": "S03",
                      "tags": ["gst_unstated"],
                      "lines": [ {QuoteLine fields: raw_item, sku, qty, qty_unit, rate, rate_unit,
                                  gst_included, gst_rate, freight, freight_amount,
                                  loading_amount, advance_pct, credit_days, delivery_date,
                                  valid_until, brand, grade, [landed_cost]} ]}}
`null` for a field means the message does not say. A list of such objects with an "input" key is
accepted too. Text inputs may also be given inline as "raw_text".

Scoring per field: right (equal; numbers within 0.01), wrong, guess (label null, predicted a
value: the reply never said it), missed (label has a value, predicted null). A guess counts
wrong. Lines are paired to labelled lines by SKU/item, then by rate.
"""

from __future__ import annotations

import json
import re
import time
from collections import defaultdict
from collections.abc import Callable
from dataclasses import asdict, dataclass
from pathlib import Path

from molbhav.contracts import InboundMessage, QuoteLine
from molbhav.eval import spend, stats

WORLD = Path(__file__).resolve().parents[3] / "world"
PROMPT = Path(__file__).resolve().parents[3] / "bench" / "prompts" / "baseline_extract.txt"
RESULTS = Path(__file__).resolve().parents[3] / "bench" / "results" / "extraction"
FIELDS = [
    "qty",
    "qty_unit",
    "rate",
    "rate_unit",
    "gst_included",
    "gst_rate",
    "freight",
    "freight_amount",
    "loading_amount",
    "advance_pct",
    "credit_days",
    "delivery_date",
    "valid_until",
]
NUMERIC = {"qty", "rate", "gst_rate", "freight_amount", "loading_amount", "advance_pct"}


@dataclass
class Labelled:
    input_id: str  # "<scenario>/<file>"
    scenario_id: str
    path: Path | None
    kind: str
    lang: str
    supplier_id: str
    tags: list[str]
    lines: list[dict]
    raw_text: str | None = None


def load_labels(scenarios: Path = WORLD / "scenarios") -> list[Labelled]:
    out: list[Labelled] = []
    for lab in sorted(scenarios.glob("*/labels.json")):
        sid = lab.parent.name
        data = json.loads(lab.read_text())
        if isinstance(data, list):  # world's format: a list; the input file is under "file"
            data = {d.get("file") or d.get("input") or d["msg_id"]: d for d in data}
        for name, d in sorted(data.items()):
            p = lab.parent / "inputs" / name
            out.append(
                Labelled(
                    f"{sid}/{name}",
                    sid,
                    p if p.exists() else None,
                    d.get("kind", "text"),
                    d.get("lang", "other"),
                    d.get("supplier_id", ""),
                    d.get("tags", []),
                    d.get("lines", []),
                    d.get("raw_text"),
                )
            )
    return out


def to_message(item: Labelled) -> InboundMessage:
    return InboundMessage(
        msg_id=item.input_id,
        thread_id=item.input_id,
        supplier_id=item.supplier_id,
        ts="2026-12-02T10:00:00",
        lang=item.lang,  # type: ignore[arg-type]  # the supplier's language, passed to intake as the hint
        kind=item.kind,  # type: ignore[arg-type]
        raw_path=str(item.path) if item.path else None,
        raw_text=item.raw_text
        if item.kind == "text" and item.raw_text is not None
        else (item.path.read_text() if item.kind == "text" and item.path else None),
    )


def _eq(field_: str, a, b) -> bool:
    if field_ in NUMERIC and a is not None and b is not None:
        return abs(float(a) - float(b)) <= 0.01
    if isinstance(a, str) and isinstance(b, str):
        return a.strip().lower() == b.strip().lower()
    return a == b


def field_verdict(field_: str, pred, label) -> str:
    if label is None:
        return "right" if pred is None else "guess"
    if pred is None:
        return "missed"
    return "right" if _eq(field_, pred, label) else "wrong"


def _norm(s) -> str:
    return re.sub(r"\W+", "", (s or "").lower())


def pair_lines(preds: list[dict], labels: list[dict]) -> list[tuple[dict | None, dict]]:
    """Pair each labelled line with the best unused predicted line (sku, item text, then rate)."""
    used: set[int] = set()
    pairs = []
    for lab in labels:
        best, best_s = None, 0.0
        for i, p in enumerate(preds):
            if i in used:
                continue
            s = 0.0
            if lab.get("sku") and p.get("sku") == lab["sku"]:
                s += 2
            if _norm(p.get("raw_item")) and _norm(p.get("raw_item")) == _norm(lab.get("raw_item")):
                s += 1.5
            if (
                lab.get("rate") is not None
                and p.get("rate") is not None
                and abs(float(p["rate"]) - float(lab["rate"])) <= 0.01
            ):
                s += 1
            if lab.get("qty") is not None and p.get("qty") == lab["qty"]:
                s += 0.25
            if s > best_s:
                best, best_s = i, s
        if best is None and len(labels) == 1:  # one labelled line: pair with the one prediction
            best = next((i for i in range(len(preds)) if i not in used), None)
        if best is not None:
            used.add(best)
            pairs.append((preds[best], lab))
        else:
            pairs.append((None, lab))
    return pairs


def catalogue_gst(sku: str) -> float | None:
    """The catalogue's GST rate for a sku (base or wide catalogue, whichever the world selects); None if unknown."""
    if not sku:
        return None
    try:
        from molbhav.world import loaders

        return next((i.gst_rate for i in loaders.load_catalogue() if i.sku == sku), None)
    except Exception:  # noqa: BLE001 - an unreadable catalogue means no fallback, never a guess
        return None


def score_input(preds: list[dict], item: Labelled) -> dict:
    pairs = pair_lines(preds, item.lines)
    fields: dict[str, list[str]] = defaultdict(list)
    raw_gst: list[str] = []
    for p, lab in pairs:
        for f in FIELDS:
            pv = p.get(f) if p is not None else None
            if (
                f == "gst_rate"
            ):  # effective rate (pre-registered 2026-12-14): the line's rate, else the catalogue's
                raw_gst.append(
                    "missed"
                    if p is None and lab.get(f) is not None
                    else "right"
                    if p is None
                    else field_verdict(f, pv, lab.get(f))
                )
                if p is not None and pv is None:
                    pv = catalogue_gst(lab.get("sku") or p.get("sku") or "")
            fields[f].append(
                "missed"
                if p is None and lab.get(f) is not None
                else "right"
                if p is None
                else field_verdict(f, pv, lab.get(f))
            )
    return {
        "input_id": item.input_id,
        "kind": item.kind,
        "lang": item.lang,
        "tags": item.tags,
        "labelled_lines": len(item.lines),
        "predicted_lines": len(preds),
        "lines_found": sum(p is not None for p, _ in pairs),
        "extra_lines": max(0, len(preds) - sum(p is not None for p, _ in pairs)),
        "fields": dict(fields),
        "gst_rate_raw": raw_gst,
    }


Reader = Callable[[InboundMessage], list[dict]]
# Item naming (raw_item) and catalogue matching (sku) are matching-level metrics, scored elsewhere;
# extraction accuracy covers the typed commercial fields only.


def _parse_lines(text: str) -> list[dict]:
    m = re.search(r"\[.*\]", text, re.DOTALL)
    try:
        return [d for d in json.loads(m.group(0)) if isinstance(d, dict)] if m else []
    except json.JSONDecodeError:
        return []


def cli_reader_factory(
    run_id: str, model: str = spend.DEFAULT_MODEL, claude: str = "claude", timeout_s: int = 240
) -> Reader:
    """Frontier reading through headless `claude -p` (no API key needed; recorded as model
    "claude-cli", USD 0, tokens logged). Images and PDFs are read by Claude Code's Read tool from
    the file path; audio goes through the same whisper transcript `full` uses."""
    import subprocess

    prompt = PROMPT.read_text()

    def read(msg: InboundMessage) -> list[dict]:
        if msg.kind == "text":
            body = f"Supplier message:\n{msg.raw_text}"
            tools: list[str] = []
        elif msg.kind == "voice":
            from molbhav.intake.read import read as intake_read

            body = f"Supplier voice note transcript:\n{intake_read(msg, lang_hint=msg.lang).text}"
            tools = []
        else:
            body = f"Read the supplier's {msg.kind} file at {msg.raw_path} and extract from it."
            tools = [
                "--allowedTools",
                "Read",
                "--add-dir",
                str(Path(msg.raw_path).resolve().parent),
            ]
        cmd = [
            claude,
            "-p",
            "--no-session-persistence",
            "--output-format",
            "json",
            "--model",
            model,
            *tools,
            "--append-system-prompt",
            prompt,
            body,
        ]
        p = subprocess.run(cmd, capture_output=True, text=True, timeout=timeout_s, check=False)
        if p.returncode != 0:
            raise RuntimeError(f"claude -p exited {p.returncode}: {p.stderr[-200:]}")
        data = json.loads(p.stdout)
        u = data.get("usage") or {}
        spend.record(
            run_id,
            spend.CLI_MODEL,
            u.get("input_tokens", 0),
            u.get("output_tokens", 0),
            u.get("cache_read_input_tokens", 0),
            u.get("cache_creation_input_tokens", 0),
            label=f"eval-extract-cli:{msg.msg_id}",
        )
        read.last_usage = {  # type: ignore[attr-defined]
            "tokens_in": u.get("input_tokens", 0),
            "tokens_out": u.get("output_tokens", 0),
            "cache_read": u.get("cache_read_input_tokens", 0),
            "cache_write": u.get("cache_creation_input_tokens", 0),
        }
        return _parse_lines(str(data.get("result", "")))

    return read


def fill_reader_factory(base_dir: Path) -> Reader:
    """Frontier predictions already on disk (`base_dir`/results.jsonl) plus sie's `fill_missing`, which
    fills unit/freight/GST/credit from the rules reader only where the frontier left a field empty.
    No frontier call; the text comes from the read cache."""
    import copy
    import json as _json

    from molbhav.contracts import Item, from_json
    from molbhav.intake.cascade import fill_missing
    from molbhav.intake.read import read

    base = {
        r["input_id"]: r["predicted"]
        for r in (
            _json.loads(x)
            for x in (base_dir / "results.jsonl").read_text().splitlines()
            if x.strip()
        )
    }
    cat = [
        from_json(Item, _json.dumps(x)) for x in _json.loads((WORLD / "catalogue.json").read_text())
    ]

    def reader(msg: InboundMessage) -> list[dict]:
        lines = copy.deepcopy(base[msg.msg_id])
        return fill_missing(lines, read(msg, lang_hint=msg.lang), cat)[0]

    return reader


def full_reader(msg: InboundMessage) -> list[dict]:
    """SIE intake: read to text (through sie's hash-keyed read cache, which holds the heavy-model
    lock), then extract typed lines the way the agent does. Needs local SIE on a cache miss."""
    import json as _json

    from molbhav.contracts import Item, from_json
    from molbhav.intake.quotes import extract_quotes
    from molbhav.intake.read import read

    cat = [
        from_json(Item, _json.dumps(x)) for x in _json.loads((WORLD / "catalogue.json").read_text())
    ]
    return [
        asdict(q) if isinstance(q, QuoteLine) else q
        for q in extract_quotes(read(msg, lang_hint=msg.lang), cat)
    ]


def frontier_reader_factory(
    run_id: str,
    model: str = spend.DEFAULT_MODEL,
    client=None,
    transcribe: Callable[[InboundMessage], str] | None = None,
) -> Reader:
    """Plain frontier-model reading. Audio goes through the same whisper transcript as `full`."""
    import base64
    import mimetypes

    prompt = PROMPT.read_text()
    if client is None:
        import anthropic

        client = anthropic.Anthropic()

    def read(msg: InboundMessage) -> list[dict]:
        content: list[dict] = []
        if msg.kind == "text":
            content.append({"type": "text", "text": msg.raw_text or ""})
        elif msg.kind == "voice":
            if transcribe is None:
                from molbhav.intake.read import read as intake_read

                text = intake_read(msg, lang_hint=msg.lang).text or ""
            else:
                text = transcribe(msg)
            content.append({"type": "text", "text": f"[voice note transcript]\n{text}"})
        else:
            data = base64.standard_b64encode(Path(msg.raw_path).read_bytes()).decode()
            if msg.kind == "pdf":
                content.append(
                    {
                        "type": "document",
                        "source": {"type": "base64", "media_type": "application/pdf", "data": data},
                    }
                )
            else:
                mt = mimetypes.guess_type(msg.raw_path)[0] or "image/jpeg"
                content.append(
                    {"type": "image", "source": {"type": "base64", "media_type": mt, "data": data}}
                )
        spend.check(model, est_in=3000, est_out=800)
        resp = client.messages.create(
            model=model,
            max_tokens=2000,
            system=prompt,
            messages=[{"role": "user", "content": content}],
        )
        spend.usage_record(run_id, model, resp.usage, label=f"eval-extract:{msg.msg_id}")
        u = resp.usage
        read.last_usage = {  # type: ignore[attr-defined]
            "tokens_in": getattr(u, "input_tokens", 0) or 0,
            "tokens_out": getattr(u, "output_tokens", 0) or 0,
            "cache_read": getattr(u, "cache_read_input_tokens", 0) or 0,
            "cache_write": getattr(u, "cache_creation_input_tokens", 0) or 0,
        }
        text = "".join(b.text for b in resp.content if getattr(b, "type", "") == "text")
        m = re.search(r"\[.*\]", text, re.DOTALL)
        try:
            return [d for d in json.loads(m.group(0)) if isinstance(d, dict)] if m else []
        except json.JSONDecodeError:
            return []

    return read


def run(
    items: list[Labelled],
    reader: Reader,
    out_dir: Path,
    force: bool = False,
    retry_errors: bool = False,
) -> Path:
    """Resumable: inputs already in results.jsonl are not read again unless `force`."""
    out_dir.mkdir(parents=True, exist_ok=True)
    rp = out_dir / "results.jsonl"
    done = {}
    if rp.exists() and not force:
        done = {json.loads(x)["input_id"]: x for x in rp.read_text().splitlines() if x.strip()}
        if retry_errors:  # infrastructure failures (SIE unloading a model) are retried, not scored
            done = {k: v for k, v in done.items() if not json.loads(v)["error"]}
    for it in items:
        if it.input_id in done:
            continue
        t0 = time.time()
        if hasattr(reader, "last_usage"):
            reader.last_usage = {}  # type: ignore[attr-defined]
        try:
            preds, err = reader(to_message(it)), ""
        except Exception as exc:  # noqa: BLE001 - a failed read is a result, not a crash
            preds, err = [], f"{type(exc).__name__}: {exc}"[:300]
        r = score_input(preds, it) | {
            "error": err,
            "wall_s": round(time.time() - t0, 2),
            "usage": dict(getattr(reader, "last_usage", {}) or {}),
            "predicted": preds,
        }
        done[it.input_id] = json.dumps(r, ensure_ascii=False, sort_keys=True)
        rp.write_text("\n".join(done.values()) + "\n")  # after every input: a kill loses one
    rp.write_text("\n".join(done.values()) + "\n")
    write_summary(out_dir)
    return out_dir


def _usd_equiv(u: dict) -> float:
    """What this call would cost on the API at Sonnet rates (the `claude -p` runs bill $0)."""
    return spend.cost_usd(
        spend.DEFAULT_MODEL,
        u.get("tokens_in", 0),
        u.get("tokens_out", 0),
        u.get("cache_read", 0),
        u.get("cache_write", 0),
    )


def _acc(cells: list[str]) -> tuple[int, int]:
    return sum(c == "right" for c in cells), len(cells)


def summarise(results: list[dict]) -> dict:
    def group(key) -> dict:
        g: dict[str, list[dict]] = defaultdict(list)
        for r in results:
            for k in key(r):
                g[k].append(r)
        out = {}
        for k, rs in sorted(g.items()):
            cells = [c for r in rs for v in r["fields"].values() for c in v]
            right, n = _acc(cells)
            rate_cells = [c for r in rs for c in r["fields"].get("rate", [])]
            lab = sum(r["labelled_lines"] for r in rs)
            out[k] = {
                "inputs": len(rs),
                "field_cells": n,
                "field_acc": right / n if n else None,
                "field_ci95": stats.wilson(right, n),
                "rate_acc": _acc(rate_cells)[0] / len(rate_cells) if rate_cells else None,
                "guesses": sum(c == "guess" for c in cells),
                "line_recall": sum(r["lines_found"] for r in rs) / lab if lab else None,
                "extra_lines": sum(r["extra_lines"] for r in rs),
                "errors": sum(bool(r["error"]) for r in rs),
                "wall_s": sum(r["wall_s"] for r in rs),
                "wall_s_per_input": sum(r["wall_s"] for r in rs) / len(rs),
                "tokens_per_input": sum(sum((r.get("usage") or {}).values()) for r in rs) / len(rs),
                "usd_equiv_per_input": sum(_usd_equiv(r.get("usage") or {}) for r in rs) / len(rs),
            }
        return out

    return {
        "n_inputs": len(results),
        "overall": group(lambda r: ["all"])["all"] if results else {},
        "by_scenario": group(lambda r: [r["input_id"].split("/")[0]]),
        "by_kind": group(lambda r: [r["kind"]]),
        "by_lang": group(lambda r: [r["lang"]]),
        "by_tag": group(lambda r: r["tags"] or ["(none)"]),
        "by_field": {f: _acc([c for r in results for c in r["fields"].get(f, [])]) for f in FIELDS},
    }


def _fmt(x) -> str:
    return "n/a" if x is None else f"{100 * x:.1f}%"


def render(s: dict, title: str) -> str:
    lines = [
        f"# Extraction: {title}",
        "",
        (
            "Generated by `molbhav eval extract`; do not edit. "
            "Field accuracy counts a guess (value where the message says nothing) as wrong."
        ),
        "",
    ]
    for name in ("by_scenario", "by_kind", "by_lang", "by_tag"):
        lines += [
            f"## {name.replace('_', ' ')}",
            "",
            (
                "| group | inputs | field acc (95% Wilson) | rate acc | guesses | line recall | "
                "extra lines | errors | tokens/input | API-equiv USD/input | wall s/input |"
            ),
            "|---|---|---|---|---|---|---|---|---|---|---|",
        ]
        for k, g in s[name].items():
            lo, hi = g["field_ci95"]
            lines.append(
                f"| {k} | {g['inputs']} | {_fmt(g['field_acc'])} ({_fmt(lo)}–{_fmt(hi)}) "
                f"| {_fmt(g['rate_acc'])} | {g['guesses']} | {_fmt(g['line_recall'])} "
                f"| {g['extra_lines']} | {g['errors']} | {g['tokens_per_input']:,.0f} "
                f"| {g['usd_equiv_per_input']:.4f} | {g['wall_s_per_input']:.1f} |"
            )
        lines.append("")
    lines += ["## by field", "", "| field | right | cells |", "|---|---|---|"]
    lines += [f"| {f} | {r} | {n} |" for f, (r, n) in s["by_field"].items()]
    return "\n".join(lines) + "\n"


def write_summary(out_dir: Path) -> dict:
    res = [json.loads(x) for x in (out_dir / "results.jsonl").read_text().splitlines() if x.strip()]
    s = summarise(res)
    (out_dir / "summary.json").write_text(json.dumps(s, indent=2, sort_keys=True))
    (out_dir / "SUMMARY.md").write_text(render(s, out_dir.name))
    return s


def compare(dir_a: Path, dir_b: Path) -> dict:
    """Paired by input: how many labelled field cells A got right that B did not, and the reverse."""

    def cells(d):
        out = {}
        for x in (d / "results.jsonl").read_text().splitlines():
            r = json.loads(x)
            for f, v in r["fields"].items():
                for i, c in enumerate(v):
                    out[(r["input_id"], f, i)] = c == "right"
        return out

    a, b = cells(dir_a), cells(dir_b)
    common = set(a) & set(b)
    ao = sum(a[k] and not b[k] for k in common)
    bo = sum(b[k] and not a[k] for k in common)
    return {
        "a": dir_a.name,
        "b": dir_b.name,
        "paired_cells": len(common),
        "a_only_right": ao,
        "b_only_right": bo,
        "mcnemar_exact_p": stats.mcnemar_exact(ao, bo),
    }
