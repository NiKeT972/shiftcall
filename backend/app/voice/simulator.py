"""Browser call simulator: you play the staff member, with your own microphone.

WebSocket protocol (`/ws/simulator`), JSON messages:

client -> server
    {"type": "start", "staff_id": "FS001", "answer": "answered"|"no_answer"|"voicemail", "language": "ta"?}
    {"type": "audio", "data": "<base64>", "mime": "audio/webm"}   one recorded reply (push-to-talk)
    {"type": "text", "text": "..."}                               a typed reply (no mic / no STT key)
    {"type": "hangup"}

server -> client
    {"type": "call", "call_id", "staff": {...}, "stt": bool, "tts": bool}
    {"type": "ringing"}
    {"type": "agent", "kind", "text", "text_en", "lang", "audio": "<base64 mp3>"|null, "final": bool, "tts_ms"}
    {"type": "listening"}
    {"type": "transcript", "text", "lang", "stt_ms"}             what we heard
    {"type": "translation", "text_en", "lang", "llm_ms"}          after the agent understood it
    {"type": "outcome", "status", "outcome": {...}, "escalations": [...]}
    {"type": "error", "message"}

Audio is transcribed in memory and discarded; it is written to disk only if STORE_AUDIO=true.
"""
from __future__ import annotations

import asyncio
import base64
import logging
import time
from typing import Optional
from uuid import uuid4

from fastapi import APIRouter, WebSocket, WebSocketDisconnect

from .. import db
from ..agents.call_graph import run_call
from ..config import settings
from ..timeutil import today_ist
from .stt import get_stt
from .tts import get_tts

log = logging.getLogger("shiftcall.simulator")
router = APIRouter()
REPLY_TIMEOUT_S = 60


class SimulatorChannel:
    def __init__(self, ws: WebSocket, call_id: str, answer: str):
        self.ws = ws
        self.call_id = call_id
        self.answer = answer
        self.inbox: asyncio.Queue = asyncio.Queue()
        self.last_prompt = ""
        self.latency: list[dict] = []
        self.closed = False

    async def send(self, msg: dict) -> None:
        if not self.closed:
            try:
                await self.ws.send_json(msg)
            except Exception:  # noqa: BLE001 - browser went away
                self.closed = True

    async def dial(self) -> str:
        await self.send({"type": "ringing"})
        await asyncio.sleep(1.0)
        return self.answer

    async def say(self, utt: dict, final: bool) -> None:
        t0 = time.perf_counter()
        audio = await get_tts().synthesize(utt["text"], utt["lang"])
        tts_ms = int((time.perf_counter() - t0) * 1000)
        self.last_prompt = utt["text"]
        self.latency.append({"tts_ms": tts_ms})
        await self.send({"type": "agent", "kind": utt.get("kind"), "text": utt["text"], "text_en": utt["text_en"],
                         "lang": utt["lang"], "final": final, "tts_ms": tts_ms,
                         "audio": base64.b64encode(audio[0]).decode() if audio else None,
                         "mime": audio[1] if audio else None})

    async def listen(self) -> dict:
        await self.send({"type": "listening"})
        try:
            msg = await asyncio.wait_for(self.inbox.get(), timeout=REPLY_TIMEOUT_S)
        except asyncio.TimeoutError:
            return {"text": ""}  # silence: the agent will ask again once, then close politely
        if msg is None:  # hung up
            return {"text": ""}
        if msg.get("type") == "text":
            text = (msg.get("text") or "").strip()
            await self.send({"type": "transcript", "text": text, "lang": "", "stt_ms": 0})
            return {"text": text}
        try:
            audio = base64.b64decode(msg.get("data") or "")
            ext = "webm" if "webm" in (msg.get("mime") or "webm") else "ogg" if "ogg" in msg.get("mime", "") else "wav"
            if settings.store_audio:
                d = settings.var_dir / "audio" / self.call_id
                d.mkdir(parents=True, exist_ok=True)
                (d / f"{len(self.latency)}.{ext}").write_bytes(audio)
            r = await get_stt().transcribe(audio, f"reply.{ext}", prompt=self.last_prompt)
        except Exception as e:  # noqa: BLE001
            await self.send({"type": "error", "message": f"Speech recognition failed: {e}"})
            return {"text": ""}
        if self.latency:
            self.latency[-1]["stt_ms"] = r["ms"]
        await self.send({"type": "transcript", "text": r["text"], "lang": r["lang"], "stt_ms": r["ms"]})
        return {"text": r["text"], "lang": r["lang"]}


@router.websocket("/ws/simulator")
async def simulator(ws: WebSocket):
    await ws.accept()
    task: Optional[asyncio.Task] = None
    ch: Optional[SimulatorChannel] = None
    try:
        start = await ws.receive_json()
        if start.get("type") != "start":
            await ws.send_json({"type": "error", "message": "Send a start message first"})
            return
        with db.session_scope() as s:
            st = s.get(db.Staff, start.get("staff_id") or "")
            if not st:
                await ws.send_json({"type": "error", "message": "Unknown staff member"})
                return
            lang = start.get("language") or st.language
            call_id = f"sim-{uuid4().hex[:12]}"
            s.add(db.Call(id=call_id, staff_id=st.id, call_date=today_ist(), source="simulator", language=lang,
                          status="queued"))
            staff = {"id": st.id, "name": st.name, "language": lang, "branch": st.branch.city, "role": st.role}
        ch = SimulatorChannel(ws, call_id, start.get("answer") or "answered")
        await ws.send_json({"type": "call", "call_id": call_id, "staff": staff, "stt": get_stt().name != "none",
                            "tts": get_tts().name != "none"})

        def notify(ev: dict) -> None:
            if ev.get("type") == "translation":
                asyncio.get_running_loop().create_task(ch.send(ev))

        task = asyncio.create_task(run_call(call_id, staff, ch, notify=notify))
        reader = asyncio.create_task(_read(ws, ch))
        done, _ = await asyncio.wait({task, reader}, return_when=asyncio.FIRST_COMPLETED)
        if reader in done and not task.done():  # browser hung up: let the call wind down
            for _ in range(settings.max_turns + 1):
                ch.inbox.put_nowait(None)
            await asyncio.wait_for(task, timeout=30)
        res = task.result()
        reader.cancel()
        with db.session_scope() as s:
            c = s.get(db.Call, call_id)
            c.meta = {**(c.meta or {}), "latency": ch.latency}
        escalations = []
        try:
            from ..agents.escalation import escalate_call
            escalations = await asyncio.to_thread(escalate_call, call_id)
        except Exception as e:  # noqa: BLE001
            log.warning("escalation for simulator call failed: %s", e)
        await ch.send({"type": "outcome", "status": res["status"], "outcome": res["outcome"],
                       "language": res["language"], "escalations": escalations})
    except WebSocketDisconnect:
        pass
    except Exception as e:  # noqa: BLE001
        log.exception("simulator error")
        try:
            await ws.send_json({"type": "error", "message": str(e)})
        except Exception:  # noqa: BLE001
            pass
    finally:
        if task and not task.done():
            task.cancel()
        try:
            await ws.close()
        except Exception:  # noqa: BLE001
            pass


async def _read(ws: WebSocket, ch: SimulatorChannel) -> None:
    try:
        while True:
            msg = await ws.receive_json()
            if msg.get("type") == "hangup":
                ch.closed = False
                return
            if msg.get("type") in ("audio", "text"):
                ch.inbox.put_nowait(msg)
    except WebSocketDisconnect:
        ch.closed = True
