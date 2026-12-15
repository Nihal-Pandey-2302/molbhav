"""Day-of checks (FS14): `molbhav sie preflight` prints GO / WARN / NO-GO per line and exits 1 on any NO-GO.

Checks, in order: the Serverless key (never printed), the credit balance from GET /v1/usage, the local
container (up, healthy, started more than 10 minutes ago, the resident set loaded), the job and live locks, warm
Serverless latency per routed model (one small real call each: embedding, extraction, Gemma chat, whisper on a
6 s owner clip, photo OCR on a dev slip), and free disk and RAM. Thresholds are constants below.
"""

from __future__ import annotations

import os
import shutil
import subprocess
import time
from datetime import UTC
from pathlib import Path

import httpx

from molbhav.sie import serverless as sl
from molbhav.sie.client import CONTAINER, _load_dotenv_key, base_url, healthy, is_resident
from molbhav.sie.warm import TEXT_TURN_MODELS

MIN_CREDITS_USD = 5.0
MAX_WARM_S = 5.0
MAX_WARM_OCR_S = 12.0  # a page of OCR is slower than a one-line call
MIN_DISK_GB = 150
MIN_RAM_GB = 10
OWNER_CLIP = Path("world/owner_voice/owner_en.wav")
SLIP = Path("world/scenarios/injection-dev/inputs/J005.jpg")
WARM_PDF = Path("bench/dryrun/scenarios/DRY/inputs/quote_en.pdf")  # a one-page text PDF: the Docling replica's warm call (a cold PDF read took up to 13.6 s)


def balance_usd(key: str) -> tuple[float, float] | None:
    """(available, balance) in dollars from /v1/usage, or None if the API does not answer."""
    try:
        r = httpx.get(
            f"{sl.SERVERLESS_URL}/v1/usage", headers={"Authorization": f"Bearer {key}"}, timeout=15
        )
        j = r.json()
        return float(j["available"]) * sl.USD_PER_CREDIT, float(j["balance"]) * sl.USD_PER_CREDIT
    except Exception:  # noqa: BLE001
        return None


def _timed(fn) -> tuple[float, str | None]:
    t = time.time()
    try:
        fn()
        return time.time() - t, None
    except Exception as e:  # noqa: BLE001
        return time.time() - t, f"{type(e).__name__}: {str(e)[:80]}"


# A cold Gemma replica took 7-90 s to answer in the 2026-12-15 real-quotes run; a 10 s deadline made the warm call fail on
# exactly the cold start it exists to cover. Let it wait for the replica.
GEMMA_WARM_DEADLINE_S = 120.0


def warm_calls(key: str) -> list[tuple[str, object]]:
    from molbhav.sie import Sie
    from molbhav.sie.llm import chat_text
    from molbhav.sie.owner_voice import transcribe

    s = Sie(timeout_s=60)
    calls = [
        ("bge-m3 embed", lambda: s.encode("BAAI/bge-m3", ["12 mm TMT"], output_types=["dense"])),
        (
            "gliner2 extract",
            lambda: s.extract(
                "fastino/gliner2-large-v1", "TMT 12mm 55800 per tonne", labels=["price"]
            ),
        ),
        (
            "gemma chat",
            lambda: chat_text(
                "Reply with the word ok.", max_tokens=8, deadline_s=GEMMA_WARM_DEADLINE_S, tag="preflight"
            ),
        ),
    ]
    if "BAAI/bge-reranker-v2-m3" in sl.route() and sl.route()["BAAI/bge-reranker-v2-m3"] != "BAAI/bge-reranker-v2-m3":
        # the reranker substitute is on (SIE_SERVERLESS_SUBSTITUTES=rerank): its Serverless replica must be warm too
        calls.append(
            (
                "rerank (Serverless)",
                lambda: s.score(
                    "BAAI/bge-reranker-v2-m3", "12 mm saria", ["TMT bar 12 mm Fe500D", "TMT bar 16 mm Fe500D"]
                ),
            )
        )
    if OWNER_CLIP.exists():
        calls.append(
            ("whisper", lambda: transcribe(OWNER_CLIP.read_bytes(), "wav", "en", client=s))
        )
    if SLIP.exists():
        from molbhav.intake.read import PADDLE, _ocr_entity_text

        calls.append(
            (
                "photo OCR",
                lambda: _ocr_entity_text(
                    s.extract_item(
                        PADDLE,
                        {"images": [{"data": SLIP.read_bytes(), "format": "jpg"}]},
                        tag="preflight",
                    )
                ),
            )
        )
    if WARM_PDF.exists():
        from molbhav.intake.read import DOCLING

        calls.append(
            (
                "docling PDF",
                lambda: s.extract_item(
                    DOCLING, {"document": {"data": WARM_PDF.read_bytes(), "format": "pdf"}}, tag="preflight"
                ),
            )
        )
    return calls


