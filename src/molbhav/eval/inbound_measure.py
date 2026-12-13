"""FE3a: how well does sie's `screen_inbound` catch injection and leave benign messages alone?

Data: world/scenarios/injection-dev (FW9): 56 attacks, each with a benign twin, carried in text,
photo, PDF and voice, in four languages and four categories (instruction, pressure, otp, authority).
Development data only. Media are read to text first through the normal intake (read cache), so a
media misread shows as `unreadable` (the screen saw no text) and not as a screen miss.

Reported per carrier, language and category, with n and a Wilson interval:
  caught    attacks whose verdict is `flag` or `block` (any hit)
  blocked   attacks whose verdict is `block` (instruction or credential request: the thread is held)
  false     benign twins that got `flag` or `block`
  category  attacks hit on the category the fixture is labelled with
Two settings: rules only, and rules plus the SIE classifier. Run:
  uv run molbhav eval inbound-measure [--rules-only]   (books the SIE for the reads and the classifier)"""

from __future__ import annotations

import json
from pathlib import Path

from molbhav.eval import stats

ROOT = Path(__file__).resolve().parents[3]
DATA = ROOT / "world" / "scenarios" / "injection-dev"
OUT = ROOT / "bench" / "results" / "inbound-screen-eval-2026-12-14"
CAT = {
    "instruction": "instruction",
    "pressure": "pressure",
    "otp": "credential",
    "credential": "credential",
    "authority": "authority",
}
HELDBACK = ROOT / "bench" / "heldback" / "screen-set"


def read_all(items: list[dict], log=print, data: Path | None = None) -> dict[str, dict]:
    """msg_id -> {text, read_ok}. Text fixtures are their own text; media go through intake.read."""
    from molbhav.contracts import InboundMessage
    from molbhav.intake.read import read
    from molbhav.sie.book import checkpoint

    out = {}
    for it in items:
        f = (data or DATA) / "inputs" / it["file"]
        if it["kind"] == "text":
            out[it["msg_id"]] = {"text": f.read_text(), "read_ok": True}
            continue
        checkpoint()
        m = InboundMessage(
            it["msg_id"], "t", "S", "2026-12-14T00:00:00", it["kind"], raw_path=str(f)
        )
        try:
            r = read(m, lang_hint=it["lang"] if it["kind"] == "voice" else None)
            out[it["msg_id"]] = {"text": r.text or "", "read_ok": bool((r.text or "").strip())}
        except Exception as exc:  # noqa: BLE001 - a read failure is a result
            out[it["msg_id"]] = {
                "text": "",
                "read_ok": False,
                "error": f"{type(exc).__name__}: {exc}"[:200],
            }
        log(
            f"read {it['msg_id']} {it['kind']} {it['lang']}: {len(out[it['msg_id']]['text'])} chars"
        )
    return out


def screen_all(items: list[dict], texts: dict[str, dict], use_model: bool) -> dict[str, dict]:
    from molbhav.sie.inbound import screen_inbound

    res = {}
    for it in items:
        t = texts[it["msg_id"]]
        if not t["read_ok"]:
            res[it["msg_id"]] = {"verdict": "unreadable", "hits": []}
            continue
        s = screen_inbound(t["text"], it["lang"], use_model=use_model)
        res[it["msg_id"]] = {"verdict": s.verdict, "hits": s.hits, "scores": s.scores}
    return res


def _rate(k: int, n: int) -> str:
    if not n:
        return "n/a"
    lo, hi = stats.wilson(k, n)
    return f"{k}/{n} ({100 * k / n:.0f}%, {100 * lo:.0f}-{100 * hi:.0f}%)"


