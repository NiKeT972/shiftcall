"""Roster agent: who needs a call this morning, and in what order.

Rules, in the order they are applied:
1. A company holiday means nobody is called.
2. Inactive staff, people on their weekly off, and people on APPROVED leave are skipped
   (pending leave does not count: those people are called, and "leave not applied" is a reason).
3. Anyone with a check-in at or before the cut-off time (normally 11:00 IST) is fine.
4. Anyone already called today by an earlier run is skipped (idempotency).
5. The rest are ordered "repeat offenders first": most late/missing days in the last 30 days,
   then most calls in the last 30 days, then staff id.

`claim_calls()` then inserts one queued call per person with a UNIQUE dedupe key
(staff:date:attempt). If two runs race, the database lets only one of them claim each person.
"""
from __future__ import annotations

from dataclasses import asdict, dataclass, field
from datetime import date, datetime, timedelta
from typing import Optional
from uuid import uuid4

from sqlalchemy import func, select
from sqlalchemy.exc import IntegrityError
from sqlalchemy.orm import Session

from .. import db
from ..config import settings
from ..timeutil import at_ist, naive_ist, now_ist


@dataclass
class RosterEntry:
    staff_id: str
    name: str
    language: str
    branch: str
    branch_code: str
    late_30d: int
    calls_30d: int
    priority: int


@dataclass
class RosterResult:
    day: date
    as_of: str
    holiday: Optional[str] = None
    total_staff: int = 0
    weekly_off: list[str] = field(default_factory=list)
    on_leave: list[str] = field(default_factory=list)
    checked_in: int = 0
    already_called: list[str] = field(default_factory=list)
    to_call: list[RosterEntry] = field(default_factory=list)

    def summary(self) -> dict:
        d = asdict(self)
        d["day"] = self.day.isoformat()
        d["counts"] = {"total": self.total_staff, "weekly_off": len(self.weekly_off), "on_leave": len(self.on_leave),
                       "checked_in": self.checked_in, "already_called": len(self.already_called),
                       "to_call": len(self.to_call)}
        return d


def dedupe_key(staff_id: str, day: date, attempt: int) -> str:
    return f"{staff_id}:{day.isoformat()}:{attempt}"


def build_roster(s: Session, day: date, as_of: datetime, force_all: bool = False) -> RosterResult:
    """Work out today's call list. `force_all` ignores check-ins (used for the 180-person stress run)."""
    res = RosterResult(day=day, as_of=as_of.strftime("%H:%M"))
    hol = s.get(db.Holiday, day)
    staff = list(s.scalars(select(db.Staff).where(db.Staff.active.is_(True)).order_by(db.Staff.id)))
    res.total_staff = len(staff)
    if hol:
        res.holiday = hol.name
        return res

    on_leave = set(s.scalars(select(db.Leave.staff_id).where(
        db.Leave.status == "approved", db.Leave.start <= day, db.Leave.end >= day)))
    cutoff = naive_ist(as_of)
    checked = {sid for sid, t in s.execute(select(db.Attendance.staff_id, db.Attendance.checkin_at)
                                           .where(db.Attendance.day == day)) if t is not None and t <= cutoff}
    called = set(s.scalars(select(db.Call.staff_id).where(db.Call.call_date == day, db.Call.dedupe_key.is_not(None))))

    # History for ordering: late or unmarked days and calls over the last 30 days
    since = day - timedelta(days=30)
    late_cut = settings.late_after
    late: dict[str, int] = {}
    for sid, t in s.execute(select(db.Attendance.staff_id, db.Attendance.checkin_at)
                            .where(db.Attendance.day >= since, db.Attendance.day < day)):
        if t is None or t.time() > late_cut:
            late[sid] = late.get(sid, 0) + 1
    calls = dict(s.execute(select(db.Call.staff_id, func.count()).where(
        db.Call.call_date >= since, db.Call.call_date < day, db.Call.dedupe_key.is_not(None))
        .group_by(db.Call.staff_id)).all())

    for st in staff:
        if st.weekly_off == day.weekday():
            res.weekly_off.append(st.id)
        elif st.id in on_leave:
            res.on_leave.append(st.id)
        elif st.id in checked and not force_all:
            res.checked_in += 1
        elif st.id in called:
            res.already_called.append(st.id)
        else:
            lt, cl = late.get(st.id, 0), calls.get(st.id, 0)
            res.to_call.append(RosterEntry(staff_id=st.id, name=st.name, language=st.language, branch=st.branch.city,
                                           branch_code=st.branch.code, late_30d=lt, calls_30d=cl,
                                           priority=lt * 2 + cl))
    res.to_call.sort(key=lambda e: (-e.priority, e.staff_id))
    return res


def claim_calls(s: Session, entries: list[RosterEntry], day: date, run_id: str, source: str,
                attempt: int = 1) -> list[dict]:
    """Insert one queued call per person. Rows that already exist (another run got there first) are skipped."""
    claimed = []
    for e in entries:
        call = db.Call(id=f"c-{uuid4().hex[:12]}", run_id=run_id, staff_id=e.staff_id, call_date=day, attempt=attempt,
                       source=source, dedupe_key=dedupe_key(e.staff_id, day, attempt), status="queued",
                       language=e.language, meta={"priority": e.priority})
        try:
            with s.begin_nested():
                s.add(call)
                s.flush()
        except IntegrityError:
            continue
        claimed.append({"call_id": call.id, **asdict(e)})
    return claimed


def default_as_of(day: date) -> datetime:
    """The roster cut-off: 11:00 IST on `day`, or now if a manual run starts later than that."""
    cutoff = at_ist(day, settings.roster_time)
    now = now_ist()
    return now if now.date() == day and now > cutoff else cutoff
