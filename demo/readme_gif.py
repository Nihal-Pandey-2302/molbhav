"""The README's animated walk (docs/img/readme/walk.gif): one recorded session on the owner's console, a few states in
a row, each held long enough to read.

    uv run python demo/readme_gif.py               # stage, shoot the stills, encode
    uv run python demo/readme_gif.py --stills-only # stop after the stills (demo/out/readme-gif/)

The session is rehearsal run 10 (2026-12-13, the video's run: simulated suppliers, plus a person playing Shree Ganesh
on the phone page). It is copied into a throwaway MOLBHAV_LIVE_DIR and cut back, with the replay's own cut (ui/replay.py), to the
event each still shows; the console is served over the copy (MOLBHAV_SIE_MODE=off, no agent worker,
MOLBHAV_NO_RESUME=1). Nothing reaches SIE, a model or WhatsApp.

Readable on GitHub: the page is 930 CSS px wide (the console's one-column layout) and shot at device scale 2, so on
GitHub's 838 px column the console's smallest text (14 px) shows at about 12.6 px. A caption bar in the console's own font and
colours says what each still shows. Every change is a hard cut, never a blend of two screens. Encoded with ffmpeg
from a constant-rate frame sequence: palettegen stats_mode=diff, paletteuse diff_mode=rectangle.
"""

from __future__ import annotations

import argparse
import base64
import json
import os
import shutil
import subprocess
import sys
import tempfile
import time
import urllib.request
from pathlib import Path

from PIL import Image

REPO = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(REPO / "demo"))
import review_states as rs
from record_all import Cdp

OUT = REPO / "docs" / "img" / "readme" / "walk.gif"
SESSIONS = REPO / "demo" / "out" / "rehearsal-2026-12-13"
W, H, SCALE = 930, 600, 2  # 930: below 920 the approval card's total runs into the supplier column
FPS = 12

PICK = ("(()=>{{const c=[...document.querySelectorAll('.offer')].find(x=>x.textContent.includes({!r}));"
        "c&&c.click()}})()")
CLICK = ("(()=>{{const b=[...document.querySelectorAll('button,a')].find(x=>x.textContent.includes({!r}));"
         "b&&b.click()}})()")
# scroll so the element whose own text starts with `text` sits `pad` px under the top of the window
TOP = ("(()=>{{const e=[...document.querySelectorAll({sel!r})].find(x=>x.textContent.trim().startsWith({text!r}));"
       "if(!e)return false;window.scrollTo(0,window.scrollY+e.getBoundingClientRect().top-{pad});return true}})()")

# the open drawer scrolled so its title is at its top and the arithmetic shows in full
DRAWER = ("(()=>{const h=[...document.querySelectorAll('h2,h3,.h,div')].find(x=>x.textContent.trim().startsWith('Counter to')"
          "&&x.children.length===0);if(!h)return false;let p=h.parentElement;while(p&&!(p.scrollHeight>p.clientHeight&&"
          "/auto|scroll/.test(getComputedStyle(p).overflowY)))p=p.parentElement;if(!p)return false;"
          "p.scrollTop+=h.getBoundingClientRect().top-p.getBoundingClientRect().top-16;return true})()")
# The voice note's "Filled: per" chip (a field name with no label yet) sits under the caption bar: the conversation
# heading goes CHAT_PAD px down, and FILLED reports where the chip is (it must be at or below the bar's top edge).
CHAT_PAD = 174  # measured: the chip is 379 px under the heading; the bar starts at 548
FILLED = ("(()=>{const e=[...document.querySelectorAll('.chip,.badge,span')].find(x=>x.textContent.trim().startsWith('Filled:'));"
          "const h=[...document.querySelectorAll('h2,h3,.h')].find(x=>x.textContent.trim().startsWith('Conversation with'));"
          "return e?{chip_top:Math.round(e.getBoundingClientRect().top),heading_top:Math.round(h.getBoundingClientRect().top),"
          "bar_top:Math.round(document.getElementById('gifcap').getBoundingClientRect().top)}:null})()")
