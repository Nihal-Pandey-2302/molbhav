"""FW36: ten Haiku judges read the new judge-facing panels cold (screenshots + storyboard judge-try text).

    uv run python -m molbhav.world.judge_cold_read2 --out world/cache/judge-cold-read2

Same method as FW32 (judge_cold_read.py). No SIE, no live sessions; Haiku only, spend through eval's ledger, prompt
caching on the shared prefix (screens + text), the judge's character comes after the cache breakpoint.
"""

from __future__ import annotations

import argparse
import base64
import json
import re
from pathlib import Path

from molbhav.world.judge_cold_read import JUDGES

ROOT = Path(__file__).resolve().parents[3]
UI = ROOT / "demo/out/ui-review/2026-12-14"
SCREENS = [
    ("The supplier page with the 'Try to break it' panel (FH39)", UI / "fh39/supplier-breakit-1280x720.png"),
    ("Settings: the 'What Molbhav will never do' card (FH41)", UI / "fh41/settings-never-filled-1280x720.png"),
    ("The owner's limits section of a negotiation (FH40)", UI / "fh40/neg-limits-1280x720.png"),
    ("Owner changes: a change in progress (FH42)", UI / "fh42/fh42-change-1280x720.png"),
    ("Owner changes: an offer that now fits a raised limit (FH42)", UI / "fh42/fh42-limit-offer-1280x720.png"),
    ("Owner changes: the list of changes (FH42)", UI / "fh42/fh42-changes-1280x720.png"),
    ("The SIE card strip (fs38)", UI / "fs38/card-strip.png"),
]
MODEL = "claude-haiku-5-5"
SYSTEM = (
    "You are one of ten hackathon judges looking at a demo of Molbhav, a buying agent for small businesses in India that "
    "negotiates with suppliers on WhatsApp. You see only the screens and text below, nothing else, and you have never seen "
    "the product. Stay in your character. Answer with ONE JSON object only, no prose: "
    '{"claims":"what these screens claim, 2 sentences","try_first":"what you would try first, 1 sentence",'
    '"confused":[{"screen":"which screen","wording":"the exact words or element that confused you","why":"short"}],'
    '"overclaimed":[{"screen":"which screen","wording":"the exact words","why":"what makes it look like more than it shows"}]}. '
    "At most 3 items in each list. Quote the wording exactly as shown.")


def _storyboard() -> str:
    t = (ROOT / "demo/storyboard-finals.md").read_text()
    a = t.index("## Judge-try flow")
    b = t.index("\n## ", a + 5)
    return t[a:b][:4500]


def _prefix() -> list[dict]:
    blocks: list[dict] = []
    for label, p in SCREENS:
        blocks.append({"type": "text", "text": f"SCREEN: {label}"})
        blocks.append({"type": "image", "source": {"type": "base64", "media_type": "image/png",
                                                    "data": base64.b64encode(p.read_bytes()).decode()}})
    blocks.append({"type": "text", "text": "TEXT THE JUDGE IS GIVEN (the judge-try flow):\n" + _storyboard(),
                   "cache_control": {"type": "ephemeral"}})
    return blocks


def _call(client, spend, system, content, run_id, max_tokens):
    spend.check(MODEL, est_in=14000, est_out=min(500, max_tokens))
    r = client.messages.create(model=MODEL, max_tokens=max_tokens, system=system,
                               messages=[{"role": "user", "content": content}], thinking={"type": "disabled"})
    u = r.usage
    spend.record(run_id, MODEL, u.input_tokens, u.output_tokens, u.cache_read_input_tokens or 0,
                 u.cache_creation_input_tokens or 0, "judge-cold-read2")
    return "".join(b.text for b in r.content if b.type == "text")


def _json(raw: str) -> dict:
    m = re.search(r"\{.*\}", raw, re.DOTALL)
    try:
        return json.loads(m.group(0)) if m else {}
    except json.JSONDecodeError:
        return {}


def main() -> None:
    import anthropic

    from molbhav.eval import spend
    from molbhav.sim.supplier import _ensure_api_key

    ap = argparse.ArgumentParser()
    ap.add_argument("--out", required=True)
    a = ap.parse_args()
    out = ROOT / a.out
    out.mkdir(parents=True, exist_ok=True)
    _ensure_api_key()
    client = anthropic.Anthropic(timeout=60, max_retries=1)
    prefix = _prefix()
    rows = []
    for name, trait in JUDGES:
        content = prefix + [{"type": "text", "text": f"Your character: {name}. {trait}\n\nNow answer."}]
        d = {}
        for _ in range(2):  # one retry when the answer is not parseable
            d = _json(_call(client, spend, SYSTEM, content, "world-fw36", 1200))
            if "confused" in d:
                break
        rows.append({"judge": name, **d})
        print(name, "ok" if "confused" in d else "unparsed", flush=True)
    (out / "judges.json").write_text(json.dumps(rows, indent=1, ensure_ascii=False))
    pool = [{"judge": r["judge"], "confused": r.get("confused"), "overclaimed": r.get("overclaimed")} for r in rows]
    gsys = ("You group UX feedback. Ten judges said what confused them and what seemed overclaimed in a demo's judge-facing "
            "panels. Return ONE JSON object: {\"top5_confusions\":[{\"confusion\":\"plain description\",\"screen\":\"...\","
            "\"quote\":\"exact wording\",\"judges\":[names],\"suggested_wording\":\"short replacement\"}],"
            "\"overclaims\":[{\"screen\":\"...\",\"quote\":\"exact wording\",\"judges\":[names],\"suggested_wording\":\"...\"}]}. "
            "Rank by how many judges. Use only what the judges said; do not invent wording they did not quote.")
    g = _call(client, spend, gsys, [{"type": "text", "text": json.dumps(pool, ensure_ascii=False)}], "world-fw36", 3000)
    top = _json(g)
    (out / "top.json").write_text(json.dumps(top, indent=1, ensure_ascii=False))
    print(json.dumps(top, indent=1, ensure_ascii=False))


if __name__ == "__main__":
    main()