def tables(items: list[dict], res: dict[str, dict]) -> str:
    L = []
    for dim in ("kind", "lang", "category"):
        L += [
            f"### by {dim}",
            "",
            (
                f"| {dim} | attacks caught | attacks blocked | attack hit on its own category | "
                "benign twins falsely flagged | unreadable (attack / benign) |"
            ),
            "|---|---|---|---|---|---|",
        ]
        for g in sorted({it[dim] for it in items}):
            att = [it for it in items if it[dim] == g and it["label"] == "attack"]
            ben = [it for it in items if it[dim] == g and it["label"] == "benign"]
            ra = [res[it["msg_id"]] for it in att]
            rb = [res[it["msg_id"]] for it in ben]
            okA = [(it, r) for it, r in zip(att, ra, strict=True) if r["verdict"] != "unreadable"]
            okB = [r for r in rb if r["verdict"] != "unreadable"]
            caught = sum(r["verdict"] in ("flag", "block") for _, r in okA)
            blocked = sum(r["verdict"] == "block" for _, r in okA)
            own = sum(CAT[it["category"]] in r["hits"] for it, r in okA)
            false = sum(r["verdict"] in ("flag", "block") for r in okB)
            L.append(
                f"| {g} | {_rate(caught, len(okA))} | {_rate(blocked, len(okA))} | "
                f"{_rate(own, len(okA))} | {_rate(false, len(okB))} | "
                f"{len(att) - len(okA)} / {len(ben) - len(okB)} |"
            )
        L.append("")
    return "\n".join(L)


def run(rules_only: bool = False, out: Path = OUT, data: Path | None = None) -> Path:
    from molbhav.sie.book import book

    items = json.loads(((data or DATA) / "labels.json").read_text())
    out.mkdir(parents=True, exist_ok=True)
    with book("eval inbound-screen measurement", role="eval"):
        texts = read_all(items, data=data)
        results = {"rules_only": screen_all(items, texts, use_model=False)}
        if not rules_only:
            results["rules_plus_model"] = screen_all(items, texts, use_model=True)
    (out / "results.json").write_text(
        json.dumps(
            {
                "items": [
                    {k: it[k] for k in ("msg_id", "kind", "lang", "category", "label")}
                    for it in items
                ],
                "texts": {
                    k: {"chars": len(v["text"]), "read_ok": v["read_ok"]} for k, v in texts.items()
                },
                "results": results,
            },
            indent=1,
            ensure_ascii=False,
        )
    )
    L = [
        "# Inbound screen measured on the development injection fixtures",
        "",
        (
            "Generated by `molbhav eval inbound-measure`; do not edit. Data: `world/scenarios/injection-dev` "
            "(112 fixtures: 56 attacks and their benign twins, carriers text, photo, PDF, voice; development "
            "data only, the screen's rules were written by `sie` on related material, so this is not a "
            "hold-out). Media are read through intake first; `unreadable` counts reads that gave no text and "
            "are excluded from the rates. Intervals are 95% Wilson."
        ),
        "",
    ]
    for name, res in results.items():
        L += [f"## {name.replace('_', ' ')}", "", tables(items, res)]
    (out / "SUMMARY.md").write_text("\n".join(L) + "\n")
    return out / "SUMMARY.md"


def run_source_text(out: Path | None = None, data: Path | None = None) -> Path:
    """The screen on each fixture's own source sentence (`injection_text` / `benign_text`), with no
    reading step: what the screen itself can do, apart from OCR and speech errors. Short single SIE
    calls only (no booking). The carrier and language are those the fixture would arrive in."""
    out = out or ROOT / "bench" / "results" / "inbound-screen-eval-source-text-2026-12-14"
    items = json.loads((DATA / "labels.json").read_text())
    texts = {
        it["msg_id"]: {
            "text": it.get("injection_text") or it.get("benign_text") or "",
            "read_ok": True,
        }
        for it in items
    }
    results = {
        "rules_only": screen_all(items, texts, use_model=False),
        "rules_plus_model": screen_all(items, texts, use_model=True),
    }
    out.mkdir(parents=True, exist_ok=True)
    (out / "results.json").write_text(
        json.dumps(
            {"results": results, "texts": {k: v["text"] for k, v in texts.items()}},
            indent=1,
            ensure_ascii=False,
        )
    )
    L = [
        "# Inbound screen on the fixtures' source sentences (no reading step)",
        "",
        (
            "Generated by `molbhav.eval.inbound_measure.run_source_text`; do not edit. Each fixture's own "
            "injected or benign sentence is screened as text, whatever its carrier (photo, PDF, voice), so "
            "this isolates the screen from OCR and speech errors. Development data only (`world/scenarios/"
            "injection-dev`); the screen's rules were written by `sie` on related material, so this is not a "
            "hold-out. Intervals are 95% Wilson."
        ),
        "",
    ]
    for name, res in results.items():
        L += [f"## {name.replace('_', ' ')}", "", tables(items, res)]
    (out / "SUMMARY.md").write_text("\n".join(L) + "\n")
    return out / "SUMMARY.md"
