"""Live SIE feed for the console: every SIE call as it happens, from the session's own usage file.

In live mode the worker sets `SIE_USAGE_PATH=<live>/<run_id>/sie_usage.jsonl`, so the committed
`bench/sie_usage.jsonl` is never written. `UsageFeed(path).poll()` returns the rows added since the last
call (it keeps a byte offset, copes with a half-written last line, and starts again if the file is
replaced). Each row is shaped for the screen: run_id, step, model, kind, items, latency_s,
serverless, cached, served_model, fallback, ts.
"""

from __future__ import annotations

import json
from pathlib import Path

# which part of the buyer's work a model does (what the console shows as the step)
STEP_OF = {
    "openai/whisper-large-v3-turbo": "read voice note",
    "PaddlePaddle/PaddleOCR-VL-1.5:transformers": "read photo",
    "lightonai/LightOnOCR-3-4B": "read photo",
    "docling": "read PDF",
    "fastino/gliner2-large-v1": "extract fields",
    "BAAI/bge-m3": "match item",
    "BAAI/bge-reranker-v2-m3": "match item",
    "Qwen/Qwen3-Reranker-0.6B": "match item",
    "knowledgator/gliclass-multilang-ultra": "intent, guard, screen",
    "knowledgator/gliclass-multilang-edge": "intent",
    "Qwen/Qwen3Guard-Gen-4B": "guard",
    "Qwen/Qwen3Guard-Gen-0.6B": "guard",
}


def row(rec: dict) -> dict:
    model = rec.get("served_model") or rec.get("model")
    return {
        "ts": rec.get("ts"),
        "run_id": rec.get("run_id"),
        "step": (
            "remembered read"
            if rec.get("cached")
            else STEP_OF.get(rec.get("model"), rec.get("call"))
        ),
        "model": rec.get("model"),
        "kind": rec.get("call"),
        "items": rec.get("items"),
        "latency_s": rec.get("latency_s"),
        "serverless": bool(rec.get("serverless")),
        "cached": bool(rec.get("cached")),
        "served_model": model,
        "fallback": rec.get("fallback"),
    }


class UsageFeed:
    def __init__(self, path: Path | str):
        self.path, self._off, self._ino = Path(path), 0, None

    def poll(self) -> list[dict]:
        if not self.path.exists():
            return []
        st = self.path.stat()
        if self._ino is not None and (st.st_ino != self._ino or st.st_size < self._off):
            self._off = 0  # the file was replaced or truncated: start again
        self._ino = st.st_ino
        with self.path.open("rb") as f:
            f.seek(self._off)
            data = f.read()
        end = data.rfind(b"\n") + 1  # only whole lines
        self._off += end
        rows = []
        for ln in data[:end].decode("utf-8", "replace").splitlines():
            try:
                rows.append(row(json.loads(ln)))
            except json.JSONDecodeError:
                continue
        return rows
