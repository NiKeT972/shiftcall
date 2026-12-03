"""Text-to-speech, behind a small interface so the engine can be swapped.

`EdgeTTS` uses the free `edge-tts` package (Microsoft Edge "read aloud" neural voices). It talks to
an unofficial endpoint, so it is for demos only: for production, implement `TTSEngine` with a paid
provider (Azure Speech, Google Cloud TTS, ...) and select it in `get_tts()`.

Voices: the configured voice per language is used if it exists; otherwise the first available
neural voice for that locale is picked from the runtime voice list.
"""
from __future__ import annotations

import asyncio
import logging
import time
from collections import OrderedDict
from typing import Optional, Protocol

from ..config import settings

log = logging.getLogger("shiftcall.tts")
LOCALES = {"hi": "hi-IN", "ta": "ta-IN", "te": "te-IN", "ml": "ml-IN", "mr": "mr-IN", "en": "en-IN"}


class TTSEngine(Protocol):
    name: str

    async def synthesize(self, text: str, lang: str) -> Optional[tuple[bytes, str]]:
        """Audio bytes and MIME type, or None if speech isn't available."""


class NullTTS:
    name = "none"

    async def synthesize(self, text: str, lang: str) -> Optional[tuple[bytes, str]]:
        return None


class EdgeTTS:
    name = "edge"

    def __init__(self) -> None:
        self._voices: Optional[dict[str, str]] = None
        self._cache: OrderedDict[tuple[str, str], bytes] = OrderedDict()  # fixed agent lines repeat a lot
        self._down_until = 0.0
        self._lock = asyncio.Lock()

    def configured(self, lang: str) -> str:
        return getattr(settings, f"tts_voice_{lang}", "") or ""

    async def voice_for(self, lang: str) -> str:
        async with self._lock:
            if self._voices is None:
                self._voices = {}
                try:
                    import edge_tts
                    names = [v["ShortName"] for v in await asyncio.wait_for(edge_tts.list_voices(), 10)]
                    for code, loc in LOCALES.items():
                        want = self.configured(code)
                        self._voices[code] = want if want in names else next(
                            (n for n in names if n.startswith(loc)), want)
                except Exception as e:  # noqa: BLE001 - offline: trust the configured names
                    log.info("edge-tts voice list unavailable (%s); using configured voices", type(e).__name__)
        return self._voices.get(lang) or self.configured(lang) or self.configured("en")

    async def synthesize(self, text: str, lang: str) -> Optional[tuple[bytes, str]]:
        key = (lang, text)
        if key in self._cache:
            self._cache.move_to_end(key)
            return self._cache[key], "audio/mpeg"
        if time.time() < self._down_until:  # recently unreachable: don't slow every turn down
            return None
        try:
            import edge_tts
            voice = await self.voice_for(lang)
            com = edge_tts.Communicate(text, voice, connect_timeout=5, receive_timeout=20, max_retries=1)
            buf = bytearray()
            async for chunk in com.stream():
                if chunk.get("type") == "audio":
                    buf.extend(chunk["data"])
            if not buf:
                return None
        except Exception as e:  # noqa: BLE001
            log.warning("TTS failed (%s: %s); continuing with text only for 60 s", type(e).__name__, e)
            self._down_until = time.time() + 60
            return None
        self._cache[key] = bytes(buf)
        if len(self._cache) > 200:
            self._cache.popitem(last=False)
        return bytes(buf), "audio/mpeg"


_TTS: Optional[TTSEngine] = None


def get_tts() -> TTSEngine:
    global _TTS
    if _TTS is None or _TTS.name != settings.tts_engine:
        _TTS = EdgeTTS() if settings.tts_engine == "edge" else NullTTS()
    return _TTS
