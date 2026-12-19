#!/usr/bin/env python3
"""Records live pages as video while a run happens: the raw take the video is cut from (coord 2026-12-19).

One headless Chrome, one tab per page. Each tab takes a JPEG through the DevTools protocol at a fixed rate and notes
the time it was taken. At the end ffmpeg joins the frames, each held until the next one, into an H.264 MP4, so the
video runs in real time even if a capture comes late. Nothing on the laptop's own screen is recorded.

What never reaches a frame:
- The public address. The QR on /stage and the code under it are blurred in every tab, because the address
  (MOLBHAV_PUBLIC_URL) must never be published.
- Phone numbers and GSTINs. They are boxed by the same in-page redaction the video build uses
  (record_all.REDACT_JS).

    rec = Recording(out_dir, [("stage", url, (1920, 1080), 2.0), ("console", url2, (1440, 900), 1.0)])
    rec.start(); ...; rec.stop()   # -> out_dir/<name>.mp4 and out_dir/<name>-frames.json
"""
from __future__ import annotations

import base64
import contextlib
import itertools
import json
import os
import shutil
import socket
import subprocess
import sys
import tempfile
import threading
import time
import urllib.request
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "demo"))

# The QR and the address under it carry the public host: blur them (layout unchanged), in every tab, on every page.
HIDE_PUBLIC_JS = r"""(()=>{const css='.qr img,.qr code,img[src^="/api/qr"]{filter:blur(18px)!important}';
document.addEventListener('DOMContentLoaded',()=>{const s=document.createElement('style');s.textContent=css;
document.head.append(s)});})()"""


def redact_js() -> str:
    from record_all import (
        REDACT_JS,  # the video build's own redaction, so the two never drift apart
    )

    return REDACT_JS


def free_port() -> int:
    s = socket.socket()
    s.bind(("127.0.0.1", 0))
    p = s.getsockname()[1]
    s.close()
    return p


class Tab:
    def __init__(self, ws_url: str):
        from websockets.sync.client import connect

        self.ws = connect(ws_url, max_size=None)
        self.n = 0

    def call(self, method: str, **params):
        self.n += 1
        self.ws.send(json.dumps({"id": self.n, "method": method, "params": params}))
        while True:
            msg = json.loads(self.ws.recv(timeout=60))
            if msg.get("id") == self.n:
                if "error" in msg:
                    raise RuntimeError(f"{method}: {msg['error']}")
                return msg.get("result", {})


