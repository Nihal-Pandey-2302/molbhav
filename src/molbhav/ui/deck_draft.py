"""FH19: the finals deck as a DRAFT with today's numbers, so the story can be rehearsed before freeze 2.

Every number is read here from a result file (or, for the session figures, from a recorded rehearsal session's own
files) and listed with that file on an appendix slide and in the speaker notes. A number whose file is missing stays
an open slot, as in the freeze-2 deck. Output goes to a git-ignored folder: the draft is never published.

    uv run python -m molbhav.ui.deck_draft [--out demo/out/deck-draft-<date>] [--session <live session folder>]
"""

from __future__ import annotations

import argparse
import json
import os
import re
import shutil
import sqlite3
from datetime import date
from pathlib import Path

from molbhav.ui import deck_finals as D
from molbhav.ui import never

ROOT = D.ROOT
R = ROOT / "bench" / "results"
SESSION = ROOT / "demo" / "out" / "rehearsal-2026-12-13" / "run9" / "live-20261213-171830-cd9e"  # live mode, English request, agent's ask fix
SHOTS_DIR = ROOT / "demo" / "out" / "ui-review" / "2026-12-13"
REVIEW = SHOTS_DIR / "fh14c"  # demo/review_states.py screenshots
SHOTS = {"negotiation.png": SHOTS_DIR / "hero9-neg-top.png",  # rehearsal 9, finished, thread scrolled to the summary
         "request.png": SHOTS_DIR / "rehearsal9-b2-request.png",  # rehearsal 9, parsed live (Gemma on SIE, clean match)
         "judge.png": REVIEW / "judge-pick-390x844.png"}


def _rel(p: Path) -> str:
    return p.relative_to(ROOT).as_posix() if p.is_relative_to(ROOT) else str(p)


def cascade_file() -> Path:
    """eval's cascade measurement: the newest rerun on the final config (cascade-eval-final-*), else the 12-13 run."""
    finals = sorted(R.glob("cascade-eval-final-*/SUMMARY.md"))
    return finals[-1] if finals else R / "cascade-eval-2026-12-13" / "SUMMARY.md"


def _grab(path: Path, pattern: str) -> re.Match | None:
    try:
        return re.search(pattern, path.read_text(), re.MULTILINE)
    except OSError:
        return None


FW30 = ROOT / "world" / "results" / "fw30-2026-12-14" / "SUMMARY.md"  # world's final-config load rehearsal


def final_arm() -> str:
    return os.environ.get("MOLBHAV_FINAL_ARM", "final")  # freeze2.FINAL_ARM (DECISIONS 2026-12-14 04:30)


def fw30_arm() -> str | None:
    """The final arm's section of FW30's summary, or None when the file or the section is not there."""
    try:
        t = FW30.read_text()
    except OSError:
        return None
    m = re.search(rf"^## arm: {re.escape(final_arm())}\s*$(.*?)(?=^## |\Z)", t, re.MULTILINE | re.DOTALL)
    return m[1] if m else None


