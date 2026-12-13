"""The owner's three voice requests (hi, mr, en) with Piper voices that we list in world/AUDIO-LICENCES.md.

    uv run python -m molbhav.world.make_owner_voice    -> world/owner_voice/owner_{hi,mr,en}.wav + manifest.json

Same sentences as sie's first set (invented, no personal data). 16 kHz mono WAV, clean (no phone-line
degradation: the owner speaks to the console, not through WhatsApp). Voices: Hindi pratham (CC BY-NC-SA
4.0, dev only), Marathi google (CC BY-SA 4.0), English libritts_r (CC BY 4.0). Speaker ids are fixed so
a re-run gives the same voice.
"""

from __future__ import annotations

import json
import random
import subprocess
import wave
from pathlib import Path

import numpy as np

from molbhav.world.audio_licences import PIPER_LICENCE
from molbhav.world.render import PIPER_MODELS, synth_piper

ROOT = Path(__file__).resolve().parents[3]
OUT = ROOT / "world/owner_voice"
SAY = {
    "hi": "मुझे शुक्रवार तक हडपसर साइट पर दो टन बारह एमएम सरिया चाहिए, रेट पचपन हज़ार से कम में।",
    "mr": "मला शुक्रवारपर्यंत हडपसर साईटवर दोन टन बारा एमएम सळई हवी आहे, भाव पंचावन्न हजारांपेक्षा कमी.",
    "en": "I need two tonnes of twelve millimetre TMT bars at the Hadapsar site by Friday, "
          "under fifty five thousand a tonne.",
}
SPEAKER_SEED = {"hi": 11, "mr": 12, "en": 13}


def main() -> dict:
    OUT.mkdir(parents=True, exist_ok=True)
    manifest = {}
    for lang, text in SAY.items():
        pcm, sr, info = synth_piper(text, lang, random.Random(SPEAKER_SEED[lang]))
        tmp = OUT / f"_{lang}.wav"
        with wave.open(str(tmp), "wb") as w:
            w.setnchannels(1)
            w.setsampwidth(2)
            w.setframerate(sr)
            w.writeframes((np.clip(pcm, -1, 1) * 32767).astype(np.int16).tobytes())
        dst = OUT / f"owner_{lang}.wav"
        subprocess.run(["ffmpeg", "-y", "-loglevel", "error", "-i", str(tmp), "-ar", "16000", "-ac", "1",
                        str(dst)], check=True)
        tmp.unlink()
        manifest[f"owner_{lang}.wav"] = {
            "lang": lang, "text": text, "engine": "piper", "model": PIPER_MODELS[lang],
            "speaker_id": info.get("speaker_id"), "licence": PIPER_LICENCE[PIPER_MODELS[lang]],
            "dev_only": lang == "hi"}
    (OUT / "manifest.json").write_text(json.dumps(manifest, indent=2, ensure_ascii=False) + "\n")
    return manifest


if __name__ == "__main__":
    for k, v in main().items():
        print(k, v["model"], v["licence"])
