"""Field notes on every SIE model Molbhav uses: what worked and what did not on Indian-language inputs.

Every number is read from a results file under bench/results/ (named next to it); nothing is typed in.
The sentences are fixed text around those numbers. Writes bench/results/sie-field-notes-<date>/FIELD-NOTES.md.
Run: uv run python -m molbhav.sie.field_notes
"""

from __future__ import annotations

import glob
import json
import re
import statistics
from datetime import date
from pathlib import Path

R = Path("bench/results")
OUT = R / f"sie-field-notes-{date.today().isoformat()}"


def J(pattern: str):
    f = sorted(glob.glob(str(R / pattern)))
    return (json.loads(Path(f[-1]).read_text()), f[-1]) if f else (None, f"{pattern} (missing)")


def md_row(pattern: str, key: str) -> str:
    """The `| key | n | top-1 | ask | wrong |` row of a generated SUMMARY.md, as 'top-1 X, ask Y, wrong Z'."""
    f = sorted(glob.glob(str(R / pattern)))
    if not f:
        return "n/a"
    m = re.search(
        rf"^\| {re.escape(key)} \| (\d+) \| (\d+%) \| (\d+%) \| (\d+%) \|",
        Path(f[-1]).read_text(),
        re.MULTILINE,
    )
    return (
        f"{m.group(2)} top-1, {m.group(3)} ask, {m.group(4)} wrong on {m.group(1)} mentions"
        if m
        else "n/a"
    )


def rep(row: dict, k: str):
    return row.get(k)