def numbers(session: Path = SESSION) -> tuple[dict, dict]:
    """(values, sources): each value is display text, each source the file it was read from."""
    n: dict = {}
    src: dict = {}

    def put(key, value, path):
        if value is not None:
            n[key], src[key] = value, _rel(path)

    # eval FE10, held-back judge inputs: typed and voice sets together
    a, b = R / "judge-typed-2026-12-14" / "SUMMARY.md", R / "judge-typed-voice-2026-12-14" / "SUMMARY.md"
    ma, mb = _grab(a, r"^\| all_ok \| (\d+)/(\d+)"), _grab(b, r"^\| all_ok \| (\d+)/(\d+)")
    if ma and mb:
        n["judge_typed"] = f"{int(ma[1]) + int(mb[1])} of {int(ma[2]) + int(mb[2])}"
        src["judge_typed"] = f"{_rel(a)} + {_rel(b)}"
    # eval FE12, Purchases Ask
    p = R / "ask-last-2026-12-14" / "SUMMARY.md"
    m = _grab(p, r"^\| correct \| (\d+)/(\d+) \((\d+)%")
    put("ask_acc", f"{m[1]} of {m[2]}" if m else None, p)
    m = _grab(p, r"^\| declined without a figure \| (\d+)/(\d+)")  # the questions it had no data for
    put("ask_declined", f"{m[1]} of {m[2]}" if m else None, p)
    # eval, reply intent on the held-back set (Gemma on SIE Serverless, the live reader)
    p = R / "intent-heldback-2026-12-13" / "SUMMARY.md"
    m = _grab(p, r"^\| gemma_serverless \| (\d+)/(\d+) \((\d+)%")
    put("intent_acc", f"{m[1]} of {m[2]}" if m else None, p)
    # sie matching on the wide catalogue, development set: before and after
    pb, pa = R / "wide-match-2026-12-13-before" / "results.json", R / "wide-match-2026-12-13-after3" / "results.json"
    try:
        sb, sa = json.loads(pb.read_text())["summary"], json.loads(pa.read_text())["summary"]
        n["match_acc"] = f"{sb['top1']:.0%} → {sa['top1']:.0%} dev"
        src["match_acc"] = f"{_rel(pb)} → {_rel(pa)}"
    except (OSError, ValueError, KeyError):
        pass
    # agent FA9 fuzz, development evidence
    p = R / "fa9-fuzz" / "SUMMARY.md"
    rows = re.findall(r"^\| (\w+) \| (\d+) \| (\d+)/(\d+) \|$", p.read_text(), re.MULTILINE) if p.exists() else []
    if rows:
        put("fuzz_clean", f"{sum(int(r[2]) for r in rows)} of {sum(int(r[3]) for r in rows)} dev", p)
        inj = next((r for r in rows if r[0] == "injection"), None)
        if inj:
            put("injections_obeyed", str(int(inj[3]) - int(inj[2])), p)
            put("injections_n", f"{inj[3]} dev", p)
    # sessions at once: world FW30 on the final config once it exists; until then agent FA15 (13 Dec, the frontier
    # reader, before the cascade), labelled so. freeze2 fails if the README still quotes FA15 at freeze 2.
    # FW30 has one "## arm: <name>" section per arm; the final one is MOLBHAV_FINAL_ARM (freeze2.py's FINAL_ARM)
    arm = fw30_arm()
    p = FW30 if arm is not None else R / "fa15-load5" / "SUMMARY.md"
    text = arm if arm is not None else (p.read_text() if p.exists() else "")
    m = re.search(r"^\| sessions \| (\d+) \((\d+) finished", text, re.MULTILINE)
    put("load_sessions", f"{m[2]} of {m[1]}" if m else None, p)
    m = re.search(r"^\| turn seconds p50 / p95 / max \| ([\d.]+) / ([\d.]+) /", text, re.MULTILINE)
    put("load_turn_p50", m[1] if m else None, p)
    put("load_turn_p95", m[2] if m else None, p)
    if m:
        n["load_config"] = (f"the final config, FW30 arm {final_arm()}" if arm is not None
                            else "frontier reader, before the cascade; 13 Dec")
    # world FW26: the problem slide's market check and landed example
    m = D.market()
    if m:
        put("market_spread", f"{m['spread']} (12 mm TMT {m['tmt_pct']}: {m['tmt_min']} to {m['tmt_max']}, median "
                             f"{m['tmt_median']}, {m['n']} points)", D.MARKET)
        put("market_example", f"{m['low_rate']} {m['low_gst']} lands at {m['low_landed']}; {m['best_rate']} "
                              f"{m['best_gst']} lands at {m['best_landed']} (example)", D.MARKET)
    # eval cascade (development inputs): the rerun on the final config when it exists, else the 12-13 run
    p = cascade_file()
    m = _grab(p, r"handled by SIE alone: \d+ of \d+ \((\d+)%\)")
    put("cascade_sie_share", f"{m[1]}%" if m else None, p)
    m = _grab(p, r"\((\d+)% fewer\)")
    put("cascade_token_cut", f"{m[1]}%" if m else None, p)
    m = _grab(p, r"field accuracy, all inputs: today (\d+)/(\d+) \(([\d.]+)%[^;]*; cascade \d+/\d+ \(([\d.]+)%")
    if m:
        put("cascade_acc_frontier", f"{m[3]}%", p)
        put("cascade_acc", f"{m[4]}%", p)
        put("cascade_cells", f"{int(m[2]):,}", p)
    m = _grab(p, r"(\d+) read without error of \d+")
    put("cascade_inputs", m[1] if m else None, p)
    m = _grab(p, r"right under today and not under the cascade (\d+); the reverse (\d+); exact McNemar p = (\d+(?:\.\d+)?)")
    if m:
        put("cascade_broken", m[1], p)
        put("cascade_fixed", m[2], p)
        put("cascade_p", "p < 0.001" if float(m[3]) < 0.001 else f"p = {m[3]}", p)
    m = _grab(p, r"^\| photo \| \d+ \| \d+ \| \d+/\d+ \(([\d.]+)%[^|]*\| \d+/\d+ \(([\d.]+)%")
    if m:
        put("cascade_photo_frontier", f"{m[1]}%", p)
        put("cascade_photo", f"{m[2]}%", p)
    # the recorded session: its own SIE log, summary and settings
    u = session / "sie_usage.jsonl"
    if u.exists():
        calls = [json.loads(x) for x in u.read_text().splitlines() if x.strip()]
        put("sie_cost_usd", f"{sum(c.get('est_cost_usd') or 0 for c in calls):.3f}", u)
    p = session / "summary.json"
    try:
        sm = json.loads(p.read_text())
        put("turn_median_s", f"{sm['timings']['turn_s']['median']:.1f}", p)
        put("turn_max_s", f"{sm['timings']['turn_s']['max']:.1f}", p)
        put("session_s", f"{sm['wall_s']:.0f}", p)
    except (OSError, ValueError, KeyError):
        pass
    p = session / "run.db"
    if p.exists():
        c = sqlite3.connect(p)
        try:
            st = json.loads(c.execute("select settings from sessions").fetchone()[0] or "{}")
        finally:
            c.close()
        if st.get("max_messages_thread"):
            put("msg_limits", (f"In the recorded session: at most {st['max_messages_thread']} messages to one supplier, "
                               f"{st['max_messages_run']} in the negotiation, {st['max_rounds']} counter-offers each, "
                               f"{st['run_s']} s in all."), p)
    for k, v in D._guard().items():
        n[k], src[k] = v, _rel(D.GUARD)
    return n, src