# A scene: its caption and one or more (event id cut at, js to run before the shot (one step a line), seconds held). Two
# states in one scene show the same place on the page before and after a recorded event.
SG = PICK.format("Shree Ganesh")
SCENES = [
    ("A Hindi voice note arrives: SIE writes it out, reads the quote, matches the item.", [
        (20, SG + "\n" + TOP.format(sel="h2,h3,.h", text="Conversation with", pad=CHAT_PAD), 1.2),
        (25, SG + "\n" + TOP.format(sel="h2,h3,.h", text="Conversation with", pad=CHAT_PAD) + "\n" + FILLED, 2.8),
    ]),
    ("Each offer becomes one landed cost per tonne, computed in code, and the ranking updates.", [
        (20, TOP.format(sel=".eyebrow,h2,h3,div", text="Offers, ranked", pad=76), 1.0),
        (25, TOP.format(sel=".eyebrow,h2,h3,div", text="Offers, ranked", pad=76), 2.6),
    ]),
    ("The counter-offer, with the arithmetic behind it in plain Python.", [
        (25, "window.scrollTo(0,0)\n" + CLICK.format("Why this price?") + "\n" + DRAWER, 3.2),
    ]),
    ("The deal waits for the owner: nothing that commits money is sent before they approve.", [
        (41, "window.scrollTo(0,0)", 3.2),
    ]),
]

CAPTION = """(()=>{{let c=document.getElementById('gifcap');if(!c){{c=document.createElement('div');c.id='gifcap';
document.body.appendChild(c)}}
c.style.cssText='position:fixed;left:0;right:0;bottom:0;z-index:99999;display:flex;align-items:center;gap:12px;'+
'padding:12px 20px;background:var(--brand);color:#fff;font:600 18px/1.35 var(--f);box-shadow:0 -6px 18px -8px rgba(0,0,0,.35)';
c.innerHTML='<span style="flex:none;display:inline-grid;place-items:center;width:28px;height:28px;border-radius:999px;'+
'background:var(--haldi);color:var(--ink);font-weight:800">{n}</span><span style="flex:1">{text}</span>'+
'<span style="flex:none;font:500 14px var(--f);opacity:.85">recorded session</span>';
document.body.style.paddingBottom='80px'}})()"""


def stage(live: Path, cuts: Path) -> tuple[str, dict[int, Path]]:
    """Copy run 10 under a fresh run id and cut one copy per event a still shows; returns the run id and the cuts."""
    src = next(SESSIONS.glob("run10/live-*"))
    rs.SUFFIX.setdefault("gif", "0g18")
    run = rs._session(src, live, "gif")
    from molbhav.ui import replay

    out = {}
    for upto in sorted({s[0] for _c, states in SCENES for s in states}):
        d = cuts / str(upto)
        shutil.copytree(live / run, d)
        replay.cut(d, upto, last=False)
        out[upto] = d
    return run, out


def swap(live_dir: Path, step: Path) -> None:
    """Put one cut's rows in the served session (before the page is loaded)."""
    for n in ("run.db", "sie_usage.jsonl", "spend.jsonl"):
        if (step / n).exists():
            tmp = live_dir / f".{n}.swap"
            shutil.copy2(step / n, tmp)
            os.replace(tmp, live_dir / n)
        else:
            (live_dir / n).unlink(missing_ok=True)


