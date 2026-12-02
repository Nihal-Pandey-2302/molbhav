#!/usr/bin/env python3
"""Record the whole storyboard: title cards, each case on the owner's screen, the hold-out table, with the
storyboard's captions in a bar below. One headless Chrome, 5 frames a second, scenes in sequence.

Usage: uv run python demo/record_all.py [--out demo/out/demo-final.mp4]
Run folders are copied first, so clicking Approve never touches the originals; no agent is running, so
approving releases nothing. Captions come from `molbhav ui demo` (facts from the run folders).
"""

from __future__ import annotations

import argparse
import base64
import html
import json
import shutil
import subprocess
import sys
import tempfile
import time
import urllib.request
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "src"))
sys.path.insert(0, str(ROOT / "demo"))
from record import BAR, FPS, PORT_CDP, PORT_UI, Cdp, H, W

from molbhav.ui import demo as demo_mod

PAGE = ("<!doctype html><meta charset=utf-8><style>body{{margin:0;background:#0b141a;color:#e9edef;"
        "font:28px/1.5 system-ui,sans-serif;height:100vh;display:flex;flex-direction:column;align-items:center;"
        "justify-content:center;text-align:center;padding:0 8vw}}h1{{font-size:56px;margin:.2em}}"
        "table{{border-collapse:collapse;font-size:22px;margin-top:1em}}td,th{{border:1px solid #2a3942;"
        "padding:.35em .8em}}tr.f td{{color:#8696a0}}</style>{body}")


def md_table_html(md: Path) -> str:
    rows = [ln for ln in md.read_text().splitlines() if ln.startswith("|") and "---" not in ln]
    out = ["<table>"]
    for i, ln in enumerate(rows):
        cells = [c.strip() for c in ln.strip("|").split("|")]
        tag = "th" if i == 0 else "td"
        cls = ' class="f"' if i and cells[1] == "frozen" else ""
        out.append(f"<tr{cls}>" + "".join(f"<{tag}>{html.escape(c)}</{tag}>" for c in cells) + "</tr>")
    return "".join(out) + "</table>"


def title_page(tmp: Path, name: str, body: str) -> str:
    p = tmp / f"{name}.html"
    p.write_text(PAGE.format(body=body))
    return p.as_uri()


def case_actions(seconds: int) -> list[tuple[float, str]]:
    """Scroll the thread pane once through the run, open a formula trail, approve, show the PO JSON."""
    ev: list[tuple[float, str]] = []
    scroll_t = seconds * 0.72
    for i in range(int(scroll_t * FPS)):
        frac = i / (scroll_t * FPS)
        ev.append((i / FPS, (f"(()=>{{const e=document.querySelector('#left');"
                            f"e.scrollTop=(e.scrollHeight-e.clientHeight)*{frac:.4f}}})()")))
    ev.append((seconds * 0.25, "(document.querySelector('td.c')||{click(){}}).click()"))
    ev.append((seconds * 0.78, "(document.querySelector('button.ap')||{click(){}}).click()"))
    ev.append((seconds * 0.88, "(document.querySelector('#pobtn')||{click(){}}).click()"))
    return sorted(ev)


