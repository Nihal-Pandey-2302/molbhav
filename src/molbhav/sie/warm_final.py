"""`molbhav sie warm --final`: hold the resident set loaded and the Serverless models warm for the whole final.

Every `--every` seconds (default 240, under the container's 600 s idle evictor): a real tiny call goes to each LOCAL
text-turn model (gliclass, bge-m3, reranker) on a local-only client, loading it in the background way live mode does if
it is not loaded (never a restart: if there is no room it logs that and moves on), and one tiny call goes to each
Serverless model so none goes cold (embedding, extraction, Gemma chat, photo OCR, the Docling PDF read; the voice model too: judges send voice notes live). Stops on Ctrl-C, on `--once`, or when the file named by --stop-file appears.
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
    from molbhav.sie.warm import TEXT_TURN_MODELS, touch_local

    c._warming.on = True  # allowed to load light models, never to restart
    key = c._load_dotenv_key()
    s = Sie(timeout_s=120)  # noqa: F841 CI lint: behaviour-neutral, 2026-12-19
    n = 0
    while True:
        t = time.time()
        try:
            took = touch_local(Sie(timeout_s=120, local_only=True), TEXT_TURN_MODELS)  # a real call to each local copy, every tick: the evictor unloads a model idle for 600 s
            local = ", ".join(f"{m.split('/')[-1]} {v:.1f}s" for m, v in took.items())
        except Exception as e:  # noqa: BLE001 - e.g. RestartRefused: no room without a restart
            local = f"local warm-up skipped: {type(e).__name__}"
        remote = []
        if key:
            for name, fn in warm_calls(key):
                burst = BURST if name in BURST_MODELS and n == 0 else 1  # at start: several at once, so several replicas are up
                try:
                    t1 = time.time()
                    if burst > 1:
                        with ThreadPoolExecutor(burst) as ex:
                            list(ex.map(lambda _f: fn(), range(burst)))  # noqa: B023 CI lint: behaviour-neutral, 2026-12-19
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
