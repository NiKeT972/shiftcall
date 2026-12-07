"""Twilio path with the REST API and the phone mocked: webhook flow, safety rules, signatures."""
import asyncio
import base64
import hashlib
import hmac
from uuid import uuid4

import pytest

from app import db
from app.agents import run_graph
from app.agents.call_graph import run_call
from app.config import settings
from app.voice import twilio_calls as tw

from .conftest import TODAY

TEST_TO = "+10000000001"


@pytest.fixture
def twilio_on(monkeypatch):
    for k, v in {"twilio_enabled": True, "twilio_account_sid": "AC_test", "twilio_auth_token": "secret",
                 "twilio_from_number": "+10000000000", "twilio_test_to_number": TEST_TO,
                 "public_base_url": "https://demo.invalid"}.items():
        monkeypatch.setattr(settings, k, v)
    sent = []
    dialed = asyncio.Queue()

    class Resp:
        def json(self):
            return {"sid": "CA_test"}

    async def fake_rest(method, path, data=None):
        sent.append((method, path, data))
        if path == "/Calls.json":
            dialed.put_nowait((method, path, data))
        return Resp()

    async def fake_download(url):
        return b"RIFF-fake-wav"

    replies = iter(["I am at a dealer visit, I will reach the office by 1 pm", ""])

    class FakeSTT:
        name = "fake"

        async def transcribe(self, audio, filename, prompt=""):
            return {"text": next(replies, ""), "lang": "en", "ms": 5, "engine": "fake"}

    monkeypatch.setattr(tw, "_rest", fake_rest)
    monkeypatch.setattr(tw, "_download", fake_download)
    monkeypatch.setattr(tw, "get_stt", lambda: FakeSTT())
    return sent, dialed


def test_signature_check():
    url, params = "https://demo.invalid/twilio/next/abc", {"CallSid": "CA1", "From": "+1"}
    data = url + "CallSid" + "CA1" + "From" + "+1"
    sig = base64.b64encode(hmac.new(b"tok", data.encode(), hashlib.sha1).digest()).decode()
    assert tw.valid_signature(url, params, sig, "tok")
    assert not tw.valid_signature(url, {**params, "From": "+2"}, sig, "tok")
    assert not tw.valid_signature(url, params, sig, "other")


def test_channel_refuses_when_not_configured():
    with pytest.raises(RuntimeError):
        asyncio.run(_make_channel())


async def _make_channel():
    return tw.TwilioChannel({"id": "FS001", "name": "x", "language": "en"})


async def test_full_phone_call(twilio_on, clean_today):
    sent, dialed = twilio_on
    cid = f"tw-{uuid4().hex[:8]}"
    with db.session_scope() as s:
        st = s.get(db.Staff, "FS001")
        s.add(db.Call(id=cid, staff_id=st.id, call_date=TODAY, source="twilio", language="en"))
        staff = {"id": st.id, "name": st.name, "language": "en"}
    ch = tw.TwilioChannel(staff)
    task = asyncio.create_task(run_call(cid, staff, ch))
    # the call goes to the verified test number only, with answering-machine detection
    method, path, data = await asyncio.wait_for(dialed.get(), timeout=10)
    assert (method, path) == ("POST", "/Calls.json")
    assert data["To"] == TEST_TO and data["MachineDetection"] == "Enable"
    assert data["Url"] == f"https://demo.invalid/twilio/voice/{ch.key}"

    r = await tw.on_voice(ch.key, {"AnsweredBy": "human"})
    assert b"/twilio/next/" in r.body
    twiml = (await tw.on_next(ch.key)).body.decode()
    assert "<Say" in twiml and "automated call" in twiml and "<Record" in twiml  # disclosure first
    while "<Hangup/>" not in twiml:
        twiml = (await tw.on_recorded(ch.key, {"RecordingUrl": "https://api.invalid/rec/RE1",
                                              "RecordingSid": "RE1"})).body.decode()
    res = await asyncio.wait_for(task, 5)

    assert res["status"] == "done"
    assert res["outcome"]["reason"] == "dealer_visit" and res["outcome"]["expected_checkin"] == "13:00"
    assert ("DELETE", "/Recordings/RE1.json", None) in sent  # recordings are deleted after use
    with db.session_scope() as s:
        assert s.get(db.Call, cid).status == "done"


async def test_machine_and_no_answer(twilio_on):
    _, dialed = twilio_on
    staff = {"id": "FS002", "name": "x", "language": "en"}
    ch = tw.TwilioChannel(staff)
    d = asyncio.create_task(ch.dial())
    await asyncio.wait_for(dialed.get(), timeout=10)
    await tw.on_voice(ch.key, {"AnsweredBy": "machine_end_beep"})
    assert await d == "voicemail"

    ch2 = tw.TwilioChannel(staff)
    d2 = asyncio.create_task(ch2.dial())
    await asyncio.wait_for(dialed.get(), timeout=10)
    await tw.on_status(ch2.key, {"CallStatus": "no-answer"})
    assert await d2 == "no_answer"
    assert ch2.key not in tw.SESSIONS  # cleaned up


async def test_run_rings_phone_only_once(twilio_on):
    with db.session_scope() as s:
        people = [{"id": st.id, "name": st.name, "language": st.language, "persona": st.persona}
                  for st in (s.get(db.Staff, f"FS00{i}") for i in range(1, 4))]
    chans = [run_graph.make_channel("twilio", p, 1, False, run_id="run-x") for p in people]
    kinds = [type(c).__name__ for c in chans]
    assert kinds.count("TwilioChannel") == settings.twilio_max_calls_per_run == 1
    for c in chans:
        if isinstance(c, tw.TwilioChannel):
            c.close()
    run_graph._phone_calls.clear()


def test_webhook_rejects_bad_signature(twilio_on):
    from fastapi.testclient import TestClient
    from app.main import app
    with TestClient(app) as c:
        r = c.post("/twilio/next/abc", data={"CallSid": "CA1"}, headers={"X-Twilio-Signature": "nope"})
        assert r.status_code == 403
