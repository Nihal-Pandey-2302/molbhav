"""FH29: the supplier page's uploads and voice notes on a phone-sized browser, every awkward case driven for real.

    uv run python demo/supplier_uploads.py      # log to demo/rehearsals/supplier-uploads-<date>.json, stills to demo/out

Headless Chrome at 390x844 (touch), with Chrome's fake microphone. Cases: a 20 MB phone photo, a 5-minute voice
note, a file type we do not take, a 15 MB PDF, recording then cancelling, recording and sending, an upload while
offline and its Retry, and one refusal on a Marathi supplier's page. A staged session (rehearsal run 10 cut to its
enquiries) takes the uploads; no agent runs, so nothing reaches SIE or a model.
"""

from __future__ import annotations

import base64
import json
import os
import shutil
import sqlite3
import subprocess
import sys
import tempfile
import time
import urllib.request
from datetime import date
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "demo"))
from record_all import Cdp

from molbhav.ui import replay

SRC = ROOT / "demo" / "out" / "rehearsal-2026-12-13" / "run10"


def files(d: Path) -> dict[str, Path]:
    """The test inputs, made here: nothing personal, nothing downloaded."""
    import numpy as np
    from PIL import Image

    d.mkdir(parents=True, exist_ok=True)
    out = {"photo20": d / "IMG_20261214_big.jpg", "voice5": d / "five-minutes.mp3", "txt": d / "notes.txt",
           "pdf15": d / "rates-scan.pdf"}
    rng = np.random.default_rng(7)
    Image.fromarray(rng.integers(0, 255, (6000, 4500, 3), dtype=np.uint8)).save(out["photo20"], quality=92)
    subprocess.run(["ffmpeg", "-loglevel", "error", "-y", "-f", "lavfi", "-i", "sine=frequency=300:duration=300",
                    "-b:a", "32k", str(out["voice5"])], check=True)
    out["txt"].write_text("rate 55000 per tonne\n")
    out["pdf15"].write_bytes(b"%PDF-1.4\n" + os.urandom(15 * 2**20) + b"\n%%EOF\n")
    return out


def stage(live: Path) -> str:
    src = next(p.parent for p in SRC.glob("live-*/run.db"))
    info_beats = replay.cuts(replay._events(sqlite3.connect(f"file:{src / 'run.db'}?mode=ro", uri=True)))
    run = src.name[:-4] + "up29"
    replay._copy(src, live / run)
    c = sqlite3.connect(live / run / "run.db")
    evs = replay._events(c)
    c.close()
    replay.cut(live / run, evs[info_beats[0][1]][0], last=False)  # the enquiries only
    c = sqlite3.connect(live / run / "run.db")
    c.execute("update sessions set status='running', phase='waiting_supplier'")
    c.commit()
    c.close()
    return run


