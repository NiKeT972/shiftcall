"""Calling agent: one LangGraph run per phone call.

    dial ──(no answer / voicemail)──────────────────────────────► END
      └─(answered)─► listen ─► understand ─┬─► ask_again ─► listen      (unclear, once)
                                           ├─► ask_time  ─► listen      (reason but no time, once)
                                           └─► close ──────────────────► END

`dial` and `listen` pause the graph with `interrupt()`. Whatever is on the other end of the line
(a text persona, the browser call simulator, or a Twilio call) resumes it with what happened:
"answered"/"no_answer"/"voicemail" for dial, and the transcribed reply for listen. The same graph
therefore drives all three call types, and every call is checkpointed under its own thread id.

Calls are short by design: at most MAX_TURNS staff replies, one re-ask, one time question, and a
polite close whatever the answer (the agent never argues).
"""
from __future__ import annotations

import asyncio
import contextvars
import logging
import time
from typing import Any, Optional, Protocol, TypedDict

from langgraph.graph import END, START, StateGraph
from langgraph.types import Command, interrupt

from .. import db
from ..config import settings
from ..timeutil import naive_ist, now_ist
from .checkpoint import get_checkpointer
from .llm import get_extractor
from .schemas import NEEDS_TIME, CallOutcome, Reason
from .scripts import LANGS, closing_kind, line

log = logging.getLogger("shiftcall.call")


class CallState(TypedDict, total=False):
    call_id: str
    staff: dict  # id, name, language
    lang: str  # current conversation language (can change mid-call)
    history: list  # [{"speaker", "text", "text_en", "lang"}]
    staff_turns: int
    asked_again: bool
    asked_time: bool
    wrong_person: bool
    outcome: Optional[dict]
    status: str
    say: dict  # next line to speak: {"kind", "text", "text_en", "lang"}
    closing: Optional[dict]
    llm_backend: str
    llm_ms: int


def _say(kind: str, lang: str, name: str) -> dict:
    text, text_en = line(kind, lang, name)
    return {"kind": kind, "text": text, "text_en": text_en, "lang": lang if lang in LANGS else "en"}


# ----------------------------------------------------------------------------- nodes
async def dial(state: CallState) -> dict:
    answer = interrupt({"type": "dial"})
    st = state["staff"]
    if answer == "no_answer":
        return {"status": "no_answer", "closing": None,
                "outcome": CallOutcome(reason=Reason.no_answer, confidence=1.0,
                                       summary_en="Did not answer the call.").model_dump(mode="json")}
    if answer == "voicemail":
        return {"status": "voicemail", "closing": _say("voicemail", state["lang"], st["name"]),
                "outcome": CallOutcome(reason=Reason.no_answer, confidence=1.0,
                                       summary_en="Call went to voicemail; message left.").model_dump(mode="json")}
    return {"status": "talking", "say": _say("greet", state["lang"], st["name"]), "staff_turns": 0, "history": []}


async def listen(state: CallState) -> dict:
    say = state["say"]
    reply = interrupt({"type": "say", **say})
    reply = reply if isinstance(reply, dict) else {"text": str(reply or "")}
    hist = list(state.get("history") or [])
    hist.append({"speaker": "agent", **{k: say[k] for k in ("text", "text_en", "lang")}})
    hist.append({"speaker": "staff", "text": (reply.get("text") or "").strip(), "text_en": reply.get("text_en") or "",
                 "lang": reply.get("lang") or ""})
    return {"history": hist, "staff_turns": state.get("staff_turns", 0) + 1}


