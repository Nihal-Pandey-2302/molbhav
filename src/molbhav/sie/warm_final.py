"""`molbhav sie warm --final`: hold the resident set loaded and the Serverless models warm for the whole final.

Every `--every` seconds (default 240): any text-turn model that is not loaded is loaded in the background way
live mode does (never a restart: if there is no room it logs that and moves on), and one tiny call goes to each
Serverless model so none goes cold (embedding, extraction, Gemma chat; the photo and voice models once at start,
then every fifth round). Stops on Ctrl-C, on `--once`, or when the file named by --stop-file appears.
"""

from __future__ import annotations

import os
import time
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path

from molbhav.sie.preflight import warm_calls

BURST = 6  # a basket fires about this many extraction and embedding calls at once (d2's basket run: 33 s medians on a cold replica)
BURST_MODELS = ("bge-m3 embed", "gliner2 extract", "rerank (Serverless)")


def main(every: float = 240.0, once: bool = False, stop_file: str | None = None) -> int:
    os.environ["MOLBHAV_SIE_MODE"] = "live"
    from molbhav.sie import Sie
    from molbhav.sie import client as c
    from molbhav.sie.warm import TEXT_TURN_MODELS, keep_warm

    c._warming.on = True  # allowed to load light models, never to restart
    key = c._load_dotenv_key()
    s = Sie(timeout_s=120)
    n = 0
    while True:
        t = time.time()
        try:
            took = keep_warm(s, TEXT_TURN_MODELS)
            local = ", ".join(f"{m.split('/')[-1]} {v:.1f}s" for m, v in took.items())
        except Exception as e:  # noqa: BLE001 - e.g. RestartRefused: no room without a restart
            local = f"local warm-up skipped: {type(e).__name__}"
        remote = []
        if key:
            for name, fn in warm_calls(key):
                if name in ("whisper", "photo OCR") and n % 5:
                    continue
                burst = BURST if name in BURST_MODELS and n == 0 else 1  # at start: several at once, so several replicas are up
                try:
                    t1 = time.time()
                    if burst > 1:
                        with ThreadPoolExecutor(burst) as ex:
                            list(ex.map(lambda _f: fn(), range(burst)))
                    else:
                        fn()
                    remote.append(f"{name} {time.time() - t1:.1f}s" + (f" (x{burst} at once)" if burst > 1 else ""))
                except Exception as e:  # noqa: BLE001
                    remote.append(f"{name} FAILED {type(e).__name__}")
        print(
            f"[warm {time.strftime('%H:%M:%S')}] local: {local} | serverless: {', '.join(remote) or 'no key'}",
            flush=True,
        )
        n += 1
        if once or (stop_file and Path(stop_file).exists()):
            return 0
        time.sleep(max(1.0, every - (time.time() - t)))
