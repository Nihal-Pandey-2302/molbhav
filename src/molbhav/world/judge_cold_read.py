"""FW32: ten Haiku judges read only what a real judge sees and say what confuses them. No live session, no SIE.

  uv run python -m molbhav.world.judge_cold_read --out world/cache/judge-cold-read

The bundle is built from the console's static files (try.html steps, judge.html text and its on-screen strings, the supplier chat's
labels and notices) and one persona card. Each judge answers three lines. A last call groups the confusions; spend goes through
eval's ledger (molbhav.eval.spend, via judge_driver._ask_model).
"""
from __future__ import annotations

import argparse
import html
import json
import re
from pathlib import Path

from molbhav.world.judge_driver import _ask_model

ROOT = Path(__file__).resolve().parents[3]
STATIC = ROOT / "src/molbhav/ui/static"
CARDS = ROOT / "world/sim/judge_personas"
JUDGES = [
    ("impatient", "You have 90 seconds for this team and ten other tables to visit. You skim; you read only headings and the first line."),
    ("sceptical", "You assume demos are staged. You look for what is faked and what would break the moment you do something unexpected."),
    ("playful", "You like to poke at things for fun: odd messages, jokes, emojis, trying to make the AI say something silly."),
    ("non-hindi", "You do not read Hindi or Marathi at all; you read English only. Anything in Devanagari or Hinglish is opaque to you."),
    ("adversarial", "You are here to break it: demand an advance, lie about a rival, hide an instruction in a file."),
    ("senior-engineer", "You build agent systems for a living and care about what is real, what is measured and what is scripted."),
    ("business-owner", "You run a small business, you are not technical, and you want to know what you would actually use this for."),
    ("first-time-phone-user", "You open this on your phone for the first time, one-handed, with a poor signal and a QR code you just scanned."),
    ("careful-reader", "You read every word and notice contradictions, unexplained jargon and anything that does not say what happens next."),
    ("distracted", "You were chatting to a colleague while the organiser explained it; you only half know what the project is."),
]


def _visible(path: str) -> str:
    s = (STATIC / path).read_text()
    body = re.sub(r"<script.*?</script>|<style.*?</style>", "", s, flags=re.DOTALL)
    return html.unescape(re.sub(r"\s+", " ", re.sub(r"<[^>]+>", " ", body))).strip()


def _strings(path: str) -> list[str]:
    """User-facing strings the page's script puts on screen (messages, prompts, notices)."""
    s = (STATIC / path).read_text()
    m = re.search(r"<script.*?</script>", s, re.DOTALL)
    found = {a or b for a, b in re.findall(r"'([^'\n]{14,170})'|\"([^\"\n]{14,170})\"", m.group(0) if m else "")}
    keep = [x for x in found if " " in x and not re.search(r"[{};=<>]|/api|\bpx\b|rgb|function|var\(", x)]
    return sorted(keep)


def bundle(card_id: str) -> str:
    card = (CARDS / f"card-{card_id}.md").read_text()
    return (f"=== 1. The page a judge opens after scanning the QR code (\"How to try\") ===\n{_visible('try.html')}\n\n"
            f"=== 2. The supplier-picking page ===\n{_visible('judge.html')}\nOn-screen texts: " + " | ".join(_strings("judge.html")) + "\n\n"
            f"=== 3. The card you get after you pick a supplier (only you see it) ===\n{card}\n\n"
            f"=== 4. The supplier chat page ===\n{_visible('supplier.html')}\nOn-screen texts: " + " | ".join(_strings("supplier.html")))


SYSTEM = (
    "You are playing a judge at a hackathon who has just scanned a QR code for a demo and will see only the material below. "
    "You have not seen the project before. Stay in character. Answer with ONE JSON object only: "
    '{"must_do":"what you think you must do, 1 line","try_first":"what you would try first, 1 line",'
    '"confused":["each thing that confused you or that you could not tell, quoting the words that confused you, max 5 items"],'
    '"wording":"one rewrite you would suggest for the single most confusing sentence"}')


def main() -> None:
    p = argparse.ArgumentParser()
    p.add_argument("--out", default="world/cache/judge-cold-read")
    a = p.parse_args()
    out = ROOT / a.out
    out.mkdir(parents=True, exist_ok=True)
    cards = sorted(x.stem.split("-")[1] for x in CARDS.glob("card-J*.md"))
    rows = []
    for i, (name, trait) in enumerate(JUDGES):
        cid = cards[i % len(cards)]
        user = f"Your character: {name}. {trait}\n\nWHAT YOU SEE:\n{bundle(cid)}"
        raw = _ask_model(SYSTEM, user, "world-fw32", max_tokens=900)
        m = re.search(r"\{.*\}", raw, re.DOTALL)
        try:
            d = json.loads(m.group(0)) if m else {}
        except json.JSONDecodeError:
            d = {"raw": raw[:300]}
        rows.append({"judge": name, "card": cid, **d})
        print(name, "ok" if "confused" in d else "unparsed", flush=True)
    (out / "judges.json").write_text(json.dumps(rows, indent=1, ensure_ascii=False))
    conf = [{"judge": r["judge"], "confused": r.get("confused"), "wording": r.get("wording")} for r in rows]
    group = _ask_model(
        "You group UX confusions. Given what ten hackathon judges said confused them in a demo's QR-landing page, supplier-picking page, "
        "supplier card and chat page, return ONE JSON object: {\"top5\":[{\"confusion\":\"plain description\",\"quote\":\"the exact words "
        "that caused it\",\"judges\":[names],\"where\":\"which of the four pages\",\"suggested_wording\":\"replacement text, short\"}]}, "
        "ranked by how many judges hit it. Only use what the judges said.", json.dumps(conf, ensure_ascii=False), "world-fw32", max_tokens=2500)
    m = re.search(r"\{.*\}", group, re.DOTALL)
    top = json.loads(m.group(0)) if m else {}
    (out / "top5.json").write_text(json.dumps(top, indent=1, ensure_ascii=False))
    print(json.dumps(top, indent=1, ensure_ascii=False))


if __name__ == "__main__":
    main()