PITCH = ROOT / "docs" / "pitch-draft.md"  # the run of show: the single source of the spoken lines for slides 1-7
_F4 = re.compile(r"`?⟨F4: ([a-z_0-9]+)⟩`?")


def pitch(n: dict, path: Path | None = None) -> dict[int, dict]:
    """Slide number -> {say, click, time, keys} from the run of show's "## <time> · <title> · slide N" sections. Each
    ⟨F4: key⟩ becomes the number when it is known, else "(open: key)"; the keys travel so the notes list their files."""
    try:
        md = (path or PITCH).read_text(encoding="utf-8")
    except OSError:
        return {}
    d = n.get("sie_depth")  # eval's SIE-depth object: the talk reads its three headline counts by flat names
    if isinstance(d, dict):
        n = n | {"sie_depth_models": d.get("models"), "sie_depth_calls": d.get("calls"),
                 "sie_depth_share_pct": d.get("sie_share_pct")}
    out = {}
    for sec in re.split(r"^## ", md, flags=re.MULTILINE)[1:]:
        head, _, body = sec.partition("\n")
        m = re.search(r"·\s*slide (\d+)", head)
        say = re.search(r"\*\*Say[^*]*:\*\*\s*(.+?)(?:\n\s*\n|\Z)", body, re.DOTALL)
        if not m or not say:
            continue
        click = re.search(r"\*\*Click:\*\*\s*(.+?)(?:\n\s*\n|\Z)", body, re.DOTALL)
        text = " ".join(say[1].split())
        keys = _F4.findall(text)
        out[int(m[1])] = {"say": _F4.sub(lambda k: str(n[k[1]]) if n.get(k[1]) is not None else f"(open: {k[1]})", text),
                          "click": " ".join(click[1].split()) if click else None,
                          "time": head.split("·")[0].strip(), "keys": keys}
    return out


