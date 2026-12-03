"""Optional real phone calls through a Twilio trial account.

Off unless TWILIO_ENABLED=true and every TWILIO_* value plus PUBLIC_BASE_URL is set. Safety rules:

* Every call goes to TWILIO_TEST_TO_NUMBER (your own verified number), never to a staff member's
  number, whoever the call is "for". A trial account can only call verified numbers anyway.
* A scheduled run in CALL_MODE=twilio phones at most TWILIO_MAX_CALLS_PER_RUN people (default 1);
  everyone else in that run is handled in text mode, so one phone is not rung fourteen times.
* Recordings of the staff member's reply are downloaded, transcribed and deleted from Twilio
  straight away. Nothing is written to disk unless STORE_AUDIO=true.
* Webhooks are checked against Twilio's X-Twilio-Signature header.

How a call flows (all over plain HTTPS, no Twilio SDK needed):

    dial()   POST /Calls.json (Url=/twilio/voice/{key}, MachineDetection=Enable, StatusCallback)
    Twilio → /twilio/voice/{key}         answered (or a machine): we answer with a short pause + redirect
    Twilio → /twilio/next/{key}          we wait for the calling agent's next step and reply with TwiML:
                                         <Play> the TTS audio (or <Say>), then <Record> or <Hangup>
    Twilio → /twilio/recorded/{key}      the reply recording: fetch, transcribe, delete, hand to listen()
    Twilio → /twilio/status/{key}        no-answer / busy / failed / completed
"""
from __future__ import annotations

import asyncio
import base64
import hashlib
import hmac
import logging
import uuid
from dataclasses import dataclass, field
from typing import Optional
from xml.sax.saxutils import escape

import httpx
from fastapi import APIRouter, HTTPException, Request
from fastapi.responses import Response
from pydantic import BaseModel

from ..config import settings
from .stt import get_stt
from .tts import get_tts

log = logging.getLogger("shiftcall.twilio")
router = APIRouter()

API = "https://api.twilio.com/2010-04-01"
SAY_LANG = {"hi": "hi-IN", "ta": "ta-IN", "te": "te-IN", "ml": "ml-IN", "mr": "mr-IN", "en": "en-IN"}
DIAL_TIMEOUT_S = 70        # ringing + answering-machine detection
LISTEN_TIMEOUT_S = 45      # how long we wait for a recorded reply
NEXT_WAIT_S = 8            # how long a /next webhook waits for the agent before asking Twilio to come back


# ----------------------------------------------------------------------------- helpers
def valid_signature(url: str, params: dict, signature: str, token: str) -> bool:
    """Twilio request validation: HMAC-SHA1 over the full URL plus the sorted POST parameters."""
    data = url + "".join(f"{k}{params[k]}" for k in sorted(params))
    digest = base64.b64encode(hmac.new(token.encode(), data.encode(), hashlib.sha1).digest()).decode()
    return hmac.compare_digest(digest, signature or "")


def _auth() -> tuple[str, str]:
    return settings.twilio_account_sid, settings.twilio_auth_token


async def _rest(method: str, path: str, data: Optional[dict] = None) -> httpx.Response:
    """One call to the Twilio REST API (patched in tests)."""
    async with httpx.AsyncClient(timeout=20, auth=_auth()) as c:
        r = await c.request(method, f"{API}/Accounts/{settings.twilio_account_sid}{path}", data=data)
        r.raise_for_status()
        return r


async def _download(url: str) -> bytes:
    async with httpx.AsyncClient(timeout=30, auth=_auth(), follow_redirects=True) as c:
        r = await c.get(url)
        r.raise_for_status()
        return r.content


def _public(path: str) -> str:
    return settings.public_base_url.rstrip("/") + path


def _twiml(body: str) -> Response:
    return Response(f'<?xml version="1.0" encoding="UTF-8"?><Response>{body}</Response>', media_type="application/xml")


# ----------------------------------------------------------------------------- per-call session
@dataclass
class _Session:
    key: str
    staff: dict
    answered: asyncio.Future
    actions: asyncio.Queue = field(default_factory=asyncio.Queue)  # ("say", utt, n) | ("listen",) | ("hangup",)
    replies: asyncio.Queue = field(default_factory=asyncio.Queue)
    audio: dict = field(default_factory=dict)  # n -> (bytes, mime)
    call_sid: str = ""
    ended: bool = False
    last_prompt: str = ""


SESSIONS: dict[str, _Session] = {}


