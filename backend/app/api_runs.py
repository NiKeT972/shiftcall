"""Runs (start, list, live events over SSE) and the calls log."""
from __future__ import annotations

import asyncio
import json
from datetime import date
from typing import Optional

from fastapi import APIRouter, HTTPException
from fastapi.responses import StreamingResponse
from pydantic import BaseModel
from sqlalchemy import select

from . import db, runs
from .agents.events import BUS
from .agents.run_graph import topology
from .agents.schemas import REASON_LABELS
from .crm.seed import ensure_attendance, reset_today
from .timeutil import today_ist

router = APIRouter(prefix="/api")


class RunRequest(BaseModel):
    force_all: bool = False  # call everyone who is working today (stress / evaluation)
    reset_today: bool = False  # demo: forget today's calls first, so people are called again


@router.get("/graph")
def graph():
    return topology()


@router.post("/runs")
async def start(req: RunRequest):
    day = today_ist()
    if req.reset_today:
        if runs.active_run_id():
            raise HTTPException(409, "A run is in progress")
        reset_today(day)
    try:
        ensure_attendance(day)
        rid = runs.start_run(kind="manual", force_all=req.force_all, day=day)
    except runs.RunBusy as e:
        raise HTTPException(409, {"message": str(e), "run_id": e.run_id})
    return {"run_id": rid}


def _run_row(r: db.Run) -> dict:
    return {"id": r.id, "date": r.run_date.isoformat(), "kind": r.kind, "mode": r.mode, "status": r.status,
            "started_at": r.started_at.isoformat(timespec="seconds"),
            "finished_at": r.finished_at.isoformat(timespec="seconds") if r.finished_at else None,
            "stats": r.stats or {}, "error": r.error}


@router.get("/runs")
def list_runs(limit: int = 20):
    with db.session_scope() as s:
        rows = s.scalars(select(db.Run).order_by(db.Run.started_at.desc()).limit(limit))
        return {"active": runs.active_run_id(), "runs": [_run_row(r) for r in rows]}


@router.get("/runs/{run_id}")
def get_run(run_id: str):
    with db.session_scope() as s:
        r = s.get(db.Run, run_id)
        if not r:
            raise HTTPException(404, "No such run")
        return _run_row(r)


@router.get("/runs/{run_id}/events")
async def events(run_id: str, since: int = 0):
    """Server-Sent Events: replays stored events from `since`, then streams new ones."""
    with db.session_scope() as s:
        run = s.get(db.Run, run_id)
        if run is None:
            raise HTTPException(404, "No such run")
        finished = run.status in ("completed", "error")
    q = BUS.subscribe(run_id)
    backlog = BUS.history(run_id, since)

    async def stream():
        last = since - 1
        try:
            for ev in backlog:
                last = ev["seq"]
                yield f"data: {json.dumps(ev)}\n\n"
            if finished:
                return
            while True:
                try:
                    ev = await asyncio.wait_for(q.get(), timeout=15)
                except asyncio.TimeoutError:
                    yield ": keep-alive\n\n"
                    continue
                if ev["seq"] <= last:
                    continue
                last = ev["seq"]
                yield f"data: {json.dumps(ev)}\n\n"
                if ev.get("type") == "status" and ev.get("status") in ("completed", "error"):
                    break
        finally:
            BUS.unsubscribe(run_id, q)

    return StreamingResponse(stream(), media_type="text/event-stream",
                             headers={"Cache-Control": "no-cache", "X-Accel-Buffering": "no"})


# ----------------------------------------------------------------------------- calls log
def call_row(c: db.Call) -> dict:
    return {"id": c.id, "run_id": c.run_id, "staff_id": c.staff_id, "name": c.staff.name,
            "branch": c.staff.branch.city, "branch_code": c.staff.branch.code, "language": c.language,
            "date": c.call_date.isoformat(), "attempt": c.attempt, "source": c.source, "status": c.status,
            "reason": c.reason, "reason_label": REASON_LABELS.get(c.reason or "", c.reason),
            "expected_checkin": c.expected_checkin, "needs_help": c.needs_help, "confidence": c.confidence,
            "summary_en": c.summary_en, "escalated": c.escalated,
            "started_at": c.started_at.isoformat(timespec="seconds") if c.started_at else None,
            "ended_at": c.ended_at.isoformat(timespec="seconds") if c.ended_at else None}


@router.get("/calls")
def list_calls(day: Optional[date] = None, branch: Optional[str] = None, reason: Optional[str] = None,
               status: Optional[str] = None, source: Optional[str] = None, run_id: Optional[str] = None,
               limit: int = 500):
    with db.session_scope() as s:
        q = select(db.Call).join(db.Staff).join(db.Branch).order_by(db.Call.started_at.desc().nulls_last(),
                                                                  db.Call.id)
        if run_id:
            q = q.where(db.Call.run_id == run_id)
        elif day:
            q = q.where(db.Call.call_date == day)
        if branch:
            q = q.where(db.Branch.code == branch)
        if reason:
            q = q.where(db.Call.reason == reason)
        if status:
            q = q.where(db.Call.status == status)
        if source:
            q = q.where(db.Call.source == source)
        return [call_row(c) for c in s.scalars(q.limit(limit))]


@router.get("/calls/{call_id}")
def get_call(call_id: str):
    with db.session_scope() as s:
        c = s.get(db.Call, call_id)
        if not c:
            raise HTTPException(404, "No such call")
        return {**call_row(c), "meta": c.meta,
                "turns": [{"idx": t.idx, "speaker": t.speaker, "language": t.language, "text": t.text,
                           "text_en": t.text_en, "at": t.at.isoformat(timespec="seconds"),
                           "latency_ms": t.latency_ms} for t in c.turns]}


@router.post("/demo/reset-today")
def demo_reset():
    if runs.active_run_id():
        raise HTTPException(409, "A run is in progress")
    reset_today()
    return {"ok": True, "day": today_ist().isoformat()}
