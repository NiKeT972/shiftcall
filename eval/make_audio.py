"""Turn eval/replies.jsonl into noisy phone-like audio clips with edge-tts (needs internet).

Each reply is spoken by the edge-tts neural voice for its language, resampled to 16 kHz mono,
band-limited like a phone line and mixed with background noise at a random 10-20 dB SNR
(fixed seed). Clips go to eval/audio/ (git-ignored).

    python eval/make_audio.py
"""
from __future__ import annotations

import asyncio
import io
import json
import subprocess
import sys
import wave
from pathlib import Path

import numpy as np

HERE = Path(__file__).resolve().parent
sys.path.insert(0, str(HERE.parent / "backend"))

from app.voice.tts import EdgeTTS  # noqa: E402

SR = 16000


def decode(mp3: bytes) -> np.ndarray:
    out = subprocess.run(["ffmpeg", "-loglevel", "error", "-i", "pipe:0", "-ac", "1", "-ar", str(SR),
                          "-af", "highpass=f=300,lowpass=f=3400", "-f", "s16le", "pipe:1"],
                         input=mp3, capture_output=True, check=True).stdout
    return np.frombuffer(out, dtype=np.int16).astype(np.float32) / 32768


def add_noise(x: np.ndarray, rng: np.random.Generator) -> tuple[np.ndarray, float]:
    snr = float(rng.uniform(10, 20))
    white = rng.normal(0, 1, len(x)).astype(np.float32)
    rumble = np.convolve(rng.normal(0, 1, len(x)), np.ones(40) / 40, mode="same").astype(np.float32)  # traffic-ish
    noise = 0.5 * white + 2.0 * rumble
    p_sig, p_noise = np.mean(x ** 2) + 1e-9, np.mean(noise ** 2) + 1e-9
    noise *= np.sqrt(p_sig / (p_noise * 10 ** (snr / 10)))
    y = x + noise
    return np.clip(y / max(1.0, np.abs(y).max()), -1, 1), snr


def write_wav(path: Path, y: np.ndarray) -> None:
    with wave.open(str(path), "wb") as w:
        w.setnchannels(1), w.setsampwidth(2), w.setframerate(SR)
        w.writeframes((y * 32767).astype(np.int16).tobytes())


async def main() -> None:
    out = HERE / "audio"
    out.mkdir(exist_ok=True)
    tts, rng, meta = EdgeTTS(), np.random.default_rng(7), {}
    for line in (HERE / "replies.jsonl").read_text(encoding="utf-8").splitlines():
        r = json.loads(line)
        audio = await tts.synthesize(r["text"], r["lang"])
        if not audio:
            sys.exit("edge-tts is not reachable; this step needs internet access")
        y, snr = add_noise(decode(audio[0]), rng)
        write_wav(out / f"{r['id']}.wav", y)
        meta[r["id"]] = {"snr_db": round(snr, 1), "seconds": round(len(y) / SR, 2)}
        print(r["id"], r["lang"], f"{snr:.1f} dB")
    (out / "meta.json").write_text(json.dumps(meta, indent=1))


if __name__ == "__main__":
    asyncio.run(main())
