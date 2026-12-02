#!/usr/bin/env python3
"""Dry-run recorder: drives the owner's screen on a copy of one run in headless Chrome (one browser,
5 frames a second, no parallel renders), then burns the storyboard's captions in with ffmpeg.

Usage: uv run python demo/record.py [--run-dir bench/results/final-demo1] [--scene case1] [--out demo/out/demo1-dryrun.mp4]
The run folder is copied first; clicking Approve writes to the copy only. No agent is running, so
approving here releases nothing. It replays a finished run: threads are not shown arriving live.
"""

from __future__ import annotations

import argparse
import base64
import json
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
from molbhav.ui import demo as demo_mod

W, H, FPS, PORT_UI, PORT_CDP = 1600, 900, 5, 8795, 9333
BAR = 150  # caption bar below the screen, so captions never cover a pane
SECONDS = 45
# (start s, end s, js run once at start, caption index)
# Timeline: threads, what was read from each, the table and a formula trail, the counter, approval, PO JSON.
SCROLL = "document.querySelector('{sel}').scrollTop={y}"


def timeline() -> list[tuple[float, str]]:
    ev: list[tuple[float, str]] = []
    # 8-16 s: scroll the left pane down through S02 (photo) and S04 (ask)
    for i in range(8 * FPS, 16 * FPS):
        y = int(900 * (i - 8 * FPS) / (8 * FPS))
        ev.append((i / FPS, SCROLL.format(sel="#left", y=y)))
    # 16 s: open the formula trail on the first landed-cost cell
    ev.append((16.0, "document.querySelector('td.c').click()"))
    ev.append((16.2, SCROLL.format(sel="#mid", y=0)))
    # 26-34 s: back up the left pane to the S01 counter bubbles
    for i in range(26 * FPS, 32 * FPS):
        y = int(900 * (1 - (i - 26 * FPS) / (6 * FPS)))
        ev.append((i / FPS, SCROLL.format(sel="#left", y=y)))
    # 34 s: approve; 40 s: show the PO JSON
    ev.append((34.0, "[...document.querySelectorAll('button.ap')][0].click()"))
    ev.append((40.0, "document.querySelector('#pobtn').click()"))
    return sorted(ev)


def captions(storyboard: Path, scene_id: str) -> list[str]:
    sb = json.loads(storyboard.read_text())
    sc = next(s for s in sb["scenes"] if s["id"] == scene_id)
    f = demo_mod.facts(Path(sc.get("run_dir", sb["run_dir"])) / sc["scenario_id"])
    if f is None:
        raise SystemExit("run folder missing")
    return [t.format_map(demo_mod._Safe(f)) for t in sc["captions"]]


def srt(caps: list[str], seconds: int) -> str:
    # captions 1-3 from the storyboard, then a fixed note while the approval is clicked
    note = ("The owner approves on the screen. Dry run: no agent is running, so nothing is sent. "
            "The purchase order JSON is the structured output.")
    cuts = [0, 16, 26, 34, seconds]
    out = []
    for i, text in enumerate([*caps[:3], note]):
        out.append(f"{i + 1}\n{demo_mod._ts(cuts[i], ',')} --> {demo_mod._ts(cuts[i + 1], ',')}\n{text}\n")
    return "\n".join(out)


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
                return msg.get("result", {})


def main() -> int:
    ap = argparse.ArgumentParser()
    ap.add_argument("--run-dir", default="bench/results/final-demo1")
    ap.add_argument("--scene", default="case1")
    ap.add_argument("--storyboard", default="demo/storyboard.json")
    ap.add_argument("--out", default="demo/out/demo1-dryrun.mp4")
    a = ap.parse_args()
    out = ROOT / a.out
    out.parent.mkdir(parents=True, exist_ok=True)
    src = next(p for p in (ROOT / a.run_dir).glob("*") if (p / "run.json").exists())
    tmp = Path(tempfile.mkdtemp(prefix="molbhav-rec-"))
    work = tmp / "run"
    shutil.copytree(src, work)  # clicking Approve writes to this copy only
    (work / "run.db").touch()
    run_id = json.loads((work / "run.json").read_text())["run_id"]
    caps = captions(ROOT / a.storyboard, a.scene)
    (tmp / "caps.srt").write_text(srt(caps, SECONDS))
    ui = subprocess.Popen([sys.executable, "-m", "molbhav.cli", "ui", "serve", "--db", str(work / "run.db"),
                           "--run", run_id, "--port", str(PORT_UI)], cwd=ROOT,
                          stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)
    chrome = subprocess.Popen(["google-chrome", "--headless=new", "--no-sandbox", "--disable-gpu",
                               f"--remote-debugging-port={PORT_CDP}", f"--user-data-dir={tmp / 'prof'}",
                               f"--window-size={W},{H}", "about:blank"],
                              stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)
    try:
        for _ in range(60):
            try:
                tabs = json.load(urllib.request.urlopen(f"http://127.0.0.1:{PORT_CDP}/json"))
                page = next(t for t in tabs if t["type"] == "page")
                urllib.request.urlopen(f"http://127.0.0.1:{PORT_UI}/api/runs")
                break
            except Exception:  # noqa: BLE001  (waiting for both servers to come up)
                time.sleep(0.5)
        else:
            raise SystemExit("browser or screen did not start")
        cdp = Cdp(page["webSocketDebuggerUrl"])
        cdp.call("Emulation.setDeviceMetricsOverride", width=W, height=H, deviceScaleFactor=1, mobile=False)
        cdp.call("Page.navigate", url=f"http://127.0.0.1:{PORT_UI}/")
        time.sleep(3)
        events = timeline()
        frames = tmp / "frames"
        frames.mkdir()
        t0 = time.time()
        n = 0
        while (now := time.time() - t0) < SECONDS:
            while events and events[0][0] <= now:
                cdp.call("Runtime.evaluate", expression=events.pop(0)[1])
            shot = cdp.call("Page.captureScreenshot", format="jpeg", quality=72)
            (frames / f"f{n:05d}.jpg").write_bytes(base64.b64decode(shot["data"]))
            n += 1
            time.sleep(max(0.0, (n / FPS) - (time.time() - t0)))
        fps = n / (time.time() - t0)
        subprocess.run(["ffmpeg", "-y", "-hide_banner", "-loglevel", "error", "-framerate", f"{fps:.3f}",
                        "-i", str(frames / "f%05d.jpg"), "-vf",
                        (f"pad={W}:{H + BAR}:0:0:color=#0b141a,subtitles={tmp / 'caps.srt'}:force_style="
                        f"'FontName=DejaVu Sans,FontSize=9,Outline=0,Shadow=0,MarginV=22,Alignment=2,"
                        f"PrimaryColour=&HFFFFFF&'"), "-c:v", "libx264", "-preset", "veryfast", "-crf", "23",
                        "-pix_fmt", "yuv420p", "-movflags", "+faststart", str(out)], check=True)
        dur = subprocess.run(["ffprobe", "-v", "error", "-show_entries", "format=duration", "-of", "csv=p=0",
                              str(out)], capture_output=True, text=True, check=True).stdout.strip()
        print(f"{out} ({float(dur):.1f}s, {n} frames at {fps:.2f} fps)")
    finally:
        chrome.terminate()
        ui.terminate()
        shutil.rmtree(tmp, ignore_errors=True)
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
