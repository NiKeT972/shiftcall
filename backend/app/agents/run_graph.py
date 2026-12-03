"""The daily run: three agents in one LangGraph.

    START ─► roster ─┬─► call × N (parallel, Send API, capped by CALL_CONCURRENCY) ─► gather
                     └─► gather (nobody to call)
    gather ─┬─► retry × M (unanswered calls, once, after RETRY_AFTER_MINUTES) ─► escalate
            └─► escalate (nobody to retry)
    escalate ─► notify ─► END

* roster   – Roster agent: today's call list (leave/holiday/weekly-off aware) and claims each call.
* call     – Calling agent: one sub-run per person (see call_graph.py).
* retry    – Calling agent again, for no-answer / voicemail, once.
* escalate – Escalation agent: applies config/escalation.yaml to the outcomes and history.
* notify   – Sends the BM / ZM / HR alerts for this run right away.

Progress goes to the event bus, so the Today page can draw the graph and the call queue live.
"""
from __future__ import annotations

import asyncio
import operator
import time
from datetime import date, datetime
from typing import Annotated, Any, TypedDict

from langgraph.graph import END, START, StateGraph
from langgraph.types import Send

from .. import db
from ..config import settings
from ..timeutil import naive_ist, now_ist, to_ist
from .call_graph import run_call
from .checkpoint import get_checkpointer
from .events import BUS
from .roster import build_roster, claim_calls

NODE_META = {
    "roster": {"title": "Roster agent", "subtitle": "Who hasn't checked in by 11:00", "agent": "roster"},
    "call": {"title": "Calling agent", "subtitle": "One call per person, in parallel", "agent": "calling"},
    "gather": {"title": "Collect outcomes", "subtitle": "Structured reasons", "agent": "calling"},
    "retry": {"title": "Retry unanswered", "subtitle": "Once, after 15 minutes", "agent": "calling"},
    "escalate": {"title": "Escalation agent", "subtitle": "Rules in escalation.yaml", "agent": "escalation"},
    "notify": {"title": "Alert managers", "subtitle": "BM · ZM · HR emails", "agent": "escalation"},
}


class RunState(TypedDict, total=False):
    run_id: str
    day: str
    as_of: str
    force_all: bool
    mode: str
    roster: dict
    queue: list
    results: Annotated[list, operator.add]
    retry_results: Annotated[list, operator.add]
    escalations: list
    notified: dict


def _emit(run_id: str, ev: dict) -> None:
    BUS.publish(run_id, ev)


def _node(run_id: str, node: str, status: str, detail: str = "", **extra) -> None:
    _emit(run_id, {"type": "node", "node": node, "status": status, "detail": detail, **extra})


def _staff_payload(staff_id: str) -> tuple[dict, bool]:
    """Staff dict for the call graph and whether they have pending (unapproved) leave today."""
    with db.session_scope() as s:
        st = s.get(db.Staff, staff_id)
        pending = s.query(db.Leave).filter(db.Leave.staff_id == staff_id, db.Leave.status == "pending",
                                           db.Leave.start <= now_ist().date(),
                                           db.Leave.end >= now_ist().date()).count() > 0
        return {"id": st.id, "name": st.name, "language": st.language, "persona": st.persona}, pending


_phone_calls: dict[str, int] = {}


def make_channel(mode: str, staff: dict, attempt: int, pending_leave: bool, run_id: str = ""):
    """Text persona by default. In twilio mode the first TWILIO_MAX_CALLS_PER_RUN calls of a run ring your
    own verified phone; the rest stay in text mode so one test phone is not rung by every call."""
    if mode == "twilio" and settings.twilio_configured:
        used = _phone_calls.get(run_id, 0)
        if used < settings.twilio_max_calls_per_run:
            _phone_calls[run_id] = used + 1
            from ..voice.twilio_calls import TwilioChannel
            return TwilioChannel(staff)
    from .channels import TextPersonaChannel
    return TextPersonaChannel(staff, now_ist(), attempt=attempt, pending_leave=pending_leave, seed=settings.data_seed)


