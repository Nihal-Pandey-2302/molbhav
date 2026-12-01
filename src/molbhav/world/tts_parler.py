"""Indic Parler-TTS engine (AI4Bharat, Apache 2.0, gated on Hugging Face: needs HF_TOKEN).

NOT RUN YET: no token exists on this machine. One-command swap once it does:

    uv run --group tts molbhav world voices --engine parler

(`uv add --group tts torch transformers git+https://github.com/huggingface/parler-tts` first, if
the group is empty; the CLI prints the missing step.) The command regenerates the Hindi voice
inputs of s00-labelled (L18, L20) and records the engine and licence in labels.json. Marathi
stays on Piper (CC BY-SA 4.0).
"""

from __future__ import annotations

import os
import random

import numpy as np

MODEL = "ai4bharat/indic-parler-tts"
DESC = {"hi": "Rohit speaks in a calm, clear voice at a moderate pace in a quiet room, with "
              "very clear audio quality.",
        "mr": "Sunita speaks in a calm, clear voice at a moderate pace in a quiet room, with "
              "very clear audio quality."}
_cache: dict = {}


def missing() -> list[str]:
    out = []
    if not os.environ.get("HF_TOKEN"):
        out.append("HF_TOKEN not set (put it in .env; the model is gated: accept its terms on "
                   "Hugging Face first)")
    for mod in ("torch", "transformers", "parler_tts"):
        try:
            __import__(mod)
        except ImportError:
            out.append(f"python package '{mod}' missing (uv add --group tts torch transformers "
                       "git+https://github.com/huggingface/parler-tts)")
    return out


def synth(text: str, lang: str, rnd: random.Random):
    import torch
    from parler_tts import ParlerTTSForConditionalGeneration
    from transformers import AutoTokenizer

    if "m" not in _cache:
        tok = os.environ["HF_TOKEN"]
        _cache["m"] = ParlerTTSForConditionalGeneration.from_pretrained(MODEL, token=tok)
        _cache["t"] = AutoTokenizer.from_pretrained(MODEL, token=tok)
        _cache["d"] = AutoTokenizer.from_pretrained(_cache["m"].config.text_encoder._name_or_path,
                                                    token=tok)
    m, t, d = _cache["m"], _cache["t"], _cache["d"]
    desc = d(DESC[lang], return_tensors="pt")
    prompt = t(text, return_tensors="pt")
    with torch.no_grad():
        out = m.generate(input_ids=desc.input_ids, attention_mask=desc.attention_mask,
                         prompt_input_ids=prompt.input_ids,
                         prompt_attention_mask=prompt.attention_mask)
    pcm = out.cpu().numpy().squeeze().astype(np.float32)
    return pcm, m.config.sampling_rate, {"engine": "parler", "model": MODEL,
                                         "licence": "Apache-2.0"}