class Recording:
    def __init__(self, out: Path, pages: list[tuple[str, str, tuple[int, int], float]], quality: int = 85):
        self.out, self.pages, self.quality = Path(out), pages, quality
        self.stop_ev = threading.Event()
        self.threads: list[threading.Thread] = []
        self.frames: dict[str, list[tuple[float, str]]] = {}
        self.errors: dict[str, str] = {}
        self.tmp = Path(tempfile.mkdtemp(prefix="screen-record-"))
        self.chrome: subprocess.Popen | None = None
        self.port = free_port()

    def _new_tab(self) -> Tab:
        req = urllib.request.Request(f"http://127.0.0.1:{self.port}/json/new?about:blank", method="PUT")
        t = json.load(urllib.request.urlopen(req, timeout=10))
        return Tab(t["webSocketDebuggerUrl"])

    def start(self) -> None:
        self.out.mkdir(parents=True, exist_ok=True)
        chrome = shutil.which("google-chrome")
        if not chrome:
            raise RuntimeError("google-chrome is needed to record")
        self.chrome = subprocess.Popen(
            ["nice", "-n", "10", chrome, "--headless=new", "--no-sandbox", "--disable-gpu", "--hide-scrollbars",
             "--force-color-profile=srgb", f"--remote-debugging-port={self.port}", f"--user-data-dir={self.tmp / 'prof'}",
             "--lang=en-IN", "about:blank"],
            env=dict(os.environ, LANG="en_IN.UTF-8", LANGUAGE="en_IN:en"),
            stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)
        for _ in range(80):
            with contextlib.suppress(OSError):
                urllib.request.urlopen(f"http://127.0.0.1:{self.port}/json/version", timeout=1)
                break
            time.sleep(0.25)
        for name, url, size, fps in self.pages:
            tab = self._new_tab()
            tab.call("Emulation.setDeviceMetricsOverride", width=size[0], height=size[1], deviceScaleFactor=1, mobile=False)
            tab.call("Page.enable")
            tab.call("Page.addScriptToEvaluateOnNewDocument", source=redact_js())
            tab.call("Page.addScriptToEvaluateOnNewDocument", source=HIDE_PUBLIC_JS)
            tab.call("Page.navigate", url=url)
            (self.out / f"{name}-frames").mkdir(parents=True, exist_ok=True)
            self.frames[name] = []
            t = threading.Thread(target=self._loop, args=(name, tab, fps), daemon=True)
            self.threads.append(t)
        self.t0 = time.time()
        for t in self.threads:
            t.start()

    def _loop(self, name: str, tab: Tab, fps: float) -> None:
        d = self.out / f"{name}-frames"
        step, i = 1.0 / fps, 0
        while not self.stop_ev.is_set():
            started = time.time()
            try:
                shot = tab.call("Page.captureScreenshot", format="jpeg", quality=self.quality, optimizeForSpeed=True)
                f = d / f"{i:06d}.jpg"
                f.write_bytes(base64.b64decode(shot["data"]))
                self.frames[name].append((round(started - self.t0, 3), f.name))
                i += 1
            except Exception as e:  # noqa: BLE001 - one missed frame is held over by the next; note the last error
                self.errors[name] = f"{type(e).__name__}: {e}"[:200]
            self.stop_ev.wait(max(0.0, step - (time.time() - started)))

    def stop(self) -> dict:
        self.stop_ev.set()
        for t in self.threads:
            t.join(timeout=30)
        if self.chrome:
            self.chrome.terminate()
            try:
                self.chrome.wait(10)
            except subprocess.TimeoutExpired:
                self.chrome.kill()
        shutil.rmtree(self.tmp, ignore_errors=True)
        out = {}
        for name, _url, size, fps in self.pages:
            out[name] = self.encode(name, size, fps)
        (self.out / "recording.json").write_text(json.dumps(out, indent=1))
        return out

    def encode(self, name: str, size: tuple[int, int], fps: float) -> dict:
        fr = self.frames.get(name) or []
        d = self.out / f"{name}-frames"
        (self.out / f"{name}-frames.json").write_text(json.dumps(fr))
        if len(fr) < 2:
            return {"ok": False, "frames": len(fr), "error": self.errors.get(name, "too few frames")}
        lst = d / "list.txt"
        lines = []
        for (t, f), (t2, _f2) in itertools.pairwise(fr):
            lines += [f"file '{f}'", f"duration {max(0.01, t2 - t):.3f}"]
        lines += [f"file '{fr[-1][1]}'", "duration 1.0", f"file '{fr[-1][1]}'"]  # the concat demuxer drops the last duration
        lst.write_text("\n".join(lines) + "\n")
        mp4 = self.out / f"{name}.mp4"
        r = subprocess.run(["nice", "-n", "10", "ffmpeg", "-y", "-loglevel", "error", "-f", "concat", "-safe", "0", "-i", str(lst),
                            "-vf", f"scale={size[0]}:{size[1]}:flags=lanczos,format=yuv420p", "-r", "30", "-c:v", "libx264",
                            "-preset", "medium", "-crf", "18", "-movflags", "+faststart", str(mp4)],
                           capture_output=True, text=True, check=False)
        return {"ok": r.returncode == 0 and mp4.exists(), "mp4": str(mp4), "frames": len(fr),
                "seconds": round(fr[-1][0] - fr[0][0], 1), "fps_target": fps,
                "error": (r.stderr or "")[-300:] or self.errors.get(name)}