def shoot(out: Path, probe: list[int] | None = None) -> list[tuple[int, list[tuple[Path, float]]]]:
    """Serve the copy, shoot every state of every scene; returns [(scene index, [(png, hold)])]."""
    tmp = Path(tempfile.mkdtemp(prefix="molbhav-gif-"))
    live, cuts = tmp / "live", tmp / "cuts"
    live.mkdir()
    cuts.mkdir()
    run, steps = stage(live, cuts)
    env = dict(os.environ, MOLBHAV_LIVE_DIR=str(live), MOLBHAV_PARSER="rules", MOLBHAV_SIE_MODE="off",
               MOLBHAV_PUBLIC_URL="off", MOLBHAV_REPLAY_DIR=str(tmp / "replay"), MOLBHAV_NO_RESUME="1")
    port, cport = rs._free_port(), rs._free_port()
    fx = tmp / "f.db"
    subprocess.run([sys.executable, "-c", f"from molbhav.ui import fixture; fixture.build({str(fx)!r})"], cwd=REPO,
                   check=True, env=env)
    log = open(tmp / "ui.log", "w")  # noqa: SIM115  # held for the server's lifetime
    ui = subprocess.Popen([sys.executable, "-m", "molbhav.cli", "ui", "serve", "--db", str(fx), "--run", "fixture-run",
                           "--port", str(port)], cwd=REPO, env=env, stdout=log, stderr=subprocess.STDOUT)
    ch = subprocess.Popen(["nice", "google-chrome", "--headless=new", "--no-sandbox", "--disable-gpu", "--hide-scrollbars",
                           f"--remote-debugging-port={cport}", f"--user-data-dir={tmp}/prof", "--lang=en-IN", "about:blank"],
                          env=dict(os.environ, LANG="en_IN.UTF-8", LANGUAGE="en_IN:en"),
                          stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)
    base = f"http://127.0.0.1:{port}"
    shots: list[tuple[int, list[tuple[Path, float]]]] = []
    try:
        for _ in range(80):
            try:
                tabs = json.load(urllib.request.urlopen(f"http://127.0.0.1:{cport}/json"))
                page = next(t for t in tabs if t["type"] == "page")
                urllib.request.urlopen(base + "/api/console/config")
                break
            except Exception:  # noqa: BLE001
                time.sleep(0.5)
        c = Cdp(page["webSocketDebuggerUrl"])
        c.call("Page.enable")
        c.call("Emulation.setDeviceMetricsOverride", width=W, height=H, deviceScaleFactor=SCALE, mobile=False)
        for pw in probe or []:  # the approval card at other widths (layout check), scale 1
            c.call("Emulation.setDeviceMetricsOverride", width=pw, height=H, deviceScaleFactor=1, mobile=False)
            swap(live / run, steps[SCENES[-1][1][0][0]])
            c.call("Page.navigate", url=f"{base}/console?guide=0&run={run}")
            time.sleep(3)
            c.ev("show('neg')")
            time.sleep(1.5)
            (out / f"probe-approve-{pw}.png").write_bytes(base64.b64decode(c.call("Page.captureScreenshot", format="png")["data"]))
        if probe:
            return []
        for n, (caption, states) in enumerate(SCENES):
            got = []
            for k, (upto, js, hold) in enumerate(states):
                swap(live / run, steps[upto])
                c.call("Page.navigate", url=f"{base}/console?guide=0&run={run}")
                time.sleep(3)
                c.ev("show('neg')")
                time.sleep(1.5)
                c.ev(CAPTION.format(n=n + 1, text=caption.replace("'", "\\'")))
                for part in js.split("\n"):  # pick a card, then scroll: each after the page has redrawn
                    if part:
                        v = c.ev(part)
                        if isinstance(v, dict):
                            print("  ", v)
                        time.sleep(1.2)
                c.ev("document.getAnimations().forEach(x=>{try{if(x.effect.getComputedTiming().iterations!==Infinity)"
                     "x.finish()}catch(e){}})")
                time.sleep(0.3)
                r = c.call("Page.captureScreenshot", format="png")
                p = out / f"still-{n + 1}{'ab'[k] if len(states) > 1 else ''}.png"
                p.write_bytes(base64.b64decode(r["data"]))
                got.append((p, hold))
                print("still", p.name, Image.open(p).size)
            shots.append((n, got))
    finally:
        ui.terminate()
        ch.terminate()
        log.close()
        time.sleep(0.5)
        shutil.rmtree(tmp, ignore_errors=True)
    return shots


