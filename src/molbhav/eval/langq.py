"""FE8: blind language-quality scoring of the agent's outgoing supplier messages.

Used to compare who wrote the words: the frontier model (`full`, `live`) or Gemma on SIE (`all-sie`).
Messages from every run are pooled, de-labelled (no config, scenario or model name), shuffled with a
fixed seed and rated against one rubric by a judge model that wrote none of them
(`Qwen/Qwen3.8-27B-FP8` on SIE Serverless; Gemma and Claude both write messages in some config).
Template messages that are identical in every config are rated once and counted for each.
A separate 20-message sample is written for hand reading (`handread.md`); its scores go in
`handread.json` by whoever reads it, never the judge.

    molbhav eval langq --runs full=g3-full all-sie=h2-all-sie --out bench/results/langq-<date>
    molbhav eval langq-score --out <dir>

Rubric (each 1 to 5): fluency (grammar, no broken words), language (written in the supplier's language
and script as a Pune trader would, Hinglish as natural Roman Hindi), register (polite, brief, WhatsApp
business tone, not stiff or pushy), clear (the ask or offer is unambiguous), natural (reads as written by
a person, not a template or a translation). Numbers are NOT judged here: claim check and the ledger own
them."""

from __future__ import annotations

import json
import random
import re
from pathlib import Path

from molbhav.eval import stats

ROOT = Path(__file__).resolve().parents[3]
JUDGE = "Qwen/Qwen3.8-27B-FP8"
DIMS = ("fluency", "language", "register", "clear", "natural")
LANG_NAME = {
    "en": "English",
    "hi": "Hindi (Devanagari)",
    "mr": "Marathi (Devanagari)",
    "hinglish": "Hinglish (Hindi in Roman letters)",
}


def collect(runs: dict[str, Path]) -> list[dict]:
    """Outgoing messages that were sent, with the supplier's last message as context."""
    out = []
    for label, rd in runs.items():
        for tp in sorted(rd.glob("*/transcript.jsonl")):
            last_in: dict[str, str] = {}
            for ln in tp.read_text().splitlines():
                r = json.loads(ln)
                if r.get("dir") == "in":
                    last_in[r["supplier_id"]] = (r.get("text") or "")[:400]
                elif r.get("dir") == "out" and str(r.get("sent")) != "False":
                    out.append(
                        {
                            "config": label,
                            "scenario": tp.parent.name,
                            "out_id": r["out_id"],
                            "lang": r["lang"],
                            "purpose": r.get("purpose") or "",
                            "text": r["text"],
                            "context": last_in.get(r["supplier_id"], ""),
                        }
                    )
    return out


def blind_items(msgs: list[dict], seed: int = 20261214) -> tuple[list[dict], dict[str, dict]]:
    """Unique texts (per language and purpose), shuffled, ids opaque. key maps id -> the configs using it."""
    uniq: dict[tuple, dict] = {}
    for m in msgs:
        k = (m["lang"], m["purpose"], m["text"])
        u = uniq.setdefault(
            k,
            {
                "lang": m["lang"],
                "purpose": m["purpose"],
                "text": m["text"],
                "context": m["context"],
                "uses": [],
            },
        )
        u["uses"].append({"config": m["config"], "scenario": m["scenario"], "out_id": m["out_id"]})
    items = list(uniq.values())
    random.Random(seed).shuffle(items)
    key = {}
    blind = []
    for i, u in enumerate(items):
        bid = f"B{i:04d}"
        key[bid] = u["uses"]
        blind.append(
            {
                "id": bid,
                "lang": u["lang"],
                "purpose": u["purpose"],
                "text": u["text"],
                "context": u["context"],
            }
        )
    return blind, key


def prompt(item: dict) -> str:
    return (
        "You are an experienced Pune building-materials trader who reads WhatsApp messages in Hindi, Marathi, "
        "Hinglish and English. A buyer's assistant sent the message below to a supplier. Rate only the "
        "language quality, not the prices or quantities. Each score is an integer 1 (poor) to 5 (excellent).\n"
        "fluency: grammar and spelling, no broken or invented words.\n"
        f"language: written in {LANG_NAME.get(item['lang'], item['lang'])} as a local trader would write it "
        "(right script, natural vocabulary, Hinglish as Roman Hindi, not mixed up with another language).\n"
        "register: polite, brief WhatsApp business tone, neither stiff nor pushy.\n"
        "clear: the ask or offer is unambiguous.\n"
        "natural: reads as written by a person, not a template or a translation.\n"
        f"The supplier's previous message (may be empty): {item['context']!r}\n"
        f"The message to rate ({item['purpose'] or 'message'}): {item['text']!r}\n"
        'Answer with one line of JSON only: {"fluency":n,"language":n,"register":n,"clear":n,"natural":n}'
    )


def parse(txt: str) -> dict | None:
    m = re.search(r"\{[^{}]*\}", txt or "")
    if not m:
        return None
    try:
        d = json.loads(m.group(0))
        return (
            {k: int(d[k]) for k in DIMS if 1 <= int(d[k]) <= 5}
            if all(k in d for k in DIMS)
            else None
        )
    except (ValueError, TypeError, KeyError):
        return None


