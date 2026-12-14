#!/usr/bin/env python3
"""Step 2 of the video build: record the picture from the timeline, frame by frame, and encode it with the voice.

The timeline (demo/out/timeline.json, written by narrate.py from the measured audio) says, for every beat, when it
starts and what the screen shows. This script drives one headless Chrome through it at 30 frames a second by
*frame index*: for frame f it computes the state the page must be in (which pane, scroll position, what is
ringed, how far a fade has got, the caption, the SIE tag), applies it, and takes a lossless PNG. Nothing in the
page runs on a clock, so a slow capture cannot move the picture against the voice. A frame identical to the one
before is not captured again; the previous PNG is reused.

Picture: a 1280x720 CSS viewport at device scale 2, so every PNG is 2560x1440 with no scaling anywhere. The
caption strip, the scene header and the SIE tag are HTML in the page (stage.js), as sharp as the rest.

Checks while recording (any failure aborts, nothing is encoded):
- redaction: phone numbers and GSTINs are boxed in the page before capture; the page text is scanned on every
  captured frame and a visible one stops the recording. Frames with a box on screen are listed in
  demo/out/demo-final.redactions.txt.
- picture against voice: in the middle of every shot, the ringed element must exist, lie fully inside the frame
  above the caption strip, be set in at least 15 CSS px, and contain the shot's `expect` strings; the caption on
  screen must be the sentence being spoken; the SIE tag must name a model the screen shows. The table of these
  checks goes to demo/out/picture-checks.json.

Usage:
  nice -n 10 uv run python demo/record_all.py            # frames + encode -> demo/out/demo-final.mp4
  uv run python demo/record_all.py --stills [--scene case2]  # one PNG per shot and the checks, no video
Run folders are copied first, and no agent is running, so nothing on screen can change a recorded run.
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

from websockets.sync.client import connect

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "src"))
sys.path.insert(0, str(ROOT / "demo"))
import pages
import sie_console

from molbhav.ui import timeline as T

W, H, SCALE, FPS = 1280, 720, 2, T.FPS
PORT_UI, PORT_CDP = 8795, 9333
MIN_PX = 15
OUT = ROOT / "demo" / "out"
CRFS = (15, 16, 17, 18, 19, 20)
MAX_BYTES = 95 * 1024 * 1024

# Boxes phone and GSTIN shapes in every text node, now and whenever the page changes.
REDACT_JS = r"""(()=>{const RE=/(\+91[\s\d]{10,14}\d)|(\b\d{2}[A-Z]{5}\d{4}[A-Z][A-Z\d]Z[A-Z\d]\b)/g;
function fix(root){if(!root)return;const w=document.createTreeWalker(root,NodeFilter.SHOW_TEXT);const hits=[];let n;
 while((n=w.nextNode())){const p=n.parentElement;if(p&&p.closest('.mred,script,style'))continue;RE.lastIndex=0;if(RE.test(n.nodeValue))hits.push(n)}
 for(const t of hits){const s=t.nodeValue,f=document.createDocumentFragment();let last=0,m;RE.lastIndex=0;
  while((m=RE.exec(s))){f.append(s.slice(last,m.index));const sp=document.createElement('span');sp.className='mred';
   sp.textContent='hidden';f.append(sp);last=m.index+m[0].length}f.append(s.slice(last));t.replaceWith(f)}}
// runs before the document exists: define everything first, touch the DOM only once it is there
window.__redVisible=()=>[...document.querySelectorAll('.mred,.red')].filter(e=>{const r=e.getBoundingClientRect();
 if(!r.width)return false;const sc=e.closest('section');const b=sc?sc.getBoundingClientRect():{top:0,bottom:innerHeight};
 return r.bottom>Math.max(0,b.top)&&r.top<Math.min(innerHeight,b.bottom)}).length;
// a phone number or GSTIN anywhere in the rendered text, or in any text node at all (shown or not)
window.__leak=()=>{RE.lastIndex=0;if(RE.test(document.body?document.body.innerText:''))return true;
 const w=document.createTreeWalker(document.body,NodeFilter.SHOW_TEXT);let n;
 while((n=w.nextNode())){const p=n.parentElement;if(p&&p.closest('script,style'))continue;RE.lastIndex=0;if(RE.test(n.nodeValue))return true}
 for(const e of document.querySelectorAll('[title],[alt],[placeholder]'))for(const a of ['title','alt','placeholder']){RE.lastIndex=0;if(RE.test(e.getAttribute(a)||''))return true}
 return false};
new MutationObserver(()=>fix(document.body)).observe(document,{childList:true,subtree:true,characterData:true});
document.addEventListener('DOMContentLoaded',()=>{fix(document.body);const st=document.createElement('style');
 st.textContent='.mred{background:#000;color:#555;border:1px solid #333;padding:0 .8em;font-size:15px;'+
 'border-radius:2px;white-space:nowrap}';document.head.append(st)});})()"""


class Cdp:
    def __init__(self, url: str):
        self.ws = connect(url, max_size=None)
        self.n = 0

    def call(self, method: str, **params):
        self.n += 1
        self.ws.send(json.dumps({"id": self.n, "method": method, "params": params}))
        while True:
            msg = json.loads(self.ws.recv())
            if msg.get("id") == self.n:
                if "error" in msg:
                    raise RuntimeError(f"{method}: {msg['error']}")
                return msg.get("result", {})

    def ev(self, expr: str, wait: bool = False):
        r = self.call("Runtime.evaluate", expression=expr, returnByValue=True, awaitPromise=wait)
        if "exceptionDetails" in r:
            d = r["exceptionDetails"]
            raise RuntimeError(f"page error: {d.get('exception', {}).get('description') or d.get('text')}\n  in: {expr[:300]}")
        return r.get("result", {}).get("value")


def ease(x: float) -> float:
    x = min(max(x, 0.0), 1.0)
    return x * x * (3 - 2 * x)


def r3(x: float) -> float:
    return round(x, 3)


class Recorder:
    """The state of the page for the current frame, and the transitions that are moving it."""

    def __init__(self, cdp: Cdp, tl: dict, frames: Path | None, stills: Path):
        self.cdp, self.tl, self.frames, self.stills = cdp, tl, frames, stills
        self.s: dict = {}
        self.sent: str | None = None
        self.tracks: list = []  # callables f -> bool (True while still running)
        self.frame_png: list[str] = []
        self.png_n = 0
        self.last_png: str | None = None
        self.redactions: list[tuple[int, str, int]] = []
        self.caps: list[int] = []  # per frame: index of the caption cue the page showed (-1 none, -2 not a cue of that moment)
        self.last_cap = -1
        self.checks: list[dict] = []
        self.kind = ""
        self.scroll = "centre"

    # ---- state
    def reset(self, label: str, anims: list[str]) -> None:
        self.s = {"label": label, "tag": "", "cap": [], "veil": 1.0, "ring": 0.0, "dim": 0.0, "hl": [], "quiet": False,
                  "card": None, "cardA": 0.0, "anim": {a: 0.0 for a in anims}, "scroll": {}, "view": None}
        self.sent = None
        self.tracks = []

    def push(self) -> bool:
        """Send the state to the page if it changed. Returns whether it did."""
        s = self.s
        wire = {k: s[k] for k in ("label", "tag", "cap", "veil", "ring", "dim", "hl", "quiet", "card", "cardA", "anim")}
        wire["scroll"] = [{"id": k, "top": v} for k, v in s["scroll"].items()]
        blob = json.dumps(wire, ensure_ascii=False, sort_keys=True)
        key = blob + "|" + str(s["view"])
        if key == self.sent:
            return False
        self.cdp.ev(f"__stage.set({blob})")
        self.sent = key
        return True

    def set_view(self, view: str | None) -> None:
        if view and view != self.s["view"]:
            self.cdp.ev(f"__page.view({json.dumps(view)})")
            self.s["view"] = view

    def plan(self, hl: list[dict]) -> dict | None:
        return self.cdp.ev(f"__stage.plan({json.dumps(hl, ensure_ascii=False)},{json.dumps(self.scroll)})") if hl else None

    # ---- transitions
    def fade(self, key: str, f0: int, n: int, a: float, b: float, sub: str | None = None):
        def step(f: int) -> bool:
            p = ease((f - f0 + 1) / n) if n else 1.0
            v = r3(a + (b - a) * p)
            if sub is None:
                self.s[key] = v
            else:
                self.s[key][sub] = v
            return f - f0 + 1 < n
        return step

    def start_shot(self, sh: dict, f: int) -> None:
        """Begin a shot at frame f: reveal what it shows, bring its targets into view, ring them."""
        s = self.s
        hl, quiet, card = sh.get("hl", []), bool(sh.get("quiet")), sh.get("card")
        switch = self.kind == "case" and ((sh.get("view") or s["view"]) != s["view"] or card != s["card"])
        shows = [(x["name"], max(1, round(x.get("dur", 0.4) * FPS))) for x in sh.get("show", [])]
        if switch:
            # a different pane or layout: veil the content, change it behind the veil, lift the veil
            def step(fr: int, f0=f, done=[False]) -> bool:  # noqa: B006
                k = fr - f0
                if k < 5:
                    s["veil"] = r3(ease((k + 1) / 5))
                    s["ring"] = s["dim"] = r3(min(s["ring"], 1 - s["veil"]))
                    s["cardA"] = r3(min(s["cardA"], 1 - s["veil"]))
                    return True
                if not done[0]:
                    done[0] = True
                    self.set_view(sh.get("view"))
                    for name, _ in shows:
                        s["anim"][name] = 1.0
                    s.update(hl=hl, quiet=quiet, ring=0.0, dim=0.0, card=card, cardA=1.0 if card else 0.0)
                    self.push()
                    p = self.plan(hl)
                    if p:
                        s["scroll"][p["id"]] = p["to"]
                if k < 11:
                    s["veil"] = r3(1 - ease((k - 4) / 6))
                if 9 <= k:
                    s["ring"] = r3(ease((k - 8) / 7))
                    s["dim"] = r3(0.5 * s["ring"])
                return k < 15
            self.tracks.append(step)
            return
        for name, n in shows:
            s["anim"][name] = max(s["anim"].get(name, 0.0), 0.001)  # in the layout from now on, still invisible
            self.tracks.append(self.fade("anim", f, n, 0.0, 1.0, name))
        same = hl == s["hl"] and quiet == s["quiet"]
        if same and not shows:
            return
        old_ring = s["ring"]
        self.push()
        p = self.plan(hl)
        dist = abs(p["to"] - p["from"]) if p else 0
        n_scroll = 0 if not dist else min(24, 12 + dist // 150)

        def step(fr: int, f0=f, swapped=[same]) -> bool:  # noqa: B006
            k = fr - f0
            if not same and k < 3:  # the old ring goes first
                s["ring"] = r3(old_ring * (1 - ease((k + 1) / 3)))
                s["dim"] = r3(0.5 * s["ring"])
            if not swapped[0] and k >= (3 if old_ring else 0):
                swapped[0] = True
                s.update(hl=hl, quiet=quiet, ring=0.0, dim=0.0)
            if p and n_scroll:
                s["scroll"][p["id"]] = round(p["from"] + (p["to"] - p["from"]) * ease((k + 1) / n_scroll))
            a = max(3, n_scroll - 5)  # the new ring arrives as the scroll settles
            if not same and k >= a:
                s["ring"] = r3(ease((k - a + 1) / 7))
                s["dim"] = r3(0.5 * s["ring"])
            return k < max(a + 7, n_scroll) - 1
        self.tracks.append(step)

    # ---- one frame
    def shoot(self, f: int, scene: str, force_png: bool = False) -> None:
        changed = self.push()
        if self.frames is None and not force_png:
            return
        if changed or self.last_png is None or force_png and self.frames is None:
            self.cdp.ev("new Promise(r=>requestAnimationFrame(()=>requestAnimationFrame(r)))", wait=True)
            vis = self.cdp.ev("window.__redVisible?window.__redVisible():-1")
            leak = self.cdp.ev("window.__leak?window.__leak():null")
            if vis == -1 or leak is not False:  # redaction script missing, or a phone/GSTIN is in the page
                raise SystemExit(f"frame {f} ({scene}): redaction not in effect (boxes {vis}, leak {leak})")
            shown = self.cdp.ev("[...document.querySelectorAll('#st-cap div')].map(d=>d.textContent)")
            self.last_cap = -1 if not shown else next(
                (i for i, c in enumerate(self.tl["captions"]) if c["lines"] == shown
                 and T.frame(c["start"]) <= f < T.frame(c["end"])), -2)
            shot = self.cdp.call("Page.captureScreenshot", format="png", optimizeForSpeed=True)
            name = f"u{self.png_n:05d}.png"
            ((self.frames or self.stills) / name).write_bytes(base64.b64decode(shot["data"]))
            self.png_n += 1
            self.last_png, self.last_vis = name, vis
        if self.frames is not None:
            self.frame_png.append(self.last_png)
            self.caps.append(self.last_cap)
            if self.last_vis:
                self.redactions.append((f, scene, self.last_vis))

    def check(self, f: int, beat: dict, k: int, sh: dict, cue: list[str]) -> None:
        res = self.cdp.ev(f"__stage.check({json.dumps(sh.get('expect', []), ensure_ascii=False)},{MIN_PX},"
                          f"{json.dumps(beat['tag_ids'])})")
        if res["caption"] != cue:
            res["ok"] = False
            res["problems"].append(f"caption on screen {res['caption']} is not the sentence being spoken {cue}")
        if res["captionFont"] < 22:
            res["ok"] = False
            res["problems"].append(f"caption type {res['captionFont']}px under 22px")
        if res["tag"] != beat["tag"]:
            res["ok"] = False
            res["problems"].append(f"SIE tag on screen '{res['tag']}' is not '{beat['tag']}'")
        still = f"{beat['id']}-{k + 1}.png"
        src = (self.frames or self.stills) / self.last_png
        dst = self.stills / still
        if dst.exists():
            dst.unlink()
        shutil.copyfile(src, dst)
        self.checks.append({"beat": beat["id"], "shot": k + 1, "frame": f, "t": r3(f / FPS), "start": beat["start"],
                            "end": beat["end"], "text": beat["text"], "at": sh.get("at"), "view": self.s["view"],
                            "hl": [h["sel"] + (f" :: {h['text']}" if h.get("text") else "") for h in sh.get("hl", [])],
                            "quiet": bool(sh.get("quiet")), "expect": sh.get("expect", []), "ok": res["ok"],
                            "problems": res["problems"], "targets": res["targets"], "caption": res["caption"],
                            "tag": res["tag"], "still": still})
        if not res["ok"]:
            (OUT / "picture-checks.json").write_text(json.dumps(self.checks, ensure_ascii=False, indent=1))
            raise SystemExit(f"picture check failed at {beat['id']} shot {k + 1} (frame {f}, {f / FPS:.2f} s):\n  "
                             + "\n  ".join(res["problems"]) + f"\n  frame saved as {dst}")


def wait_for(fn, what: str, tries: int = 80, pause: float = 0.25):
    for _ in range(tries):
        try:
            v = fn()
            if v:
                return v
        except Exception:  # noqa: BLE001, S110  (still starting)
            pass
        time.sleep(pause)
    raise SystemExit(f"timed out waiting for {what}")


def record(tl: dict, frames: Path | None, stills: Path, only: set[str] | None, tmp: Path) -> Recorder:
    from molbhav.ui import deck

    stage_js = (ROOT / "demo" / "stage.js").read_text()
    chrome = subprocess.Popen(["google-chrome", "--headless=new", "--no-sandbox", "--disable-gpu", "--hide-scrollbars",
                               "--force-color-profile=srgb", "--font-render-hinting=none",
                               f"--remote-debugging-port={PORT_CDP}", f"--user-data-dir={tmp / 'prof'}",
                               f"--window-size={W},{H}", "--lang=en-IN", "about:blank"],
                              env=dict(os.environ, LANG="en_IN.UTF-8", LANGUAGE="en_IN:en"),  # the owner's locale: dates read dd/mm
                              stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)
    ui: subprocess.Popen | None = None
    try:
        page = wait_for(lambda: next(t for t in json.load(urllib.request.urlopen(f"http://127.0.0.1:{PORT_CDP}/json"))
                                     if t["type"] == "page"), "the browser")
        cdp = Cdp(page["webSocketDebuggerUrl"])
        cdp.call("Emulation.setDeviceMetricsOverride", width=W, height=H, deviceScaleFactor=SCALE, mobile=False)
        cdp.call("Page.enable")  # without it, Chrome does not run scripts added for new documents
        cdp.call("Page.addScriptToEvaluateOnNewDocument", source=REDACT_JS)
        cdp.call("Page.addScriptToEvaluateOnNewDocument", source=stage_js)
        rec = Recorder(cdp, tl, frames, stills)
        beats_of: dict[str, list[dict]] = {}
        for b in tl["beats"]:
            beats_of.setdefault(b["scene"], []).append(b)
        t0 = time.time()
        for sc in tl["scenes"]:
            f0, f1 = T.frame(sc["start"]), T.frame(sc["end"])
            if only and sc["id"] not in only:
                continue
            beats = beats_of[sc["id"]]
            rec.kind, rec.scroll = sc["kind"], sc.get("scroll", "centre")
            # ---- the scene's page
            if sc["kind"] == "case":
                src = ROOT / sc["run_dir"] / sc["scenario_id"]
                work = tmp / f"run-{sc['id']}"
                shutil.copytree(src, work)
                run_id = json.loads((work / "run.json").read_text())["run_id"]
                ui = subprocess.Popen([sys.executable, "-m", "molbhav.cli", "ui", "serve", "--db", str(work / "run.db"),
                                       "--run", run_id, "--port", str(PORT_UI)], cwd=ROOT,
                                      stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)
                wait_for(lambda: urllib.request.urlopen(f"http://127.0.0.1:{PORT_UI}/api/runs"), "the owner's screen")
                url, anims = f"http://127.0.0.1:{PORT_UI}/?record=1", []
            else:
                if sc["kind"] == "sie":
                    doc, sizes = sie_console.page((ROOT / sc["source"]).read_text())
                    anims = [f"b{i}" for i in range(len(sizes))]
                elif sc["kind"] == "intro":
                    doc, anims = pages.intro_page(), pages.INTRO_ANIMS
                elif sc["kind"] == "measured":
                    doc, anims = pages.measured_page(tl["summary"]), pages.MEASURED_ANIMS
                else:
                    doc, anims = pages.outro_page([x for x in deck.LINKS if x[0] != "Video"]), pages.OUTRO_ANIMS
                p = tmp / f"{sc['id']}.html"
                p.write_text(doc)
                url = p.as_uri()
            cdp.call("Page.navigate", url=url)
            wait_for(lambda: cdp.ev("document.readyState==='complete'&&!!window.__stage&&document.fonts.status==='loaded'"
                                    "&&[...document.images].every(i=>i.complete&&i.naturalWidth>0)"
                                    "&&(!document.documentElement.classList.contains('rec')||(!!window.__page&&__page.ready()))"),
                     f"the page of scene {sc['id']}")
            first = beats[0]["shots"][0]
            anims = sorted({*anims, *(x["name"] for b in beats for sh in b["shots"] for x in sh.get("show", []))})
            rec.reset(sc.get("label", ""), anims)
            for x in first.get("show", []):  # what the first sentence is about is there when the scene fades in
                rec.s["anim"][x["name"]] = 1.0
            rec.set_view(first.get("view"))
            rec.push()
            rec.tracks.append(rec.fade("veil", f0, 7, 1.0, 0.0))
            # ---- shots and their check frames, by frame index
            starts: dict[int, list[tuple[dict, int, dict]]] = {}
            pending: list[dict] = []
            for b in beats:
                for k, sh in enumerate(b["shots"]):
                    fa, fb = T.frame(sh["start"]), T.frame(sh["end"])
                    starts.setdefault(fa, []).append((b, k, sh))
                    pending.append({"beat": b, "k": k, "sh": sh, "at": (fa + fb) // 2, "last": fb - 1})
            fade_out = f1 - 6
            for f in range(f0, f1):
                for b, k, sh in starts.get(f, []):
                    if b is beats[0] and k == 0:
                        sh = sh | {"show": []}
                    rec.start_shot(sh, f)
                if f == fade_out:
                    rec.tracks.append(rec.fade("veil", f, 6, rec.s["veil"], 1.0))
                rec.tracks = [t for t in rec.tracks if t(f)]
                cur = next((b for b in beats if T.frame(b["start"]) <= f < T.frame(b["end"])), None)
                cue = next((c["lines"] for b in beats for c in b["cues"] if T.frame(c["start"]) <= f < T.frame(c["end"])), [])
                rec.s["cap"] = cue
                # the SIE tag stays up across the gap when the next sentence carries the same one
                tag = ""
                for i, b in enumerate(beats):
                    nxt = beats[i + 1] if i + 1 < len(beats) else None
                    until = T.frame(nxt["start"]) if nxt and nxt["tag"] == b["tag"] else T.frame(b["end"])
                    if b["tag"] and T.frame(b["start"]) <= f < until:
                        tag = b["tag"]
                rec.s["tag"] = tag
                due = [c for c in pending if f >= c["at"] and len(rec.tracks) == 0 and f < fade_out and cur is c["beat"]]
                rec.shoot(f, sc["id"], force_png=bool(due))
                for c in due:
                    rec.check(f, c["beat"], c["k"], c["sh"], cue)
                    pending.remove(c)
                late = [c for c in pending if f >= c["last"]]
                if late:
                    c = late[0]
                    raise SystemExit(f"{c['beat']['id']} shot {c['k'] + 1} is too short for its transition "
                                     f"(frames {T.frame(c['sh']['start'])}-{c['last']}); give it more words or drop a shot")
                if frames is not None and f % 300 == 0:
                    print(f"  {sc['id']:9} frame {f:5d}/{tl['frames']}  {rec.png_n} PNGs  {time.time() - t0:5.0f} s", flush=True)
            if ui is not None:
                ui.terminate()
                ui.wait(timeout=10)
                ui = None
        return rec
    finally:
        chrome.terminate()
        if ui is not None:
            ui.terminate()


def encode(frames: Path, rec: Recorder, tl: dict, audio: Path, out: Path) -> dict:
    """Frames (by symlink, one per video frame) + the voice track -> H.264 High 2560x1440 at 30 fps."""
    seq = frames / "seq"
    seq.mkdir()
    for i, name in enumerate(rec.frame_png):
        os.symlink(frames / name, seq / f"f{i:06d}.png")
    vf = ("scale=in_range=full:out_range=tv:out_color_matrix=bt709:flags=accurate_rnd+full_chroma_int,format=yuv420p,"
          "setparams=range=tv:colorspace=bt709:color_primaries=bt709:color_trc=bt709")
    for crf in CRFS:
        subprocess.run(["nice", "-n", "10", "ffmpeg", "-y", "-hide_banner", "-loglevel", "error", "-framerate", str(FPS),
                        "-i", str(seq / "f%06d.png"), "-i", str(audio), "-map", "0:v:0", "-map", "1:a:0", "-vf", vf,
                        "-c:v", "libx264", "-profile:v", "high", "-preset", "slow", "-crf", str(crf), "-g", str(5 * FPS),
                        "-pix_fmt", "yuv420p", "-colorspace", "bt709", "-color_primaries", "bt709", "-color_trc", "bt709",
                        "-color_range", "tv", "-x264-params", "colorprim=bt709:transfer=bt709:colormatrix=bt709",
                        "-threads", "6", "-c:a", "aac", "-b:a", "192k", "-ar", "48000", "-ac", "2",
                        "-movflags", "+faststart", str(out)], check=True)
        size = out.stat().st_size
        if size <= MAX_BYTES:
            break
        print(f"  crf {crf}: {size / 1e6:.1f} MB is over {MAX_BYTES / 1e6:.0f} MB, trying a higher crf")
    else:
        raise SystemExit("the video does not fit under the size limit even at the highest crf tried")
    shutil.rmtree(seq)
    return {"crf": crf, "bytes": size}


def main() -> int:
    ap = argparse.ArgumentParser()
    ap.add_argument("--storyboard", default="demo/storyboard.json")
    ap.add_argument("--out", default="demo/out/demo-final.mp4")
    ap.add_argument("--stills", action="store_true", help="one PNG per shot and the picture checks; no video")
    ap.add_argument("--scene", action="append", help="with --stills: only these scenes")
    ap.add_argument("--keep-frames", action="store_true")
    a = ap.parse_args()
    sb_path = ROOT / a.storyboard
    sb = json.loads(sb_path.read_text())
    missing = [f"{sc['id']}: {sc['run_dir']}/{sc['scenario_id']}" for sc in sb["scenes"] if sc["kind"] == "case"
               and not (ROOT / sc["run_dir"] / sc["scenario_id"] / "run.json").exists()]
    if missing:
        raise SystemExit("run folders without run.json, not recording:\n  " + "\n  ".join(missing))
    OUT.mkdir(parents=True, exist_ok=True)
    tl_path = OUT / "timeline.json"
    if a.stills and not tl_path.exists():  # layout work before any audio exists: lengths guessed from the text
        bd = T.board(sb_path)
        tl = T.schedule(bd, T.estimate_clips(bd))
    elif not tl_path.exists():
        raise SystemExit("no demo/out/timeline.json; run demo/narrate.py first (or demo/build.py for everything)")
    else:
        tl = json.loads(tl_path.read_text())
        fresh = T.board(sb_path)
        if [(b["id"], b["say"], b["shots"]) for b in fresh["beats"]] != [
                (b["id"], b["say"], [{k: v for k, v in sh.items() if k not in ("start", "end", "placed")} for sh in b["shots"]])
                for b in tl["beats"]]:
            if not a.stills:
                raise SystemExit("demo/out/timeline.json is older than the storyboard; run demo/narrate.py again")
            tl = T.schedule(fresh, {b["id"]: {"dur": b["clip_s"], "pauses": []} for b in tl["beats"]}
                            if [b["id"] for b in fresh["beats"]] == [b["id"] for b in tl["beats"]]
                            else T.estimate_clips(fresh))
    tl["summary"] = sb["summary"]
    stills = OUT / "stills"
    if stills.exists():
        shutil.rmtree(stills)
    stills.mkdir()
    tmp = Path(tempfile.mkdtemp(prefix="molbhav-rec-"))
    frames = None if a.stills else OUT / "frames"
    if frames is not None:
        if frames.exists():
            shutil.rmtree(frames)
        frames.mkdir()
    try:
        rec = record(tl, frames, stills, set(a.scene) if a.scene else None, tmp)
        (OUT / "picture-checks.json").write_text(json.dumps(rec.checks, ensure_ascii=False, indent=1))
        bad = [c for c in rec.checks if not c["ok"]]
        print(f"picture checks: {len(rec.checks) - len(bad)} of {len(rec.checks)} shots pass")
        if a.stills:
            for p in stills.glob("u*.png"):
                p.unlink()
            return 1 if bad else 0
        if len(rec.frame_png) != tl["frames"]:
            raise SystemExit(f"{len(rec.frame_png)} frames recorded, timeline has {tl['frames']}")
        (OUT / "frames.json").write_text(json.dumps({"fps": FPS, "frames": rec.frame_png, "caps": rec.caps}))
        out = ROOT / a.out
        log = out.with_suffix(".redactions.txt")
        log.write_text("frame\tseconds\tscene\tboxes on screen\n" + "".join(
            f"{k}\t{k / FPS:.2f}\t{s}\t{v}\n" for k, s, v in rec.redactions))
        t0 = time.time()
        enc = encode(frames, rec, tl, OUT / "narration.wav", out)
        print(f"{out}: {tl['frames']} frames ({rec.png_n} captured), crf {enc['crf']}, {enc['bytes'] / 1e6:.1f} MB, "
              f"encoded in {time.time() - t0:.0f} s")
    finally:
        shutil.rmtree(tmp, ignore_errors=True)
    return 0


if __name__ == "__main__":
    os.environ.setdefault("MOLBHAV_NO_RESUME", "1")  # copied or staged sessions here: the console must not restart their workers
    raise SystemExit(main())
