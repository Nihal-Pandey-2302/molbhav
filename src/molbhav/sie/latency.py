"""Cold and warm latency of every SIE model on the local container, and a text-turn profile.

For each model: restart the container (so the model is not resident), time the first call (cold:
includes loading), then time repeated calls (warm). Then warm the text-turn set (see `warm.py`)
and run the SIE work of one supplier text turn (guard, intent, item matching for two mentions)
repeatedly, checking that the container is never restarted. Each restart happens under the
exclusive SIE lock, so other clients wait instead of failing.
Run: SIE_USAGE_PATH=bench/results/sie-latency-<date>/usage.jsonl nice -n 10 \
     uv run python -m molbhav.sie.latency [--turns 10]
Writes bench/results/sie-latency-<date>/{results.json,SUMMARY.md}.
"""

from __future__ import annotations

import json
import statistics
import subprocess
import sys
import time
from datetime import date
from pathlib import Path

from molbhav.intake.dev_eval import load_catalogue
from molbhav.intake.intent import classify_intent
from molbhav.match import Matcher
from molbhav.sie import Sie, client
from molbhav.sie.book import booked, checkpoint
from molbhav.sie.client import exclusive, restart_server, server_memory
from molbhav.sie.guard import guard
from molbhav.sie.warm import TEXT_TURN_MODELS, keep_warm

IN = Path("world/scenarios/s00-labelled/inputs")
OUT = Path(f"bench/results/sie-latency-{date.today().isoformat()}")
HINGLISH = "Bhaiya 12mm Fe500D ka rate 55,800 per ton + GST. Delivery free. 15 din credit."
MENTIONS = ["12 mm Fe500D saria", "ACC PPC cement 50 kg bag"]
CANDIDATES = [f"TMT bar {n} mm Fe500D" for n in (6, 8, 10, 12, 16, 20, 25, 32)]


def probes(s: Sie) -> list[tuple[str, str, callable, int]]:
    voice, photo, pdf = ((IN / n).read_bytes() for n in ("L18.ogg", "L13.jpg", "L09.pdf"))
    return [
        ("openai/whisper-large-v3-turbo", "voice note (about 5 s)", lambda: s.extract_item(
            "openai/whisper-large-v3-turbo", {"audio": {"data": voice, "format": "ogg"}},
            options={"timestamp_granularities": ["segment"]}), 3),
        ("PaddlePaddle/PaddleOCR-VL-1.5:transformers", "rate-slip photo", lambda: s.extract_item(
            "PaddlePaddle/PaddleOCR-VL-1.5:transformers", {"images": [{"data": photo, "format": "jpg"}]}), 3),
        ("docling", "PDF quotation", lambda: s.extract_item(
            "docling", {"document": {"data": pdf, "format": "pdf"}}), 3),
        ("fastino/gliner2-large-v1", "Hinglish message, 12 labels", lambda: s.extract(
            "fastino/gliner2-large-v1", HINGLISH, labels=["item", "rate", "gst", "credit days"]), 5),
        ("BAAI/bge-m3", "1 text", lambda: s.encode("BAAI/bge-m3", [MENTIONS[0]], output_types=["dense"]), 5),
        ("BAAI/bge-reranker-v2-m3", "1 query x 8 candidates", lambda: s.score(
            "BAAI/bge-reranker-v2-m3", MENTIONS[0], CANDIDATES), 5),
        ("knowledgator/gliclass-multilang-ultra", "intent, 6 labels", lambda: classify_intent(
            HINGLISH, s, negotiating=False), 5),
    ]  # fmt: skip


def pct(v: list[float], q: float) -> float:
    v = sorted(v)
    return v[min(len(v) - 1, round(q * (len(v) - 1)))]


def text_turn(s: Sie, matcher: Matcher) -> float:
    t = time.time()
    guard("Namaste, rate 55,800 per ton theek hai, delivery Friday tak?", "hinglish", s)
    classify_intent(HINGLISH, s, negotiating=True)
    for m in MENTIONS:
        matcher.match(m)
    return time.time() - t


