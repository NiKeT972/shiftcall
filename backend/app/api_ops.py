"""Escalations, Outbox and Reports endpoints."""
from __future__ import annotations

from datetime import date
from typing import Optional

from fastapi import APIRouter, HTTPException
from fastapi.responses import FileResponse, HTMLResponse
from pydantic import BaseModel
from sqlalchemy import select

from . import db
from .reports.metrics import last_month, last_week, period_metrics
from .reports.summaries import build_report, list_report_files, report_path, send_summaries
from .timeutil import naive_ist, now_ist, today_ist

router = APIRouter(prefix="/api")


# ----------------------------------------------------------------------------- escalations
def esc_row(e: db.Escalation) -> dict:
    return {"id": e.id, "rule_id": e.rule_id, "title": e.title, "severity": e.severity, "levels": e.levels,
            "status": e.status, "day": e.day.isoformat(), "staff_id": e.staff_id, "name": e.staff.name,
            "branch": e.staff.branch.city, "owner": e.owner.name, "owner_role": e.owner.role, "detail": e.detail,
            "call_id": e.call_id, "created_at": e.created_at.isoformat(timespec="minutes"),
            "closed_at": e.closed_at.isoformat(timespec="minutes") if e.closed_at else None, "note": e.note}


@router.get("/escalations")
def list_escalations(status: Optional[str] = None, day: Optional[date] = None, limit: int = 500):
    with db.session_scope() as s:
        q = select(db.Escalation).order_by(db.Escalation.created_at.desc(), db.Escalation.id.desc())
        if status:
            q = q.where(db.Escalation.status == status)
        if day:
            q = q.where(db.Escalation.day == day)
        return [esc_row(e) for e in s.scalars(q.limit(limit))]


class CloseRequest(BaseModel):
    note: str = ""


@router.post("/escalations/{esc_id}/close")
def close_escalation(esc_id: int, req: CloseRequest):
    with db.session_scope() as s:
        e = s.get(db.Escalation, esc_id)
        if not e:
            raise HTTPException(404, "No such escalation")
        e.status, e.closed_at, e.note = "closed", naive_ist(now_ist()), req.note or e.note
        return esc_row(e)


@router.post("/escalations/{esc_id}/reopen")
def reopen_escalation(esc_id: int):
    with db.session_scope() as s:
        e = s.get(db.Escalation, esc_id)
        if not e:
            raise HTTPException(404, "No such escalation")
        e.status, e.closed_at = "open", None
        return esc_row(e)


# ----------------------------------------------------------------------------- outbox
@router.get("/outbox")
def outbox(limit: int = 200):
    with db.session_scope() as s:
        return [{"id": m.id, "kind": m.kind, "to": m.to_addr, "to_name": m.to_name, "subject": m.subject,
                 "attachments": m.attachments, "status": m.status, "detail": m.detail,
                 "created_at": m.created_at.isoformat(timespec="seconds")}
                for m in s.scalars(select(db.Email).order_by(db.Email.id.desc()).limit(limit))]


@router.get("/outbox/{email_id}/html", response_class=HTMLResponse)
def outbox_html(email_id: int):
    with db.session_scope() as s:
        m = s.get(db.Email, email_id)
        if not m:
            raise HTTPException(404, "No such email")
        return HTMLResponse(m.html)


# ----------------------------------------------------------------------------- reports
@router.get("/reports/metrics")
def metrics(kind: str = "daily", branch_id: Optional[int] = None, zone_id: Optional[int] = None):
    day = today_ist()
    start, end = {"daily": (day, day), "weekly": last_week(day), "monthly": last_month(day),
                  "last30": (date.fromordinal(day.toordinal() - 29), day)}.get(kind, (day, day))
    return period_metrics(start, end, branch_id=branch_id, zone_id=zone_id)


@router.get("/reports/files")
def report_files():
    return list_report_files()


@router.get("/reports/files/{name}")
def report_file(name: str):
    p = report_path(name)
    if not p:
        raise HTTPException(404, "No such report")
    return FileResponse(p, filename=p.name)


class SendRequest(BaseModel):
    kind: str = "daily"  # daily | weekly | monthly


@router.post("/reports/send")
async def send_now(req: SendRequest):
    """Build and e-mail one kind of summary now (the scheduler does this automatically)."""
    if req.kind not in ("daily", "weekly", "monthly"):
        raise HTTPException(422, "kind must be daily, weekly or monthly")
    return await send_summaries(req.kind)


@router.post("/reports/build")
def build_one(kind: str = "daily", manager_id: Optional[int] = None):
    """Build one report without e-mailing it (download from the Reports page)."""
    with db.session_scope() as s:
        role = {"daily": "BM", "weekly": "ZM", "monthly": "HR"}.get(kind)
        if not role:
            raise HTTPException(422, "kind must be daily, weekly or monthly")
        managers = select(db.Manager.id).where(db.Manager.role == role).order_by(db.Manager.id)
        if manager_id is not None:
            managers = managers.where(db.Manager.id == manager_id)
        mid = s.scalars(managers.limit(1)).first()
        if mid is None:
            raise HTTPException(404, f"No {role} manager found for this report")
    r = build_report(kind, mid)
    return {"files": r["files"], "scope": r["scope_label"], "kpis": r["metrics"]["kpis"]}


@router.get("/managers")
def managers():
    with db.session_scope() as s:
        return [{"id": m.id, "code": m.code, "name": m.name, "role": m.role, "email": m.email}
                for m in s.scalars(select(db.Manager).order_by(db.Manager.id))]
