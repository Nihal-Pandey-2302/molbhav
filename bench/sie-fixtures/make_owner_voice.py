"""Owner voice-request samples (synthetic speech from public TTS; text is invented, no personal data).
Run: uv run python bench/sie-fixtures/make_owner_voice.py  -> bench/sie-fixtures/files/owner_{hi,mr,en}.wav
"""

import asyncio
import subprocess
from pathlib import Path

import edge_tts

OUT = Path(__file__).parent / "files"
SAY = {
    "hi": ("hi-IN-SwaraNeural", "मुझे शुक्रवार तक हडपसर साइट पर दो टन बारह एमएम सरिया चाहिए, रेट पचपन हज़ार से कम में।"),
    "mr": ("mr-IN-AarohiNeural", "मला शुक्रवारपर्यंत हडपसर साईटवर दोन टन बारा एमएम सळई हवी आहे, भाव पंचावन्न हजारांपेक्षा कमी."),
    "en": ("en-IN-NeerjaNeural", "I need two tonnes of twelve millimetre TMT bars at the Hadapsar site by Friday, under fifty five thousand a tonne."),
}


async def main() -> None:
    for lang, (voice, text) in SAY.items():
        mp3 = OUT / f"owner_{lang}.mp3"
        await edge_tts.Communicate(text, voice).save(str(mp3))
        subprocess.run(["ffmpeg", "-y", "-loglevel", "error", "-i", str(mp3), "-ar", "16000", "-ac", "1", str(OUT / f"owner_{lang}.wav")], check=True)
        mp3.unlink()


asyncio.run(main())