def rate(items: list[dict], out: Path, model: str = JUDGE, limit: int | None = None) -> None:
    """Resumable: ratings.jsonl gets one line per blinded id."""
    from molbhav.sie.llm import ChatUnavailable, chat_text

    rp = out / "ratings.jsonl"
    done = {json.loads(x)["id"] for x in rp.read_text().splitlines()} if rp.exists() else set()
    with rp.open("a") as fh:
        for it in items[:limit] if limit else items:
            if it["id"] in done:
                continue
            try:
                txt = chat_text(prompt(it), model=model, max_tokens=60, tag="langq")
            except ChatUnavailable as exc:
                print("judge unavailable:", exc)
                break
            fh.write(json.dumps({"id": it["id"], "scores": parse(txt), "raw": txt[:200]}) + "\n")
            fh.flush()


def write_handread(items: list[dict], out: Path, n: int = 20, seed: int = 7) -> None:
    """20 blinded messages, stratified by language, for a person (or the reading session) to score."""
    rnd = random.Random(seed)
    by: dict[str, list[dict]] = {}
    for it in items:
        by.setdefault(it["lang"], []).append(it)
    pick: list[dict] = []
    langs = sorted(by)
    while len(pick) < min(n, len(items)):
        for lg in langs:
            pool = [x for x in by[lg] if x not in pick]
            if pool and len(pick) < n:
                pick.append(rnd.choice(pool))
    rnd.shuffle(pick)
    (out / "handread.json").write_text(
        json.dumps(
            [
                {
                    "id": p["id"],
                    "lang": p["lang"],
                    "purpose": p["purpose"],
                    "text": p["text"],
                    "scores": None,
                }
                for p in pick
            ],
            ensure_ascii=False,
            indent=1,
        )
    )
    L = [
        "# Hand-read sample (blinded)",
        "",
        "Scores 1-5: fluency, language, register, clear, natural. Fill `handread.json`.",
        "",
    ]
    L += [
        f"{i + 1}. [{p['id']}] ({p['lang']}, {p['purpose']}) {p['text']}"
        for i, p in enumerate(pick)
    ]
    (out / "handread.md").write_text("\n".join(L) + "\n")


def score(out: Path) -> Path:
    key = json.loads((out / "key.json").read_text())
    rat = {
        r["id"]: r
        for r in (json.loads(x) for x in (out / "ratings.jsonl").read_text().splitlines())
    }
    by: dict[tuple, dict[str, list[float]]] = {}
    unrated = 0
    for bid, uses in key.items():
        sc = (rat.get(bid) or {}).get("scores")
        if not sc:
            unrated += len(uses)
            continue
        lang = json.loads((out / "items.json").read_text())
        meta = next(i for i in lang if i["id"] == bid)
        for u in uses:
            for grp in ((u["config"], "all"), (u["config"], meta["lang"])):
                for d, v in sc.items():
                    by.setdefault(grp, {}).setdefault(d, []).append(v)
                by[grp].setdefault("mean", []).append(sum(sc.values()) / len(sc))
    L = [
        "# Language quality (blind, judge " + JUDGE + ")",
        "",
        (
            "Generated by `molbhav.eval.langq.score`; do not edit. Messages pooled and de-labelled before rating; "
            "a message the same in several runs counts once per use. Means 1-5 with 95% bootstrap CI over messages."
        ),
        "",
    ]
    cfgs = sorted({c for c, _ in by})
    L += [
        "| config | language | n | " + " | ".join(DIMS) + " | overall |",
        "|---|---|---|" + "---|" * (len(DIMS) + 1),
    ]
    for c in cfgs:
        for lg in ["all", "en", "hinglish", "hi", "mr"]:
            g = by.get((c, lg))
            if not g:
                continue

            def cell(xs):
                lo, hi = stats.paired_bootstrap([x - 0 for x in xs])
                return f"{sum(xs) / len(xs):.2f} ({lo:.2f}-{hi:.2f})"

            L.append(
                f"| {c} | {lg} | {len(g['mean'])} | "
                + " | ".join(cell(g[d]) for d in DIMS)
                + f" | {cell(g['mean'])} |"
            )
    if unrated:
        L += ["", f"{unrated} uses had no parseable rating and are left out."]
    p = out / "SUMMARY.md"
    p.write_text("\n".join(L) + "\n")
    return p


def run(runs: dict[str, Path], out: Path, limit: int | None = None) -> Path:
    out.mkdir(parents=True, exist_ok=True)
    msgs = collect(runs)
    blind, key = blind_items(msgs)
    (out / "items.json").write_text(json.dumps(blind, ensure_ascii=False, indent=1))
    (out / "key.json").write_text(json.dumps(key, indent=1))  # config labels: read only by score()
    rate(blind, out, limit=limit)
    write_handread(blind, out)
    return score(out)
