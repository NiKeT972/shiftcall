"""Speech-to-text, behind a small interface so the engine can be swapped.

* `GroqWhisperSTT` – Groq's hosted Whisper (fast, free tier, needs GROQ_API_KEY).
* `LocalWhisperSTT` – faster-whisper on CPU, fully offline (`pip install -r requirements-local-stt.txt`).
* `NoSTT`          – speech recognition off; the simulator then takes typed replies.

No language is forced: Whisper detects it, which is what lets the agent notice a caller switching
language mid-call. The agent's last question is passed as a prompt to bias spelling/vocabulary.
"""
from __future__ import annotations

import asyncio
import io
import logging
import time
from typing import Optional, Protocol

from ..config import settings

log = logging.getLogger("shiftcall.stt")

# Whisper reports full language names in verbose_json
_NAME_TO_CODE = {"hindi": "hi", "tamil": "ta", "telugu": "te", "malayalam": "ml", "marathi": "mr", "english": "en",
                 "urdu": "hi"}  # spoken Hindi is often labelled Urdu by Whisper


class STTResult(dict):
    """{"text": str, "lang": str, "ms": int, "engine": str}"""


class STTEngine(Protocol):
    name: str

    async def transcribe(self, audio: bytes, filename: str, prompt: str = "") -> STTResult: ...


def _code(lang: Optional[str]) -> str:
    if not lang:
        return ""
    lang = lang.lower()
    return _NAME_TO_CODE.get(lang, lang if len(lang) == 2 else "")


class NoSTT:
    name = "none"

    async def transcribe(self, audio: bytes, filename: str, prompt: str = "") -> STTResult:
        raise RuntimeError("Speech recognition is off (STT_ENGINE=none or no GROQ_API_KEY). Type your reply instead.")


class GroqWhisperSTT:
    name = "groq"

    def __init__(self, api_key: str, model: str):
        from groq import AsyncGroq
        self.client = AsyncGroq(api_key=api_key, timeout=30.0, max_retries=1)
        self.model = model

    async def transcribe(self, audio: bytes, filename: str, prompt: str = "") -> STTResult:
        t0 = time.perf_counter()
        r = await self.client.audio.transcriptions.create(
            model=self.model, file=(filename, audio), response_format="verbose_json", temperature=0.0,
            prompt=prompt[:400] if prompt else None)
        text = getattr(r, "text", "") or ""
        lang = _code(getattr(r, "language", None) or (r.model_extra or {}).get("language"))
        return STTResult(text=text.strip(), lang=lang, ms=int((time.perf_counter() - t0) * 1000), engine=self.name)


class LocalWhisperSTT:
    name = "local"
    _model = None

    def _load(self):
        if LocalWhisperSTT._model is None:
            from faster_whisper import WhisperModel  # optional dependency
            LocalWhisperSTT._model = WhisperModel(settings.local_whisper_model, device="cpu", compute_type="int8")
        return LocalWhisperSTT._model

    async def transcribe(self, audio: bytes, filename: str, prompt: str = "") -> STTResult:
        t0 = time.perf_counter()

        def run():
            model = self._load()
            segs, info = model.transcribe(io.BytesIO(audio), beam_size=1, initial_prompt=prompt or None,
                                          vad_filter=True)
            return " ".join(s.text for s in segs).strip(), info.language

        text, lang = await asyncio.to_thread(run)
        return STTResult(text=text, lang=_code(lang), ms=int((time.perf_counter() - t0) * 1000), engine=self.name)


_STT: Optional[STTEngine] = None


def get_stt() -> STTEngine:
    global _STT
    want = settings.stt_engine if settings.stt_available else "none"
    if _STT is None or _STT.name != want:
        if want == "groq":
            _STT = GroqWhisperSTT(settings.groq_api_key, settings.groq_stt_model)
        elif want == "local":
            _STT = LocalWhisperSTT()
        else:
            _STT = NoSTT()
    return _STT
