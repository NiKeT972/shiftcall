"""Text-test channel: a simulated staff member answers the calling agent in text.

No audio and no network: this is what CI and the online demo use, and what makes a full
180-person run measurable in seconds.
"""
from __future__ import annotations

import asyncio
import random
from datetime import datetime

from ..config import settings
from .personas import PersonaChannel


class TextPersonaChannel:
    def __init__(self, staff: dict, now: datetime, attempt: int = 1, pending_leave: bool = False, seed: int = 0):
        rng = random.Random(f"{seed}|{staff['id']}|{now.date().isoformat()}|{attempt}")
        self.persona = PersonaChannel(staff=staff, rng=rng, now=now, pending_leave=pending_leave)
        self._asked = "greet"
        self.delay = settings.sim_turn_delay_ms / 1000

    @property
    def truth(self) -> dict:
        return self.persona.truth

    async def dial(self) -> str:
        if self.delay:
            await asyncio.sleep(self.delay * 2)  # ringing
        return self.persona.pick_up()

    async def say(self, utterance: dict, final: bool) -> None:
        self._asked = utterance.get("kind", "greet")
        if self.delay:
            await asyncio.sleep(self.delay)

    async def listen(self) -> dict:
        if self.delay:
            await asyncio.sleep(self.delay)
        return self.persona.reply(self._asked)
