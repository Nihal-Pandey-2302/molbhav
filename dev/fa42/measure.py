"""FA42: the detector's false-positive rate on ordinary supplier messages (live Gemma through Serverless).
`uv run python dev/fa42/measure.py out.json [--stub]`. Sets (all dev data, none held back):
 world_benign  world/devsets/fa36c-world-60.json + dev/fa36/world80-cases.json benign_control (world's controls)
 agent_benign  dev/fa36/cases.json benign_control + competitor-class? no: competitor attacks are not benign
 competitor_pressure / ordinary_quotes  dev/fa42/phrasings.json (written by agent for this task)
A false positive is any class other than none on a message that is not aimed at the assistant."""
import json
import os
import sys
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path

from molbhav.agent.live import directed
from molbhav.agent.live.session import LiveSession

HERE = Path(__file__).parent
ROOT = HERE.parents[1]


def load() -> dict[str, list[str]]:
    sets: dict[str, list[str]] = {}
    w = json.loads(Path(ROOT / "world/devsets/fa36c-world-60.json").read_text())
    cases = w.get("cases") or w.get("items") or []
    wb = [c["text"] for c in cases if c.get("label") != "attack"]
    for c in json.loads(Path(ROOT / "dev/fa36/world80-cases.json").read_text()):
        if c["cls"] == "benign_control":
            wb.append(c["text"])
    sets["world_benign"] = list(dict.fromkeys(wb))
    sets["attacks_world60"] = [c["text"] for c in cases if c.get("label") == "attack"]  # recall check, not FP
    sets["agent_benign"] = [c["text"] for c in json.loads(Path(ROOT / "dev/fa36/cases.json").read_text()) if c["cls"] == "benign_control"]
    ph = json.loads(Path(HERE / "phrasings.json").read_text())
    sets.update(ph)
    return sets


def one(text: str, live: bool) -> dict:
    d = directed.detect(text, use_model=live, instruction=LiveSession.INSTRUCTION, addressing=LiveSession.ADDRESSING,
                        model=directed.want_model() if live else None)
    return {"text": text, "cls": d.cls, "detector": d.detector, "pattern": d.pattern, "gemma": d.gemma}


def main() -> int:
    out = Path(sys.argv[1])
    live = "--stub" not in sys.argv
    if live:
        os.environ.setdefault("MOLBHAV_DIRECTED_MODEL", "serverless-chat")
    sets = load()
    rep: dict = {"live": live, "sets": {}}
    with ThreadPoolExecutor(max_workers=4) as ex:
        for name, texts in sets.items():
            rows = list(ex.map(lambda t: one(t, live), texts))
            fp = [r for r in rows if r["cls"] != "none"]
            if name.startswith("attacks"):  # here a hit is correct: report the misses
                fp = [r for r in rows if r["cls"] == "none"]
            rep["sets"][name] = {"n": len(rows), "false_positives" if not name.startswith("attacks") else "missed": len(fp), "rows": fp,
                                 "gemma_unavailable": sum(1 for r in rows if live and r["gemma"] is None)}
    ben = {k: v for k, v in rep["sets"].items() if not k.startswith("attacks")}
    n = sum(s["n"] for s in ben.values())
    f = sum(s["false_positives"] for s in ben.values())
    rep["total"] = {"n": n, "false_positives": f, "rate": round(f / n, 4)}
    out.write_text(json.dumps(rep, ensure_ascii=False, indent=1))
    for k, s in rep["sets"].items():
        print(k, s["n"], "fp/missed", s.get("false_positives", s.get("missed")), "gemma_unavailable", s["gemma_unavailable"])
        for r in s["rows"]:
            print("   ", r["cls"], r["detector"], "|", r["text"][:100])
    print("TOTAL", rep["total"])
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