async def understand(state: CallState) -> dict:
    hist = list(state["history"])
    last = dict(hist[-1])
    a = await get_extractor().analyse(hist, state["staff"]["language"], now_ist(), last.get("text_en", ""))
    last["lang"] = a.language if last["text"] else state["lang"]
    if a.translation_en and not last.get("text_en"):
        last["text_en"] = a.translation_en
    hist[-1] = last
    upd: dict[str, Any] = {"history": hist, "llm_backend": a.backend, "llm_ms": a.latency_ms,
                           "wrong_person": a.wrong_person}
    # The person switched language: carry on in theirs
    if last["text"] and a.language in LANGS and a.language != state["lang"]:
        upd["lang"] = a.language
    prev = state.get("outcome")
    if a.outcome:
        new = a.outcome.model_dump(mode="json")
        if prev and not new.get("expected_checkin") and prev.get("expected_checkin") \
                and new["reason"] in NEEDS_TIME:
            new["expected_checkin"] = prev["expected_checkin"]
        if prev and new["reason"] == "other" and prev["reason"] != "other":  # a bare time doesn't erase the reason
            new = {**prev, "expected_checkin": new.get("expected_checkin") or prev.get("expected_checkin")}
        upd["outcome"] = new
    return upd


def after_understand(state: CallState) -> str:
    turns_left = state.get("staff_turns", 0) < settings.max_turns
    if state.get("wrong_person"):
        return "close"
    out = state.get("outcome")
    if not out:
        return "ask_again" if turns_left and not state.get("asked_again") else "close"
    if out["reason"] in NEEDS_TIME and not out.get("expected_checkin") and turns_left and not state.get("asked_time"):
        return "ask_time"
    return "close"


async def ask_again(state: CallState) -> dict:
    return {"say": _say("ask_again", state["lang"], state["staff"]["name"]), "asked_again": True}


async def ask_time(state: CallState) -> dict:
    return {"say": _say("ask_time", state["lang"], state["staff"]["name"]), "asked_time": True}


async def close(state: CallState) -> dict:
    out = state.get("outcome")
    if state.get("wrong_person"):
        out = CallOutcome(reason=Reason.other, confidence=0.9,
                          summary_en="Someone else answered: wrong number.").model_dump(mode="json")
        status = "wrong_person"
    else:
        status = "done"
        if not out:
            out = CallOutcome(reason=Reason.other, confidence=0.2,
                              summary_en="Could not understand the reply after asking again.").model_dump(mode="json")
    kind = closing_kind(out["reason"], state.get("wrong_person", False))
    return {"outcome": out, "status": status, "closing": _say(kind, state["lang"], state["staff"]["name"])}


def build_call_graph() -> StateGraph:
    g = StateGraph(CallState)
    for name, fn in (("dial", dial), ("listen", listen), ("understand", understand), ("ask_again", ask_again),
                     ("ask_time", ask_time), ("close", close)):
        g.add_node(name, fn)
    g.add_edge(START, "dial")
    g.add_conditional_edges("dial", lambda s: "listen" if s["status"] == "talking" else END, ["listen", END])
    g.add_edge("listen", "understand")
    g.add_conditional_edges("understand", after_understand, ["ask_again", "ask_time", "close"])
    g.add_edge("ask_again", "listen")
    g.add_edge("ask_time", "listen")
    g.add_edge("close", END)
    return g


_COMPILED: dict[int, Any] = {}


async def call_graph():
    saver = await get_checkpointer()
    key = id(saver)
    if key not in _COMPILED:
        _COMPILED[key] = build_call_graph().compile(checkpointer=saver)
    return _COMPILED[key]


# ----------------------------------------------------------------------------- driver
class Channel(Protocol):
    """The other end of the line: text persona, browser simulator or Twilio."""

    async def dial(self) -> str: ...  # "answered" | "no_answer" | "voicemail"

    async def say(self, utterance: dict, final: bool) -> None: ...

    async def listen(self) -> dict: ...  # {"text", "text_en"?, "lang"?}


def _save_turn(call_id: str, idx: int, speaker: str, item: dict, latency_ms: Optional[int] = None) -> None:
    with db.session_scope() as s:
        s.add(db.Turn(call_id=call_id, idx=idx, speaker=speaker, language=item.get("lang") or "en",
                      text=item.get("text") or "", text_en=item.get("text_en") or None,
                      at=naive_ist(now_ist()), latency_ms=latency_ms))


def _update_call(call_id: str, **fields) -> None:
    with db.session_scope() as s:
        c = s.get(db.Call, call_id)
        for k, v in fields.items():
            setattr(c, k, v)