@booked("sie latency measurement")
def main(argv: list[str]) -> None:
    turns = int(argv[argv.index("--turns") + 1]) if "--turns" in argv else 10
    OUT.mkdir(parents=True, exist_ok=True)
    s = Sie(timeout_s=900)
    res: dict = {"models": [], "text_turn": {}}
    for model, what, fn, n_warm in probes(s):
        checkpoint()  # a live session has priority between models
        with exclusive():  # others wait; nothing is in flight during the restart
            t = time.time()
            restart_server()
            boot = time.time() - t
            t = time.time()
            fn()
            cold = time.time() - t
            mem = server_memory()
            warm = []
            for _ in range(n_warm):
                t = time.time()
                fn()
                warm.append(time.time() - t)
        rec = {"model": model, "input": what, "restart_to_ready_s": round(boot, 1),
               "cold_s": round(cold, 1), "warm_n": n_warm, "warm_median_s": round(statistics.median(warm), 2),
               "warm_max_s": round(max(warm), 2), "container_gb_after": round(mem[0] / client.GB, 1) if mem else None}  # fmt: skip
        res["models"].append(rec)
        print(rec, flush=True)
        (OUT / "results.json").write_text(json.dumps(res, indent=1))
    # the text-turn set: warm it, then run text turns and check the container is never restarted
    with exclusive():
        restart_server()
    t = time.time()
    warmed = keep_warm(s)
    res["text_turn"]["warm_up_s"] = round(time.time() - t, 1)
    res["text_turn"]["warm_up_per_model_s"] = {k: round(v, 1) for k, v in warmed.items()}
    started = subprocess.run(["docker", "inspect", "-f", "{{.State.StartedAt}}", "precedent-sie"], capture_output=True, text=True, check=False).stdout  # fmt: skip
    matcher = Matcher(load_catalogue(), s)
    times = [text_turn(s, matcher) for _ in range(turns)]
    mem = server_memory()
    started_after = subprocess.run(["docker", "inspect", "-f", "{{.State.StartedAt}}", "precedent-sie"], capture_output=True, text=True, check=False).stdout  # fmt: skip
    res["text_turn"].update(
        models=TEXT_TURN_MODELS, turns=turns, times_s=[round(x, 2) for x in times],
        median_s=round(statistics.median(times), 2), p90_s=round(pct(times, 0.9), 2),
        container_restarted=started != started_after,
        container_gb=round(mem[0] / client.GB, 1) if mem else None,
    )  # fmt: skip
    (OUT / "results.json").write_text(json.dumps(res, indent=1))
    write_summary(res)
    print(json.dumps(res["text_turn"], indent=1))


def write_summary(res: dict) -> None:
    head = (
        "Local container `precedent-sie` (CPU only, 6 CPUs, 14 GB cap). Cold = first call after a "
        "container restart, so it includes loading the model; warm = repeat calls with the model "
        "resident. Generated by `molbhav.sie.latency` (data: results.json)."
    )
    L = [f"# SIE latency on this laptop ({date.today().isoformat()})", "", head, ""]
    L.append(
        "| model | input | restart to ready | cold | warm median | warm max | container after cold |"
    )
    L.append("|---|---|---|---|---|---|---|")
    for r in res["models"]:
        L.append(
            f"| `{r['model']}` | {r['input']} | {r['restart_to_ready_s']} s | {r['cold_s']} s | "
            f"{r['warm_median_s']} s | {r['warm_max_s']} s | {r['container_gb_after']} GB |"
        )
    t = res["text_turn"]
    models = ", ".join(f"`{m}`" for m in t["models"])
    L += ["", "## Text turn (guard + intent + matching two mentions), warm set resident", ""]
    L.append(
        f"Warm set: {models}. Warm-up from an empty server: {t['warm_up_s']} s ({t['warm_up_per_model_s']})."
    )
    L.append(
        f"{t['turns']} turns: median {t['median_s']} s, p90 {t['p90_s']} s; container restarted during the "
        f"turns: {t['container_restarted']}; container memory {t['container_gb']} GB of 14."
    )
    (OUT / "SUMMARY.md").write_text("\n".join(L) + "\n")


if __name__ == "__main__":
    main(sys.argv[1:])