async def _place_call(run_id: str, item: dict, attempt: int) -> dict:
    staff, pending = _staff_payload(item["staff_id"])
    ch = make_channel(item.get("mode", "text"), staff, attempt, pending, run_id)
    t0 = time.perf_counter()
    try:
        res = await run_call(item["call_id"], staff, ch, notify=lambda ev: _emit(run_id, ev))
    except Exception as e:  # one failed call must not sink the run
        with db.session_scope() as s:
            c = s.get(db.Call, item["call_id"])
            c.status, c.summary_en = "failed", f"Call failed: {type(e).__name__}: {e}"[:300]
        _emit(run_id, {"type": "call", "call_id": item["call_id"], "staff_id": item["staff_id"], "status": "failed"})
        res = {"status": "failed", "outcome": {}, "turns": 0}
    truth = getattr(ch, "truth", None)
    if truth:
        with db.session_scope() as s:
            c = s.get(db.Call, item["call_id"])
            c.meta = {**(c.meta or {}), "truth": truth}
    return {**res, "call_id": item["call_id"], "staff_id": item["staff_id"], "attempt": attempt,
            "seconds": round(time.perf_counter() - t0, 2), "ended": now_ist().isoformat()}


# ----------------------------------------------------------------------------- nodes
async def roster_node(state: RunState) -> dict:
    run_id = state["run_id"]
    _node(run_id, "roster", "running")
    day = date.fromisoformat(state["day"])
    as_of = datetime.fromisoformat(state["as_of"])
    with db.session_scope() as s:
        r = build_roster(s, day, as_of, force_all=state.get("force_all", False))
        claimed = claim_calls(s, r.to_call, day, run_id, state.get("mode", "text"))
    for c in claimed:
        c["mode"] = state.get("mode", "text")
    summ = r.summary()
    counts = summ["counts"]
    _emit(run_id, {"type": "roster", "counts": counts, "holiday": r.holiday,
                   "queue": [{"call_id": c["call_id"], "staff_id": c["staff_id"], "name": c["name"],
                              "language": c["language"], "branch": c["branch"], "priority": c["priority"]}
                             for c in claimed]})
    detail = (f"Holiday ({r.holiday}): nobody to call" if r.holiday else
              f"{counts['to_call']} to call · {counts['checked_in']} checked in · {counts['on_leave']} on leave"
              f" · {counts['weekly_off']} weekly off")
    _node(run_id, "roster", "done", detail)
    if claimed:
        _node(run_id, "call", "running", f"0/{len(claimed)} calls", total=len(claimed), done=0)
    return {"roster": {"counts": counts, "holiday": r.holiday, "on_leave": r.on_leave,
                       "weekly_off": r.weekly_off}, "queue": claimed}


def route_calls(state: RunState) -> Any:
    q = state.get("queue") or []
    if not q:
        return "gather"
    return [Send("call", {"run_id": state["run_id"], "item": item}) for item in q]


_progress: dict[str, list[int]] = {}


async def call_node(payload: dict) -> dict:
    run_id = payload["run_id"]
    res = await _place_call(run_id, payload["item"], attempt=1)
    done = _progress.setdefault(run_id, [0])
    done[0] += 1
    _emit(run_id, {"type": "progress", "node": "call", "done": done[0]})
    return {"results": [res]}


async def gather_node(state: RunState) -> dict:
    run_id = state["run_id"]
    res = state.get("results") or []
    if res:
        answered = sum(r["status"] in ("done", "wrong_person") for r in res)
        _node(run_id, "call", "done", f"{len(res)} calls · {answered} answered", total=len(res), done=len(res))
    _node(run_id, "gather", "done", f"{len(res)} outcomes recorded" if res else "No calls needed")
    unreached = [r for r in res if r["status"] in ("no_answer", "voicemail")]
    if unreached:
        _node(run_id, "retry", "waiting",
              f"{len(unreached)} to retry after {settings.retry_after_minutes} min", total=len(unreached), done=0)
    return {}


def route_retry(state: RunState) -> Any:
    res = state.get("results") or []
    todo = [r for r in res if r["status"] in ("no_answer", "voicemail")]
    if not todo:
        return "escalate"
    return [Send("retry", {"run_id": state["run_id"], "first": r, "mode": state.get("mode", "text"),
                           "day": state["day"]}) for r in todo]