def main() -> int:
    ap = argparse.ArgumentParser()
    ap.add_argument("--storyboard", default="demo/storyboard.json")
    ap.add_argument("--out", default="demo/out/demo-final.mp4")
    a = ap.parse_args()
    sb_path = ROOT / a.storyboard
    sb = json.loads(sb_path.read_text())
    out = ROOT / a.out
    out.parent.mkdir(parents=True, exist_ok=True)
    missing = [f"{sc['id']}: {sc.get('run_dir', sb['run_dir'])}/{sc['scenario_id']}" for sc in sb["scenes"]
               if sc["kind"] == "case"
               and not (ROOT / sc.get("run_dir", sb["run_dir"]) / sc["scenario_id"] / "run.json").exists()]
    if missing:  # e.g. a run that is being re-run right now has no run.json yet
        raise SystemExit("run folders without run.json (still running or missing), not recording:\n  "
                         + "\n  ".join(missing))
    tmp = Path(tempfile.mkdtemp(prefix="molbhav-rec-"))
    if demo_mod.build(sb_path, tmp / "cap", strict=True) != 0:
        raise SystemExit("storyboard has problems; see molbhav ui demo")
    total = sum(s["seconds"] for s in sb["scenes"])
    chrome = subprocess.Popen(["google-chrome", "--headless=new", "--no-sandbox", "--disable-gpu",
                               f"--remote-debugging-port={PORT_CDP}", f"--user-data-dir={tmp / 'prof'}",
                               f"--window-size={W},{H}", "about:blank"],
                              stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)
    ui: subprocess.Popen | None = None
    frames = tmp / "frames"
    frames.mkdir()
    n = 0
    try:
        for _ in range(60):
            try:
                tabs = json.load(urllib.request.urlopen(f"http://127.0.0.1:{PORT_CDP}/json"))
                page = next(t for t in tabs if t["type"] == "page")
                break
            except Exception:  # noqa: BLE001  (browser still starting)
                time.sleep(0.5)
        else:
            raise SystemExit("browser did not start")
        cdp = Cdp(page["webSocketDebuggerUrl"])
        cdp.call("Emulation.setDeviceMetricsOverride", width=W, height=H, deviceScaleFactor=1, mobile=False)
        for sc in sb["scenes"]:
            secs = sc["seconds"]
            events: list[tuple[float, str]] = []
            if sc["kind"] == "case":
                src = ROOT / sc.get("run_dir", sb["run_dir"]) / sc["scenario_id"]
                work = tmp / f"run-{sc['id']}"
                shutil.copytree(src, work)
                run_id = json.loads((work / "run.json").read_text())["run_id"]
                ui = subprocess.Popen([sys.executable, "-m", "molbhav.cli", "ui", "serve", "--db",
                                       str(work / "run.db"), "--run", run_id, "--port", str(PORT_UI)],
                                      cwd=ROOT, stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)
                for _ in range(40):
                    try:
                        urllib.request.urlopen(f"http://127.0.0.1:{PORT_UI}/api/runs")
                        break
                    except Exception:  # noqa: BLE001
                        time.sleep(0.5)
                cdp.call("Page.navigate", url=f"http://127.0.0.1:{PORT_UI}/")
                time.sleep(2.5)
                events = case_actions(secs)
            elif sc["kind"] == "comparison":
                summ = ROOT / "bench/results/g3-compare/SUMMARY.md"
                body = (f"<h1>Hold-out: 30 scenarios nobody tuned against</h1>{md_table_html(summ)}"
                        f"<p style='font-size:18px;color:#8696a0'>Source: bench/results/g3-compare/SUMMARY.md. "
                        f"Dimmed rows: frozen judge. n=30, no significance test.</p>")
                cdp.call("Page.navigate", url=title_page(tmp, "measured", body))
                time.sleep(1)
            else:
                body = "<h1>" + html.escape(sc["captions"][0].split(".")[0]) + "</h1>" if sc["id"] == "intro" else (
                    "<h1>Molbhav · मोल-भाव</h1><p>Every supplier is simulated. Every number comes from a file "
                    "in bench/results/.</p>")
                cdp.call("Page.navigate", url=title_page(tmp, sc["id"], body))
                time.sleep(1)
            # exactly secs * FPS frames per scene, timed by frame index, so the video is exactly the planned
            # length and the captions (which assume the planned seconds) stay aligned however slow capture is
            for k in range(secs * FPS):
                now = k / FPS
                while events and events[0][0] <= now:
                    cdp.call("Runtime.evaluate", expression=events.pop(0)[1])
                shot = cdp.call("Page.captureScreenshot", format="jpeg", quality=72)
                (frames / f"f{n:05d}.jpg").write_bytes(base64.b64decode(shot["data"]))
                n += 1
                time.sleep(0.08)
            if ui is not None:
                ui.terminate()
                ui.wait(timeout=10)
                ui = None
        fps = FPS
        srt = (tmp / "cap" / "captions.srt")
        subprocess.run(["ffmpeg", "-y", "-hide_banner", "-loglevel", "error", "-framerate", f"{fps:.3f}",
                        "-i", str(frames / "f%05d.jpg"), "-vf",
                        (f"pad={W}:{H + BAR}:0:0:color=#0b141a,subtitles={srt}:force_style="
                        f"'FontName=DejaVu Sans,FontSize=9,Outline=0,Shadow=0,MarginV=22,Alignment=2,"
                        f"PrimaryColour=&HFFFFFF&'"), "-c:v", "libx264", "-preset", "veryfast", "-crf", "23",
                        "-pix_fmt", "yuv420p", "-movflags", "+faststart", str(out)], check=True)
        dur = subprocess.run(["ffprobe", "-v", "error", "-show_entries", "format=duration", "-of", "csv=p=0",
                              str(out)], capture_output=True, text=True, check=True).stdout.strip()
        print(f"{out} ({float(dur):.1f}s of {total}s planned, {n} frames at {fps:.2f} fps)")
    finally:
        chrome.terminate()
        if ui is not None:
            ui.terminate()
        shutil.rmtree(tmp, ignore_errors=True)
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