class TwilioChannel:
    """Channel for the call graph that talks to a real phone through Twilio."""

    def __init__(self, staff: dict):
        if not settings.twilio_configured:
            raise RuntimeError("Twilio is not configured (see .env.example)")
        self.key = uuid.uuid4().hex
        loop = asyncio.get_running_loop()
        self.s = _Session(key=self.key, staff=staff, answered=loop.create_future())
        SESSIONS[self.key] = self.s
        self._n = 0

    async def dial(self) -> str:
        try:
            r = await _rest("POST", "/Calls.json", {
                "To": settings.twilio_test_to_number, "From": settings.twilio_from_number,
                "Url": _public(f"/twilio/voice/{self.key}"), "Method": "POST",
                "StatusCallback": _public(f"/twilio/status/{self.key}"), "StatusCallbackMethod": "POST",
                "StatusCallbackEvent": "initiated ringing answered completed",
                "MachineDetection": "Enable", "Timeout": "25",
            })
            self.s.call_sid = r.json().get("sid", "")
            res = await asyncio.wait_for(asyncio.shield(self.s.answered), timeout=DIAL_TIMEOUT_S)
        except asyncio.TimeoutError:
            res = "no_answer"
        except Exception:
            self.close()
            raise
        if res == "no_answer":
            self.close()
        return res

    async def say(self, utterance: dict, final: bool) -> None:
        if self.s.ended:
            return
        self._n += 1
        audio = await get_tts().synthesize(utterance["text"], utterance.get("lang", "en"))
        if audio:
            self.s.audio[self._n] = audio
        self.s.last_prompt = utterance["text"]
        await self.s.actions.put(("say", utterance, self._n))
        if final:
            await self.s.actions.put(("hangup",))
            asyncio.get_running_loop().call_later(120, self.close)  # let Twilio fetch the last audio first

    async def listen(self) -> dict:
        if self.s.ended:
            return {"text": ""}
        await self.s.actions.put(("listen",))
        try:
            return await asyncio.wait_for(self.s.replies.get(), timeout=LISTEN_TIMEOUT_S)
        except asyncio.TimeoutError:
            return {"text": ""}

    def close(self) -> None:
        SESSIONS.pop(self.key, None)


# ----------------------------------------------------------------------------- webhook logic
def _session(key: str) -> _Session:
    s = SESSIONS.get(key)
    if not s:
        raise HTTPException(404, "Unknown call")
    return s


async def on_voice(key: str, params: dict) -> Response:
    s = _session(key)
    answered_by = params.get("AnsweredBy", "human")
    result = "voicemail" if answered_by.startswith("machine") or answered_by == "fax" else "answered"
    if not s.answered.done():
        s.answered.set_result(result)
    if result == "voicemail":  # the agent will say its voicemail line next; /next plays it and hangs up
        pass
    return _twiml(f'<Pause length="1"/><Redirect method="POST">{escape(_public(f"/twilio/next/{key}"))}</Redirect>')


async def on_next(key: str) -> Response:
    s = _session(key)
    parts: list[str] = []
    timeout = NEXT_WAIT_S
    while True:
        try:
            act = await asyncio.wait_for(s.actions.get(), timeout=timeout)
        except asyncio.TimeoutError:
            break
        if act[0] == "say":
            utt, n = act[1], act[2]
            if n in s.audio:
                parts.append(f"<Play>{escape(_public(f'/twilio/audio/{key}/{n}'))}</Play>")
            else:
                parts.append(f'<Say language="{SAY_LANG.get(utt.get("lang"), "en-IN")}">{escape(utt["text"])}</Say>')
            timeout = 2  # the graph asks to listen (or hangs up) right after speaking
            continue
        if act[0] == "listen":
            parts.append(f'<Record action="{escape(_public(f"/twilio/recorded/{key}"))}" method="POST" '
                         'maxLength="20" timeout="3" playBeep="false" trim="trim-silence"/>')
            # if they say nothing, Twilio falls through to here: come back and let the agent decide
            parts.append(f'<Redirect method="POST">{escape(_public(f"/twilio/silence/{key}"))}</Redirect>')
            return _twiml("".join(parts))
        if act[0] == "hangup":
            return _twiml("".join(parts) + "<Hangup/>")
    parts.append(f'<Pause length="1"/><Redirect method="POST">{escape(_public(f"/twilio/next/{key}"))}</Redirect>')
    return _twiml("".join(parts))


async def on_silence(key: str) -> Response:
    s = _session(key)
    await s.replies.put({"text": ""})
    return await on_next(key)