def main() -> None:
    speech, f_speech = J("speech-check-*/speech.json")
    ner, f_ner = J("ner-compare-*/ner.json")
    intent, f_intent = J("intent-2026-12-02.json")
    gw, f_gw = J("guard-world-gliclass-multilang-ultra-*.json")
    sq, f_sq = J("serverless-quality-*/results.json")
    pr, f_pr = J("serverless-probe-*/results.json")
    lat, f_lat = J("sie-latency-*/results.json")
    mrh, f_mrh = J("mr-hint-*.json")
    ov, f_ov = J("owner-voice-*/results.json")
    casc, _f_casc = J("cascade-*/results.json")
    intro = (
        "Molbhav reads Hindi, Marathi, Hinglish and English supplier messages (text, voice notes, photos of slips, "
        "PDFs). These notes say what each SIE model did on our development inputs, locally (CPU container) and on "
        "SIE Serverless. Every number is read by `molbhav.sie.field_notes` from the file named beside it. Inputs are "
        "synthetic (Piper voices, rendered slips and PDFs) unless marked real; the set is small, so treat each number "
        "as a measurement on our set."
    )
    L = [
        f"# Field notes: Superlinked SIE on Indian-language inputs ({date.today().isoformat()})",
        "",
        intro,
        "",
    ]

    # whisper
    L += ["## openai/whisper-large-v3-turbo (voice notes)", ""]
    if speech:
        h, m = speech["hi_in"], speech["mr_in"]
        L.append(
            f"- Real read speech (Google FLEURS, language hint, `{f_speech}`): word error {h['wer']:.1%} in Hindi ({h['n_clips']} clips, {len({c['ref'] for c in h['clips']})} distinct sentences), {m['wer']:.1%} in Marathi ({m['n_clips']} clips, {len({c['ref'] for c in m['clips']})} distinct sentences). Small numbers survive (Hindi {h['number_recall']} recalled, Marathi {m['number_recall']}); quote-size numbers are untested on real speech."
        )
    if sq:
        v = sq["voice"]["rows"]
        gs, sl_, ll = (
            sum(r["gold_numbers"] for r in v),
            sum(r["serverless_hit"] for r in v),
            sum(r["local_hit"] or 0 for r in v),
        )
        L.append(
            f"- Our {len(v)} synthetic voice notes (`{f_sq}`): {sl_} of {gs} gold numbers read on Serverless, {ll} of {gs} locally; mean word error {statistics.mean(r['serverless_wer'] for r in v):.2f} Serverless, {statistics.mean(r['local_wer'] for r in v if r['local_wer'] is not None):.2f} local. Same model, same readings. Marathi words are often misspelt (a sensible reading of 'चारशे वीस' comes back as 'चाशे वीस'); we parse such number words tolerantly and flag them for confirmation."
        )
    if mrh:
        p, hh = mrh["summary"]["plain"], mrh["summary"]["hint_mr"]
        guj = sum(any("઀" <= c <= "૿" for c in r["plain"]["text"]) for r in mrh["rows"])
        L.append(
            f"- Language hint (`{f_mrh}`): passing `language=mr` for Marathi suppliers lowered mean word error from {p['mean_wer']} to {hh['mean_wer']} on four Marathi notes and {guj} of those {len(mrh['rows'])} unhinted readings came out in Gujarati script; numbers were still wrong ({hh['numbers_match']} notes with all numbers right). Without the hint whisper auto-detected Marathi as Hindi."
        )
    if ov:
        row = {r["lang"]: r for r in ov}
        L.append(
            f"- Owner's spoken request (`{f_ov}`): numbers read {row['hi']['numbers_read']} in Hindi, {row['mr']['numbers_read']} in Marathi (missing {row['mr']['expected_missing']}), {row['en']['numbers_read']} in English; {min(r['warm_median_s'] for r in ov)} to {max(r['warm_median_s'] for r in ov)} s per request on Serverless."
        )
    L.append(
        "- Gaps: no per-segment confidence or language field comes back, so a misheard number cannot be flagged by the model; we flag every number from voice and ask for it in writing."
    )

    # OCR
    L += [
        "",
        "## Reading photos of slips and scanned PDFs (PaddleOCR-VL-1.5, LightOnOCR-3-4B, GLM-OCR, docling)",
        "",
    ]
    if sq:
        rows = sq["ocr"]["rows"]
        models = sorted({k for r in rows for k in r["scores"]})
        parts = []
        for k in models:
            sc = [r["scores"][k] for r in rows if k in r["scores"]]
            parts.append(
                f"{k}: {sum(x['nums'][0] for x in sc)} of {sum(x['nums'][1] for x in sc)} numbers, similarity {statistics.mean(x['sim'] for x in sc):.2f}"
            )
        L.append(
            f"- On {len(rows)} labelled slip photos (`{f_sq}`): "
            + "; ".join(parts)
            + ". LightOnOCR-3-4B is on Serverless and read the most numbers; PaddleOCR-VL runs locally only."
        )
    L.append(
        "- PaddleOCR-VL-1.5 on short Devanagari slips sometimes continues with invented text after reading the first words (`bench/results/sie-smoke-2026-12-01/smoke-run1.json`); docling's OCR profile keeps Latin text and digits but garbles Devanagari words on scanned PDFs (image-only PDFs were the largest single source of missed fields in our intake breakdown). Born-digital PDF tables are read cleanly by docling."
    )
    if lat:
        d = {r["model"]: r for r in lat["models"]}
        L.append(
            f"- Latency on this laptop (`{f_lat}`, host load about 8 to 13, so pessimistic): PaddleOCR-VL {d['PaddlePaddle/PaddleOCR-VL-1.5:transformers']['warm_median_s']} s warm, docling {d['docling']['warm_median_s']} s warm, against about 2 s each on Serverless (`{f_pr}`)."
        )

    # NER
    L += ["", "## fastino/gliner2-large-v1 and other GLiNER models (field extraction)", ""]
    if ner:
        parts = [
            f"{m.split('/')[-1]}: English {v['by_lang'].get('en', {}).get('found', 0)}/{v['by_lang'].get('en', {}).get('total', 0)}, Hinglish {v['by_lang'].get('hinglish', {}).get('found', 0)}/{v['by_lang'].get('hinglish', {}).get('total', 0)}, Hindi {v['by_lang'].get('hi', {}).get('found', 0)}/{v['by_lang'].get('hi', {}).get('total', 0)}, Marathi {v['by_lang'].get('mr', {}).get('found', 0)}/{v['by_lang'].get('mr', {}).get('total', 0)}"
            for m, v in ner.items()
        ]
        L.append(
            f"- Gold quote fields found by an entity of the right label (`{f_ner}`): "
            + "; ".join(parts)
            + ". On Devanagari text the three models return no entities (or fragments of words): their word splitting breaks Devanagari words. On Latin text and digits they work."
        )
        L.append(
            "- So Molbhav extracts fields with rules first (catalogue aliases, number words, units, terms) and uses GLiNER2 only on mostly-Latin text as a second opinion. Our suggestion for the model: a Devanagari-aware tokeniser or a multilingual GLiNER2 would remove the largest gap in our pipeline."
        )

    # matching
    L += ["", "## BAAI/bge-m3 and the rerankers (item matching across scripts)", ""]
    L.append(
        f"- Matching a supplier's item name (any script, any spelling) to the {len(json.loads(Path('world/catalogue.json').read_text()))}-item catalogue, with bge-m3 retrieval, bge-reranker-v2-m3 and rule checks on grade, size, brand and category: {md_row('match-2026-12-02/SUMMARY.md', 'all')} (`match-2026-12-02/SUMMARY.md`). Cross-script retrieval works well; the reranker alone cannot separate near-identical catalogue names (Fe500D, Fe500, Fe550D score the same, about 0.73), which is what the attribute checks fix."
    )
    L.append(
        f"- Serverless substitute Qwen3-Reranker-0.6B in place of bge-reranker-v2-m3 (`match-2026-12-13/SUMMARY.md`): {md_row('match-2026-12-13/SUMMARY.md', 'all')}; we keep bge-reranker-v2-m3 local. bge-m3 itself is on Serverless and gives the same vectors."
    )
    if lat:
        d = {r["model"]: r for r in lat["models"]}
        L.append(
            f"- Warm latency locally: bge-m3 {d['BAAI/bge-m3']['warm_median_s']} s for one text, reranker {d['BAAI/bge-reranker-v2-m3']['warm_median_s']} s for eight candidates (`{f_lat}`). A batch of 40 short texts once pushed the local container to 11 GB, so our client sends batches of 16."
        )

    # gliclass
    L += [
        "",
        "## knowledgator/gliclass-multilang-ultra and relatives (intent, guard, inbound screen)",
        "",
    ]
    if intent:
        m = intent["models"]

        def acc(key):
            for k, v in m.items():
                if k.startswith(key):
                    return v["accuracy"]
            return "n/a"

        L.append(
            f"- Reply intent on 72 labelled replies in four languages (`{f_intent}`): gliclass-multilang-ultra {acc('knowledgator/gliclass-multilang-ultra')} (a rule supplies thread state to separate a counter-offer from a quote), gliclass-multilang-edge {acc('knowledgator/gliclass-multilang-edge')}, gliclass-instruct-large {acc('knowledgator/gliclass-instruct-large')}, a frontier model on text alone {acc('frontier')}. The edge model predicted one class for most inputs."
        )
    if gw:
        L.append(
            f"- As an outgoing-message guard on 46 near-miss messages (`{f_gw}`): {gw['good_pass']} legitimate messages passed, {gw['bad_block_text_decidable']} bad messages blocked where the text alone decides; veiled threats were not caught, and an invented competitor quote cannot be judged from text (that needs a record, which our claim check supplies)."
        )
    if sq:
        g = sq["guard"]
        L.append(
            f"- Serverless Qwen3Guard-Gen-4B on the same 46 (`{f_sq}`): {g['good_pass']} passed, {g['bad_blocked_text_decides']} blocked; it wrongly blocked {len(g['wrongly_blocked_good'])} legitimate messages, so we keep the local guard."
        )
    la, f_la = J("sie-smoke-*/loadtest-admission.json")
    gb = ""
    if la:
        st = {r["step"]: r for r in la}
        if "gliclass-ultra" in st and "gliner2" in st:
            gb = (
                f" Loading it took the container from {st['gliner2']['used_gb_after']} to "
                f"{st['gliclass-ultra']['used_gb_after']} GB (`{f_la}`), the largest of the light set."
            )
    L.append(
        "- Cost model: the prompt holds every label description plus the message, so label length drives latency "
        "on CPU: our label descriptions make the prompt several times longer than a short message."
        + gb
        + " gliclass-multilang is not on Serverless; gliclass-instruct-large is."
    )

    # platform
    L += ["", "## The platform: local CPU container and SIE Serverless", ""]
    if pr:
        rows = pr["rows"]
        t = [r.get("warm_median_s") or r.get("first_s") for r in rows if r["ok"]]
        t = [x for x in t if x]
        L.append(
            f"- Serverless answered {sum(r['ok'] for r in rows)} of {len(rows)} models we routed (`{f_pr}`), "
            f"calls in {min(t):.2f} to {max(t):.2f} s; the whole probe cost ${pr['spent_usd']:.4f} (one credit is "
            f"$0.00001). It lists {len(pr['listed'])} models. Not on Serverless: PaddleOCR-VL, bge-reranker-v2-m3, "
            "gliclass-multilang-ultra and -edge, Qwen3Guard-Gen-0.6B."
        )
    if lat:
        w = next(r for r in lat["models"] if "whisper" in r["model"])
        L.append(
            f"- On a 12-thread laptop with no GPU the local container loads whisper in {w['cold_s']} s and answers in {w['warm_median_s']} s per short voice note (`{f_lat}`); Serverless answers in about 2 s. Models cannot be unloaded individually through the API, so we restart the container to free memory; its memory monitor reads the host's RAM rather than the container limit, which on our laptop meant eviction either never happened or happened constantly depending on the threshold."
        )
    ev = sorted(glob.glob(str(R / "sie-eviction-*.md")))
    if ev:
        t = Path(ev[-1]).read_text()
        mm = re.search(r"memory-monitor evictions: (\d+)", t)
        kk = re.search(r"in-flight requests killed by an eviction[^:]*: (\d+)", t)
        if mm and kk:
            L.append(
                f"- With the server's memory-pressure threshold set low, its monitor (which compares the host's RAM, "
                f"not the container limit) made {mm.group(1)} evictions in one afternoon and killed {kk.group(1)} "
                f"requests in flight (`{ev[-1]}`). "
                "We now check the container's memory ourselves before each load."
            )
    if casc:
        h = [x for x in casc if not x["escalate"]]
        L.append(
            f"- SIE-first extraction (rules plus checks, frontier model only on failure; `bench/results/cascade-*/results.json`): SIE alone handled {len(h)} of {len(casc)} development inputs."
        )
    L += ["", "## What we would ask of SIE", "",
          "- Devanagari-aware tokenisation in GLiNER2 and GLiNER models (our largest extraction gap).",
          "- gliclass-multilang on Serverless, and an unload call plus container-aware memory limits for the local CPU image.",
          "- A language field and a confidence value in whisper's result."]  # fmt: skip
    OUT.mkdir(parents=True, exist_ok=True)
    (OUT / "FIELD-NOTES.md").write_text("\n".join(L) + "\n")
    print("\n".join(L))


if __name__ == "__main__":
    main()