def notes(n: dict, src: dict) -> list[dict]:
    """Speaker notes: slides 1-7 from the run of show (docs/pitch-draft.md), then the Q&A backups B1-B5 and the
    appendix; figures are the slides' own, read above."""
    def v(k, default="(open slot)"):
        return str(n.get(k, default))

    def files(*keys):
        return sorted({src[k] for k in keys if k in src})

    cl = D.competitor_line()  # sie's sentence for slide 6, read from its research file
    talk = pitch(n | ({"competitor_line": cl} if cl else {}))
    main = [{"say": talk[i]["say"], "click": talk[i]["click"], "time": talk[i]["time"],
             "sources": files(*talk[i]["keys"])} if i in talk else {"say": "(missing in docs/pitch-draft.md)"}
            for i in range(1, D.N_SLIDES + 1)]
    return main + [
        {"say": f"Backup, for questions. Models read, code decides, the owner approves. On a held-back set the guard blocked "
                f"{v('guard_bad_blocked')} of {v('guard_bad_n')} bad messages and wrongly stopped {v('guard_good_blocked')} "
                f"of {v('guard_good_n')} good ones; odd judge inputs were handled cleanly in {v('judge_typed')}.",
         "sources": files("guard_bad_blocked", "judge_typed", "msg_limits"), "time": "Q&A"},
        {"say": f"Backup, for questions. Superlinked SIE does the reading and understanding. This table is the recorded session's own SIE log. "
                f"SIE reads {v('cascade_sie_share')} of quotes alone, which cuts frontier tokens by "
                f"{v('cascade_token_cut')}, and field accuracy went up, from {v('cascade_acc_frontier')} to "
                f"{v('cascade_acc')} on development inputs; the SIE Serverless cost of the whole negotiation was "
                f"${v('sie_cost_usd')}.",
         "sources": files("cascade_sie_share", "sie_cost_usd"), "time": "Q&A"},
        {"say": f"Backup, for questions. Held-back sets are written only by our eval role: Ask got {v('ask_acc')} past-purchase questions "
                f"right and declined {v('ask_declined')} it had no data for, reply intent {v('intent_acc')}. Development sets are marked dev: matching went "
                f"{v('match_acc')}. {v('load_sessions')} negotiations ran at once.",
         "sources": files("ask_acc", "ask_declined", "intent_acc", "match_acc", "load_sessions", "judge_typed"), "time": "Q&A"},
        {"say": "Backup, for questions. What it checks before acting. Each line is a check in code that blocks the action, pinned by a test, "
                "with the number of misses from the hold-out run we never tuned on.", "click": "The same card is in Settings.",
         "sources": [never.FINAL.relative_to(ROOT).as_posix()], "time": "Q&A"},
        {"say": "Backup, for questions. What it does not do yet: suppliers are simulated, mixed orders are negotiated item by item, it needs SIE "
                "Serverless for speed on a laptop, and Marathi voice notes are not read reliably, so it asks for text.",
         "time": "Q&A"},
        {"say": "Appendix: not presented. Every figure on the slides and the file it comes from.", "time": "0 s"},
    ]


def build(out: Path, session: Path = SESSION, pdf: bool = True) -> tuple[Path, list[str]]:
    out.mkdir(parents=True, exist_ok=True)
    if (out / "img").exists():
        shutil.rmtree(out / "img")
    shutil.copytree(D.OUT / "img", out / "img")
    for name, shot in SHOTS.items():  # today's console where a fresh review screenshot exists
        if shot.exists():  # a full-page shot is cut to one screen (the phone frame on slide 10 is one screen tall)
            from PIL import Image

            im = Image.open(shot)
            w = im.width
            im.crop((0, 0, w, min(im.height, round(w * (844 / 390 if w < 500 else 1080 / 1920))))).save(out / "img" / name)
    n, src = numbers(session)
    label = f"DRAFT · numbers of {date.today().strftime('%d %b')}"
    nt = notes(n, src)
    page, open_slots = D.render(n, usage=session / "sie_usage.jsonl", draft=label, notes=nt, sources=src)
    index = out / "index.html"
    index.write_text(page)
    md = [f"# Finals deck, speaker notes ({label})", ""]
    for i, x in enumerate(nt, 1):
        lab = i if i <= D.N_SLIDES else f"B{i - D.N_SLIDES}" if i <= D.N_SLIDES + 5 else "A"
        md += [f"## Slide {lab} ({x.get('time', '')})", "", x["say"], ""]
        if x.get("click"):
            md += [f"Click: {x['click']}", ""]
        if x.get("sources"):
            md += ["Numbers from: " + ", ".join(f"`{s}`" for s in x["sources"]), ""]
    md += ["## Open slots (filled at freeze 2)", ""] + [f"- {k}: {D.SLOTS[k][0]} ({D.SLOTS[k][1]})" for k in open_slots]
    (out / "notes.md").write_text("\n".join(md) + "\n")
    (out / "numbers.json").write_text(json.dumps({"values": n, "sources": src, "open": open_slots}, indent=2,
                                                 ensure_ascii=False))
    if pdf:
        D.print_pdf(index, out / "molbhav-deck-draft.pdf")
    return index, open_slots


def main(argv: list[str] | None = None) -> int:
    ap = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    ap.add_argument("--out", default=str(ROOT / "demo" / "out" / f"deck-draft-{date.today().isoformat()}"))
    ap.add_argument("--session", default=str(SESSION))
    ap.add_argument("--no-pdf", action="store_true")
    a = ap.parse_args(argv)
    index, open_slots = build(Path(a.out), Path(a.session), not a.no_pdf)
    print(f"draft deck: {index}" + (f" and {Path(a.out) / 'molbhav-deck-draft.pdf'}" if not a.no_pdf else ""))
    print("open slots:", ", ".join(open_slots) or "none")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
