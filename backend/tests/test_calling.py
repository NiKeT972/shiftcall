"""Calling agent (text-test mode): structured outcomes, re-asks, language switch, no answer, full runs."""
from uuid import uuid4

from sqlalchemy import select

from app import db, runs
from app.agents.call_graph import run_call
from app.agents.schemas import CallOutcome

from .conftest import TODAY


class Scripted:
    """A channel that answers with fixed replies and records what the agent said."""

    def __init__(self, replies, pick_up="answered"):
        self.replies = list(replies)
        self.pick_up = pick_up
        self.said = []

    async def dial(self):
        return self.pick_up

    async def say(self, utt, final):
        self.said.append((utt["kind"], utt["lang"], utt["text"]))

    async def listen(self):
        r = self.replies.pop(0) if self.replies else ""
        return r if isinstance(r, dict) else {"text": r}


def _new_call(staff_id="FS001", lang="hi"):
    cid = f"t-{uuid4().hex[:8]}"
    with db.session_scope() as s:
        st = s.get(db.Staff, staff_id)
        s.add(db.Call(id=cid, staff_id=staff_id, call_date=TODAY, source="simulator", language=lang))
        return cid, {"id": st.id, "name": st.name, "language": lang}


async def test_reason_and_time_in_one_reply():
    cid, staff = _new_call(lang="hi")
    ch = Scripted(["माफ़ कीजिए, ऐप में हाज़िरी लगाना भूल गया। साढ़े 12 बजे तक लगा दूँगा।"])
    res = await run_call(cid, staff, ch)
    assert res["status"] == "done"
    out = CallOutcome(**res["outcome"])
    assert out.reason.value == "forgot_to_mark" and out.expected_checkin == "12:30"
    assert [k for k, *_ in ch.said] == ["greet", "close_ok"]
    with db.session_scope() as s:
        c = s.get(db.Call, cid)
        assert c.reason == "forgot_to_mark" and len(c.turns) == 3
        assert "automated call" in c.turns[0].text_en  # disclosure in the opening line


async def test_disclosure_in_every_language():
    from app.agents.scripts import LANGS, line
    for lang in LANGS:
        text, en = line("greet", lang, "Test Person")
        assert "HR" in text and "automated call" in en


async def test_asks_for_time_when_missing():
    cid, staff = _new_call(lang="ta")
    ch = Scripted(["காலையில் நேராக டீலர் விசிட்டுக்கு போனேன்.", "சுமார் 1 மணிக்கு."])
    res = await run_call(cid, staff, ch)
    assert [k for k, *_ in ch.said] == ["greet", "ask_time", "close_ok"]
    assert res["outcome"]["reason"] == "dealer_visit" and res["outcome"]["expected_checkin"] == "13:00"


async def test_unclear_audio_asked_again_once_then_close():
    cid, staff = _new_call(lang="te")
    ch = Scripted(["హలో? హలో... సిగ్నల్ సరిగా లేదు", "", ""])
    res = await run_call(cid, staff, ch)
    kinds = [k for k, *_ in ch.said]
    assert kinds.count("ask_again") == 1 and kinds[-1] == "close_neutral"
    assert res["outcome"]["reason"] == "other" and res["outcome"]["confidence"] < 0.5
    assert res["turns"] <= 3


async def test_switches_language_mid_call():
    cid, staff = _new_call(lang="ml")
    ch = Scripted(["Sorry, I am travelling, the bus is late.", "Around 12:30."])
    res = await run_call(cid, staff, ch)
    langs = [lang for _, lang, _ in ch.said]
    assert langs[0] == "ml" and langs[1:] == ["en", "en"]  # greet in Malayalam, then English
    assert res["language"] == "en" and res["outcome"]["expected_checkin"] == "12:30"


async def test_no_answer_and_voicemail():
    cid, staff = _new_call()
    res = await run_call(cid, staff, Scripted([], pick_up="no_answer"))
    assert res["status"] == "no_answer" and res["outcome"]["reason"] == "no_answer"
    cid2, staff2 = _new_call()
    ch = Scripted([], pick_up="voicemail")
    res2 = await run_call(cid2, staff2, ch)
    assert res2["status"] == "voicemail" and ch.said[0][0] == "voicemail"


async def test_wrong_person():
    cid, staff = _new_call(lang="mr")
    ch = Scripted(["चुकीचा नंबर आहे, इथे या नावाचं कोणी नाही."])
    res = await run_call(cid, staff, ch)
    assert res["status"] == "wrong_person" and ch.said[-1][0] == "wrong_person"


async def test_sick_gets_no_time_question_and_care_close():
    cid, staff = _new_call(lang="en")
    ch = Scripted(["I have high fever, not coming today. Please help."])
    res = await run_call(cid, staff, ch)
    assert res["outcome"]["reason"] == "sick" and res["outcome"]["needs_help"] is True
    assert [k for k, *_ in ch.said] == ["greet", "close_care"]


async def test_full_text_run_and_idempotent_rerun(clean_today):
    rid = runs.start_run(kind="manual", mode="text")
    await runs.wait(rid)
    with db.session_scope() as s:
        run = s.get(db.Run, rid)
        assert run.status == "completed", run.error
        stats = run.stats
        calls = list(s.scalars(select(db.Call).where(db.Call.run_id == rid)))
    assert stats["people_called"] == stats["roster"]["to_call"] > 0
    assert stats["called_on_leave"] == []
    assert all(c.status in ("done", "no_answer", "voicemail", "wrong_person") for c in calls)
    assert all(c.attempt in (1, 2) for c in calls)
    assert stats["reason_accuracy"] is not None and stats["reason_accuracy"] > 0.7

    rid2 = runs.start_run(kind="manual", mode="text")  # same day again
    await runs.wait(rid2)
    with db.session_scope() as s:
        assert s.get(db.Run, rid2).stats["calls_made"] == 0


async def test_retry_unanswered_once(clean_today, monkeypatch):
    from app.agents import personas
    orig = personas.PersonaChannel.pick_up
    first_attempts = set()

    def never_first_time(self):  # nobody answers the first call; everyone answers the retry
        key = self.staff["id"]
        if key not in first_attempts:
            first_attempts.add(key)
            self.truth = {"reason": "no_answer", "expected_checkin": None, "needs_help": False}
            return "no_answer"
        return orig(self) if False else "answered"

    monkeypatch.setattr(personas.PersonaChannel, "pick_up", never_first_time)
    rid = runs.start_run(kind="manual", mode="text")
    await runs.wait(rid)
    with db.session_scope() as s:
        stats = s.get(db.Run, rid).stats
        calls = list(s.scalars(select(db.Call).where(db.Call.run_id == rid)))
    assert stats["retries"] == stats["people_called"] > 0
    assert max(c.attempt for c in calls) == 2
    assert {c.staff_id for c in calls if c.attempt == 2} == {c.staff_id for c in calls if c.attempt == 1}