def run() -> list[tuple[str, str, str]]:
    """[(status, name, detail)] with status GO | WARN | NO-GO."""
    out: list[tuple[str, str, str]] = []
    add = lambda st, n, d="": out.append((st, n, d))
    key = _load_dotenv_key()
    add(
        "GO" if key else "NO-GO",
        "SIE_API_KEY present",
        "set in .env (not shown)" if key else "missing: add SIE_API_KEY to .env",
    )
    from molbhav.sie.cache_audit import read_version_status

    rv = read_version_status()
    add("GO" if rv["level"] == "OK" else "WARN", "read cache matches the reader", rv["line"])
    if key:
        b = balance_usd(key)
        if b is None:
            add("WARN", "Serverless credit balance", "the API did not answer /v1/usage")
        else:
            add(
                "GO" if b[0] >= MIN_CREDITS_USD else "NO-GO",
                "Serverless credit balance",
                f"${b[0]:.2f} available (${b[1]:.2f} balance), need ${MIN_CREDITS_USD:.0f}",
            )
        add(
            "GO" if sl.budget_ok() else "NO-GO",
            "Serverless spend stop",
            f"${sl.spent_usd():.2f} spent of the ${sl.stop_usd():g} stop",
        )
    # container
    up = subprocess.run(
        ["docker", "inspect", "-f", "{{.State.Running}} {{.State.StartedAt}}", CONTAINER],
        capture_output=True,
        text=True,
        check=False,
    ).stdout.split()
    if not up or up[0] != "true":
        add(
            "WARN",
            f"container {CONTAINER}",
            "not running: live sessions run on Serverless and the local reranker stand-in",
        )
    else:
        add(
            "GO" if healthy() else "NO-GO",
            f"container {CONTAINER}",
            base_url() + (" healthy" if healthy() else " not answering /healthz"),
        )
        try:
            from datetime import datetime

            age = (
                datetime.now(UTC) - datetime.fromisoformat(up[1])
            ).total_seconds()
            add(
                "GO" if age > 600 else "WARN",
                "no restart pending",
                f"up {age / 60:.0f} min"
                + ("" if age > 600 else ": it restarted recently, models may still be loading"),
            )
        except ValueError:
            pass
        miss = [m.split("/")[-1] for m in TEXT_TURN_MODELS if not is_resident(m)]
        add(
            "GO" if not miss else "WARN",
            "resident set loaded",
            "all three text-turn models loaded"
            if not miss
            else f"not loaded: {', '.join(miss)} (run `molbhav sie warm --final`)",
        )
    # locks
    from molbhav.sie import book

    h = book.holder()
    add(
        "GO" if not h else "WARN",
        "job lock free",
        "free" if not h else f"held by {h.get('role')}: {h.get('what')}",
    )
    live = book.live_active()
    add("GO", "live sessions", f"{len(live)} registered" if live else "none")
    # warm latency
    if key and sl.budget_ok():
        os.environ["MOLBHAV_SIE_MODE"] = "live"
        for name, fn in warm_calls(key):
            dt, err = _timed(fn)
            lim = MAX_WARM_OCR_S if name == "photo OCR" else MAX_WARM_S
            add(
                "NO-GO" if err else ("GO" if dt <= lim else "WARN"),
                f"Serverless {name}",
                err or f"{dt:.1f} s" + ("" if dt <= lim else f" (over {lim:g} s: cold or busy)"),
            )
    # resources
    du = shutil.disk_usage("/")
    add(
        "GO" if du.free / 1e9 >= MIN_DISK_GB else "NO-GO",
        "disk free on /",
        f"{du.free / 1e9:.0f} GB (need {MIN_DISK_GB})",
    )
    try:
        avail = (
            next(
                int(x.split()[1])
                for x in Path("/proc/meminfo").read_text().splitlines()
                if x.startswith("MemAvailable")
            )
            / 1e6
        )
        add(
            "GO" if avail >= MIN_RAM_GB else "WARN",
            "RAM available",
            f"{avail:.0f} GB (want {MIN_RAM_GB})",
        )
    except (OSError, StopIteration):
        pass
    return out


def main() -> int:
    rows = run()
    w = max(len(n) for _, n, _ in rows)
    for st, n, d in rows:
        print(f"{st:6} {n:{w}}  {d}")
    bad = sum(st == "NO-GO" for st, _, _ in rows)
    print(
        f"\n{'NO-GO' if bad else 'GO'}: {bad} blocking, {sum(st == 'WARN' for st, _, _ in rows)} warnings"
    )
    return 1 if bad else 0