async def on_recorded(key: str, params: dict) -> Response:
    s = _session(key)
    url, rec_sid = params.get("RecordingUrl", ""), params.get("RecordingSid", "")
    reply = {"text": ""}
    if url:
        try:
            audio = await _download(url + ".wav")
            if settings.store_audio:
                d = settings.var_dir / "audio" / key
                d.mkdir(parents=True, exist_ok=True)
                (d / f"{rec_sid or uuid.uuid4().hex}.wav").write_bytes(audio)
            r = await get_stt().transcribe(audio, "reply.wav", prompt=s.last_prompt)
            reply = {"text": r["text"], "lang": r["lang"]}
        except Exception as e:  # noqa: BLE001
            log.warning("Could not transcribe Twilio recording: %s", e)
        finally:
            if rec_sid:
                try:
                    await _rest("DELETE", f"/Recordings/{rec_sid}.json")
                except Exception as e:  # noqa: BLE001
                    log.warning("Could not delete recording %s: %s", rec_sid, e)
    await s.replies.put(reply)
    return await on_next(key)


async def on_status(key: str, params: dict) -> Response:
    s = SESSIONS.get(key)
    if s:
        st = params.get("CallStatus", "")
        if st in ("no-answer", "busy", "failed", "canceled") and not s.answered.done():
            s.answered.set_result("no_answer")
        if st in ("completed", "no-answer", "busy", "failed", "canceled"):
            s.ended = True
            if s.replies.empty():
                await s.replies.put({"text": ""})  # wake a listen() that is waiting on a caller who hung up
            if not s.answered.done():
                s.answered.set_result("no_answer")
    return Response(status_code=204)


# ----------------------------------------------------------------------------- FastAPI routes
async def _params(request: Request) -> dict:
    form = await request.form()
    params = {k: str(v) for k, v in form.items()}
    sig = request.headers.get("X-Twilio-Signature", "")
    # Twilio signs the public URL it called, which behind a proxy differs from request.url
    url = _public(request.url.path) + (f"?{request.url.query}" if request.url.query else "")
    if not valid_signature(url, params, sig, settings.twilio_auth_token):
        raise HTTPException(403, "Bad Twilio signature")
    return params


@router.post("/twilio/voice/{key}")
async def voice_hook(key: str, request: Request):
    return await on_voice(key, await _params(request))


@router.post("/twilio/next/{key}")
async def next_hook(key: str, request: Request):
    await _params(request)
    return await on_next(key)


@router.post("/twilio/silence/{key}")
async def silence_hook(key: str, request: Request):
    await _params(request)
    return await on_silence(key)


@router.post("/twilio/recorded/{key}")
async def recorded_hook(key: str, request: Request):
    return await on_recorded(key, await _params(request))


@router.post("/twilio/status/{key}")
async def status_hook(key: str, request: Request):
    return await on_status(key, await _params(request))


@router.get("/twilio/audio/{key}/{n}")
async def audio(key: str, n: int):
    s = _session(key)
    if n not in s.audio:
        raise HTTPException(404)
    data, mime = s.audio[n]
    return Response(data, media_type=mime)


# ----------------------------------------------------------------------------- "Call my phone"
class PhoneCallRequest(BaseModel):
    staff_id: str
    language: Optional[str] = None


@router.post("/api/twilio/call")
async def call_my_phone(req: PhoneCallRequest):
    """Play one staff member's call on your own verified phone (the simulator's "Call my phone")."""
    if not settings.twilio_configured:
        raise HTTPException(400, "Twilio is not configured: set TWILIO_* and PUBLIC_BASE_URL in .env")
    from .. import db
    from ..agents.call_graph import run_call
    from ..timeutil import today_ist

    with db.session_scope() as s:
        st = s.get(db.Staff, req.staff_id)
        if not st:
            raise HTTPException(404, "Unknown staff member")
        lang = req.language or st.language
        call_id = f"tw-{uuid.uuid4().hex[:12]}"
        s.add(db.Call(id=call_id, staff_id=st.id, call_date=today_ist(), source="twilio", language=lang,
                      status="queued"))
        staff = {"id": st.id, "name": st.name, "language": lang, "persona": st.persona}
    ch = TwilioChannel(staff)

    async def go():
        try:
            await run_call(call_id, staff, ch)
            from ..agents.escalation import escalate_call
            await asyncio.to_thread(escalate_call, call_id)
        except Exception:  # noqa: BLE001
            log.exception("Twilio call %s failed", call_id)
            with db.session_scope() as s:
                s.get(db.Call, call_id).status = "failed"

    _TASKS.add(t := asyncio.get_running_loop().create_task(go()))
    t.add_done_callback(_TASKS.discard)
    return {"call_id": call_id, "to": _mask(settings.twilio_test_to_number)}


_TASKS: set = set()


def _mask(num: str) -> str:
    return num[:3] + "•" * max(0, len(num) - 5) + num[-2:] if len(num) > 5 else "•••"