def main() -> int:
    tmp = Path(tempfile.mkdtemp(prefix="molbhav-fh29-"))
    live = tmp / "live"
    live.mkdir()
    stills = ROOT / "demo" / "out" / f"supplier-uploads-{date.today().isoformat()}"
    shutil.rmtree(stills, ignore_errors=True)
    stills.mkdir(parents=True)
    inp = files(tmp / "inputs")
    run = stage(live)
    env = dict(os.environ, MOLBHAV_LIVE_DIR=str(live), MOLBHAV_PARSER="rules", MOLBHAV_SIE_MODE="off", MOLBHAV_PUBLIC_URL="off")
    fx = tmp / "f.db"
    subprocess.run([sys.executable, "-c", f"from molbhav.ui import fixture; fixture.build({str(fx)!r})"], cwd=ROOT,
                   check=True, env=env)
    port = 8875
    log = open(tmp / "ui.log", "w")  # noqa: SIM115
    ui = subprocess.Popen([sys.executable, "-m", "molbhav.cli", "ui", "serve", "--db", str(fx), "--run", "fixture-run",
                           "--port", str(port)], cwd=ROOT, env=env, stdout=log, stderr=subprocess.STDOUT)
    ch = subprocess.Popen(["nice", "google-chrome", "--headless=new", "--no-sandbox", "--disable-gpu", "--hide-scrollbars",
                           "--use-fake-ui-for-media-stream", "--use-fake-device-for-media-stream",
                           f"--remote-debugging-port={port + 600}", f"--user-data-dir={tmp}/prof", "about:blank"],
                          stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)
    base = f"http://127.0.0.1:{port}"
    res: list[dict] = []
    try:
        for _ in range(80):
            try:
                page = next(t for t in json.load(urllib.request.urlopen(f"http://127.0.0.1:{port + 600}/json"))
                            if t["type"] == "page")
                urllib.request.urlopen(base + "/api/console/config")
                break
            except Exception:  # noqa: BLE001
                time.sleep(0.5)
        c = Cdp(page["webSocketDebuggerUrl"])
        c.call("Page.enable")
        c.call("DOM.enable")
        c.call("Network.enable")
        c.call("Emulation.setDeviceMetricsOverride", width=390, height=844, deviceScaleFactor=2, mobile=True)
        c.call("Emulation.setTouchEmulationEnabled", enabled=True)

        def ev(js):
            return c.call("Runtime.evaluate", expression=js, returnByValue=True, awaitPromise=True)["result"].get("value")

        def open_(sup):
            c.call("Page.navigate", url=f"{base}/supplier?run={run}&supplier={sup}")
            time.sleep(3)

        def put(sel, path):
            root = c.call("DOM.getDocument")["root"]["nodeId"]
            node = c.call("DOM.querySelector", nodeId=root, selector=sel)["nodeId"]
            c.call("DOM.setFileInputFiles", nodeId=node, files=[str(path)])

        def status(wait=0.0):
            time.sleep(wait)
            return ev("document.querySelector('#msg').innerText")

        def shot(name):
            p = stills / f"{len(res):02d}-{name}.png"
            p.write_bytes(base64.b64decode(c.call("Page.captureScreenshot", format="png")["data"]))
            return str(p.relative_to(ROOT))

        def uploads():
            return sorted((p.name, p.stat().st_size) for p in (live / run / "uploads").glob("*"))

        def case(name, expect, fn, wait):
            before = uploads()
            fn()
            s = status(wait)
            after = uploads()
            new = [x for x in after if x not in before]
            ok = expect(s, new)
            res.append({"case": name, "status": s, "new_upload_bytes": [b for _n, b in new], "ok": bool(ok),
                        "still": shot(name)})
            print(name, "ok" if ok else "FAILED", "|", s.replace("\n", " / "), new, flush=True)

        open_("S01")
        case("20 MB phone photo", lambda s, n: len(n) == 1 and n[0][1] < 3 * 2**20 and not s,
             lambda: put("#photo", inp["photo20"]), 8)
        case("5-minute voice note", lambda s, n: not n and "2 minute" in s,
             lambda: put("#audio", inp["voice5"]), 6)
        case("unsupported file (.txt as PDF)", lambda s, n: not n and "PDF" in s, lambda: put("#pdf", inp["txt"]), 2)
        case("15 MB PDF", lambda s, n: not n and "12 MB" in s, lambda: put("#pdf", inp["pdf15"]), 3)

        def rec_cancel():
            ev("document.querySelector('#mic').click()")
            time.sleep(2.5)
            res.append({"case": "recording (2 s in)", "status": status(), "ok": "■" in ev(
                "document.querySelector('#mic').textContent") and not ev("document.querySelector('#cancelrec').hidden"),
                        "still": shot("recording")})
            ev("document.querySelector('#cancelrec').click()")
        case("record, then cancel", lambda s, n: not n and ("cancel" in s.lower()), rec_cancel, 1.5)

        def rec_send():
            ev("document.querySelector('#mic').click()")
            time.sleep(3)
            ev("document.querySelector('#mic').click()")
        case("record 3 s and send", lambda s, n: len(n) == 1 and not s, rec_send, 4)

        pdfs = list((ROOT / "world/scenarios").glob("*/inputs/*.pdf"))
        small_pdf = min(pdfs, key=lambda p: p.stat().st_size)

        def offline_pdf():
            c.call("Network.emulateNetworkConditions", offline=True, latency=0, downloadThroughput=-1,
                   uploadThroughput=-1)
            put("#pdf", small_pdf)
        case("PDF while offline", lambda s, n: not n and ev("!!document.querySelector('#msg button')"), offline_pdf, 3)

        def retry():
            c.call("Network.emulateNetworkConditions", offline=False, latency=0, downloadThroughput=-1,
                   uploadThroughput=-1)
            ev("document.querySelector('#msg button').click()")
        case("Retry once back online", lambda s, n: len(n) == 1 and not s, retry, 4)

        open_("S02")  # a Marathi-speaking supplier: the sentence in Marathi, English under it
        case("Marathi page: 5-minute voice note", lambda s, n: not n and "मिनिट" in s and "2 minutes" in s,
             lambda: put("#audio", inp["voice5"]), 6)
    finally:
        ch.terminate()
        ui.terminate()
        log.close()
        shutil.rmtree(tmp, ignore_errors=True)
    out = ROOT / "demo" / "rehearsals" / f"supplier-uploads-{date.today().isoformat()}.json"
    out.write_text(json.dumps({"screen": "390x844 touch, Chrome fake microphone", "cases": res,
                               "ok": all(r["ok"] for r in res)}, indent=2, ensure_ascii=False) + "\n")
    print("wrote", out.relative_to(ROOT))
    return 0 if all(r["ok"] for r in res) else 1


if __name__ == "__main__":
    os.environ.setdefault("MOLBHAV_NO_RESUME", "1")  # copied or staged sessions here: the console must not restart their workers
    raise SystemExit(main())