async def run_call(call_id: str, staff: dict, channel: Channel, notify=None) -> dict:
    """Drive one call to the end. Returns {"status", "outcome", "language", "turns"}.

    The graph runs in a fresh context so that, when called from inside the roster run graph,
    LangGraph treats it as an independent graph (its own thread and interrupts), not a subgraph.
    """
    task = asyncio.get_running_loop().create_task(_run_call(call_id, staff, channel, notify),
                                                  context=contextvars.Context())
    return await task


async def _run_call(call_id: str, staff: dict, channel: Channel, notify=None) -> dict:
    notify = notify or (lambda ev: None)
    graph = await call_graph()
    cfg = {"configurable": {"thread_id": call_id}}
    lang = staff["language"]
    _update_call(call_id, status="ringing", started_at=naive_ist(now_ist()))
    notify({"type": "call", "call_id": call_id, "staff_id": staff["id"], "status": "ringing"})

    result = await graph.ainvoke({"call_id": call_id, "staff": staff, "lang": lang}, cfg)
    idx = 0
    t_reply = None
    while result.get("__interrupt__"):
        req = result["__interrupt__"][0].value
        if req["type"] == "dial":
            resume: Any = await channel.dial()
            if resume == "answered":
                _update_call(call_id, status="talking")
                notify({"type": "call", "call_id": call_id, "staff_id": staff["id"], "status": "talking"})
        else:
            lat = int((time.perf_counter() - t_reply) * 1000) if t_reply else None
            _save_turn(call_id, idx, "agent", req, lat)
            idx += 1
            notify({"type": "turn", "call_id": call_id, "speaker": "agent", "text_en": req["text_en"]})
            await channel.say(req, final=False)
            reply = await channel.listen()
            t_reply = time.perf_counter()
            reply_lang = reply.get("lang") or ""
            _save_turn(call_id, idx, "staff", {**reply, "lang": reply_lang or lang})
            idx += 1
            notify({"type": "turn", "call_id": call_id, "speaker": "staff", "text_en": reply.get("text_en") or ""})
            resume = reply
        result = await graph.ainvoke(Command(resume=resume), cfg)
        if req["type"] == "say":  # the extractor has now read the reply: share its translation
            last = next((h for h in reversed(result.get("history") or []) if h["speaker"] == "staff"), None)
            if last:
                notify({"type": "translation", "call_id": call_id, "text_en": last.get("text_en") or "",
                        "lang": last.get("lang") or lang, "llm_ms": result.get("llm_ms"),
                        "llm": result.get("llm_backend")})

    closing = result.get("closing")
    if closing:
        lat = int((time.perf_counter() - t_reply) * 1000) if t_reply else None
        _save_turn(call_id, idx, "agent", closing, lat)
        await channel.say(closing, final=True)
    # Back-fill English translations the extractor produced for staff turns
    hist = result.get("history") or []
    staff_turns = [h for h in hist if h["speaker"] == "staff"]
    if staff_turns:
        with db.session_scope() as s:
            rows = [t for t in s.get(db.Call, call_id).turns if t.speaker == "staff"]
            for row, h in zip(rows, staff_turns):
                row.text_en = row.text_en or h.get("text_en") or None
                row.language = h.get("lang") or row.language
    out = result.get("outcome") or {}
    _update_call(call_id, status=result.get("status", "done"), ended_at=naive_ist(now_ist()),
                 reason=out.get("reason"), expected_checkin=out.get("expected_checkin"),
                 needs_help=bool(out.get("needs_help")), confidence=out.get("confidence"),
                 summary_en=out.get("summary_en"), language=result.get("lang", lang))
    with db.session_scope() as s:
        c = s.get(db.Call, call_id)
        c.meta = {**(c.meta or {}), "llm": result.get("llm_backend"), "turns": result.get("staff_turns", 0)}
    notify({"type": "call", "call_id": call_id, "staff_id": staff["id"], "status": result.get("status"),
            "reason": out.get("reason"), "expected_checkin": out.get("expected_checkin")})
    return {"status": result.get("status"), "outcome": out, "language": result.get("lang", lang),
            "turns": result.get("staff_turns", 0)}