def frames(shots: list[tuple[int, list[tuple[Path, float]]]], work: Path) -> Path:
    """A constant-rate frame sequence (FPS): each still repeated for its hold, and a hard cut from one to the next (no
    two screens are ever blended: within a scene the cut is the console's own update). Repeats are hard links."""
    if work.exists():
        shutil.rmtree(work)
    work.mkdir(parents=True)
    i = 0

    def add(im: Image.Image | Path, n: int) -> None:
        nonlocal i
        first = work / f"f{i:04d}.png"
        if isinstance(im, Path):
            shutil.copy2(im, first)
        else:
            im.save(first)
        i += 1
        for _ in range(n - 1):
            os.link(first, work / f"f{i:04d}.png")
            i += 1

    start = 0
    for n, states in shots:
        for k, (p, hold) in enumerate(states):
            im = Image.open(p).convert("RGB")
            if n == 0 and k == len(states) - 1:
                start = i  # the loop starts on the first scene's answered state, the strongest first frame
            add(im, max(1, round(hold * FPS)))
    # rotate: the first frame GitHub shows (and shows still, before the GIF loads) is the read voice note; the empty
    # chat before it plays at the end, and the loop cuts from it to the voice note arriving
    names = sorted(work.glob("f*.png"))
    tmp = work / "rot"
    tmp.mkdir()
    for j, f in enumerate(names[start:] + names[:start]):
        f.rename(tmp / f"f{j:04d}.png")
    for f in tmp.iterdir():
        f.rename(work / f.name)
    tmp.rmdir()
    return work / "f%04d.png"


def encode(lst: Path, dst: Path, width: int, dither: str) -> int:
    vf = (f"scale={width}:-1:flags=lanczos,split[a][b];[a]palettegen=stats_mode=diff:max_colors=256[p];"
          f"[b][p]paletteuse=dither={dither}:diff_mode=rectangle")
    subprocess.run(["nice", "-n", "10", "ffmpeg", "-y", "-loglevel", "error", "-framerate", str(FPS), "-i", str(lst),
                    "-vf", vf, "-loop", "0", str(dst)], check=True)
    return dst.stat().st_size


def main(argv: list[str] | None = None) -> int:
    ap = argparse.ArgumentParser()
    ap.add_argument("--out", type=Path, default=REPO / "demo" / "out" / "readme-gif")
    ap.add_argument("--stills-only", action="store_true")
    ap.add_argument("--probe", default="", help="comma-separated widths: shoot only the last scene at each, scale 1")
    ap.add_argument("--from-stills", action="store_true", help="encode the stills already in --out")
    ap.add_argument("--width", type=int, default=W * SCALE, help="GIF width in pixels (shown at 838 on GitHub)")
    ap.add_argument("--dither", default="bayer:bayer_scale=4")
    a = ap.parse_args(argv)
    a.out.mkdir(parents=True, exist_ok=True)
    if a.from_stills:
        shots = []
        for n, (_cap, states) in enumerate(SCENES):
            names = [f"still-{n + 1}{'ab'[k] if len(states) > 1 else ''}.png" for k in range(len(states))]
            shots.append((n, [(a.out / nm, s[2]) for nm, s in zip(names, states)]))
    elif a.probe:
        shoot(a.out, [int(x) for x in a.probe.split(",")])
        return 0
    else:
        shots = shoot(a.out)
    if a.stills_only:
        return 0
    lst = frames(shots, a.out / "frames")
    n = encode(lst, OUT, a.width, a.dither)
    total = sum(h for _n, st in shots for _p, h in st)
    print(f"{OUT.relative_to(REPO)}  {n / 1e6:.2f} MB  about {total:.1f} s of holds")
    return 0


if __name__ == "__main__":
    os.environ.setdefault("MOLBHAV_NO_RESUME", "1")
    raise SystemExit(main())