async def retry_node(payload: dict) -> dict:
    run_id, first = payload["run_id"], payload["first"]
    # Wait until RETRY_AFTER_MINUTES after the first attempt (simulated as a short real wait in text mode)
    if payload["mode"] == "text":
        await asyncio.sleep(settings.sim_retry_wait_seconds)
    else:
        due = to_ist(datetime.fromisoformat(first["ended"])).timestamp() + settings.retry_after_minutes * 60
        await asyncio.sleep(max(0.0, due - now_ist().timestamp()))
    day = date.fromisoformat(payload["day"])
    with db.session_scope() as s:
        st = s.get(db.Staff, first["staff_id"])
        from .roster import RosterEntry
        entry = RosterEntry(staff_id=st.id, name=st.name, language=st.language, branch=st.branch.city,
                            branch_code=st.branch.code, late_30d=0, calls_30d=0, priority=0)
        claimed = claim_calls(s, [entry], day, run_id, payload["mode"], attempt=2)
    if not claimed:  # already retried by another run
        return {"retry_results": []}
    item = {**claimed[0], "mode": payload["mode"]}
    _emit(run_id, {"type": "call", "call_id": item["call_id"], "staff_id": st.id, "status": "queued",
                   "attempt": 2, "name": st.name, "language": st.language, "branch": st.branch.city})
    res = await _place_call(run_id, item, attempt=2)
    with db.session_scope() as s:
        s.get(db.Call, item["call_id"]).meta = {**(s.get(db.Call, item["call_id"]).meta or {}),
                                                 "first_call": first["call_id"]}
    return {"retry_results": [res]}


async def escalate_node(state: RunState) -> dict:
    run_id = state["run_id"]
    retries = state.get("retry_results") or []
    if retries:
        reached = sum(r["status"] in ("done", "wrong_person") for r in retries)
        _node(run_id, "retry", "done", f"{len(retries)} retried · {reached} reached", total=len(retries),
              done=len(retries))
    _node(run_id, "escalate", "running")
    from .escalation import escalate_run
    created = await asyncio.to_thread(escalate_run, run_id, date.fromisoformat(state["day"]))
    for e in created:
        _emit(run_id, {"type": "escalation", **e})
    _node(run_id, "escalate", "done", f"{len(created)} escalation(s)" if created else "Nothing to escalate")
    return {"escalations": created}


async def notify_node(state: RunState) -> dict:
    run_id = state["run_id"]
    _node(run_id, "notify", "running")
    from ..mail.alerts import send_run_alerts
    sent = await send_run_alerts(run_id, state.get("escalations") or [])
    _node(run_id, "notify", "done", f"{sent['emails']} alert email(s) to {sent['recipients']} manager(s)"
          if sent["emails"] else "No alerts needed")
    return {"notified": sent}


def build_run_graph() -> StateGraph:
    g = StateGraph(RunState)
    g.add_node("roster", roster_node)
    g.add_node("call", call_node)
    g.add_node("gather", gather_node)
    g.add_node("retry", retry_node)
    g.add_node("escalate", escalate_node)
    g.add_node("notify", notify_node)
    g.add_edge(START, "roster")
    g.add_conditional_edges("roster", route_calls, ["call", "gather"])
    g.add_edge("call", "gather")
    g.add_conditional_edges("gather", route_retry, ["retry", "escalate"])
    g.add_edge("retry", "escalate")
    g.add_edge("escalate", "notify")
    g.add_edge("notify", END)
    return g


_COMPILED: dict[int, Any] = {}


async def run_graph():
    saver = await get_checkpointer()
    if id(saver) not in _COMPILED:
        _COMPILED[id(saver)] = build_run_graph().compile(checkpointer=saver)
    return _COMPILED[id(saver)]


def topology() -> dict:
    """Nodes and edges for the React Flow view (no checkpointer needed)."""
    gg = build_run_graph().compile().get_graph()
    nodes = [{"id": n, **NODE_META.get(n, {"title": "Start" if n == "__start__" else "End"})} for n in gg.nodes]
    edges = [{"source": e.source, "target": e.target, "conditional": bool(e.conditional)} for e in gg.edges]
    return {"nodes": nodes, "edges": edges, "mermaid": gg.draw_mermaid()}


async def execute(run_id: str, day: date, as_of: datetime, mode: str, force_all: bool = False) -> dict:
    graph = await run_graph()
    _progress[run_id] = [0]
    cfg = {"configurable": {"thread_id": run_id}, "max_concurrency": settings.call_concurrency,
           "recursion_limit": 100}
    try:
        return await graph.ainvoke({"run_id": run_id, "day": day.isoformat(), "as_of": as_of.isoformat(),
                                    "mode": mode, "force_all": force_all, "results": [], "retry_results": []}, cfg)
    finally:
        _progress.pop(run_id, None)
        _phone_calls.pop(run_id, None)
