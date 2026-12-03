"""Load the synthetic CRM into the database, and keep "today" filled in as days go by.

`seed_database()` runs on first start (or every start with RESEED_ON_START=true).
`ensure_attendance()` fills any missing working days up to today, so a laptop left running for a
week still has a realistic CRM each morning.
"""
from __future__ import annotations

import logging
from datetime import date, timedelta

from sqlalchemy import delete, func, select

from .. import db
from ..config import settings
from ..timeutil import today_ist
from .generate import HISTORY_DAYS, attendance_for, generate, is_working_day

log = logging.getLogger("shiftcall.seed")


def _staff_dict(s: db.Staff) -> dict:
    return {"id": s.id, "pattern": s.pattern, "weekly_off": s.weekly_off}


def seed_database(seed: int | None = None, today: date | None = None, force: bool = False) -> dict:
    """Create tables and fill them with the synthetic company. Returns counts."""
    seed = settings.data_seed if seed is None else seed
    today = today or today_ist()
    db.init_db()
    with db.session_scope() as s:
        have = s.scalar(select(func.count()).select_from(db.Staff))
        if have and not force:
            return {"seeded": False, "staff": have}

    if force:
        db.drop_all()
        db.init_db()

    g = generate(seed, today)
    with db.session_scope() as s:
        s.add_all(db.Zone(**z) for z in g.zones)
        s.add_all(db.Branch(**b) for b in g.branches)
        s.flush()
        for m in g.managers:
            s.add(db.Manager(**{k: v for k, v in m.items() if k != "covers"}))
        s.flush()
        s.add_all(db.Staff(**st) for st in g.staff)
        s.flush()
        s.add_all(db.Leave(**lv) for lv in g.leaves)
        s.add_all(db.Holiday(**h) for h in g.holidays)
    n = ensure_attendance(today, seed=seed, start=today - timedelta(days=HISTORY_DAYS))
    backfill_call_history(today, seed=seed)
    log.info("Seeded %d staff, %d managers, %d leave spells, %d attendance rows",
             len(g.staff), len(g.managers), len(g.leaves), n)
    return {"seeded": True, "staff": len(g.staff), "managers": len(g.managers), "attendance_rows": n}


def ensure_attendance(today: date | None = None, seed: int | None = None, start: date | None = None) -> int:
    """Simulated CRM: add attendance rows for working days that don't have them yet (up to today)."""
    seed = settings.data_seed if seed is None else seed
    today = today or today_ist()
    added = 0
    with db.session_scope() as s:
        if start is None:
            last = s.scalar(select(func.max(db.Attendance.day)))
            start = (last + timedelta(days=1)) if last else today - timedelta(days=HISTORY_DAYS)
        if start > today:
            return 0
        holidays = {h for h in s.scalars(select(db.Holiday.day))}
        staff = list(s.scalars(select(db.Staff).where(db.Staff.active.is_(True))))
        leaves: dict[str, list] = {}
        for lv in s.scalars(select(db.Leave).where(db.Leave.status == "approved")):
            leaves.setdefault(lv.staff_id, []).append((lv.start, lv.end))
        existing = set(s.execute(select(db.Attendance.staff_id, db.Attendance.day)
                                 .where(db.Attendance.day >= start)).all())
        d = start
        while d <= today:
            for st in staff:
                sd = _staff_dict(st)
                if (st.id, d) in existing or not is_working_day(sd, d, holidays, leaves.get(st.id, [])):
                    continue
                s.add(db.Attendance(staff_id=st.id, day=d, checkin_at=attendance_for(seed, sd, d, today)))
                added += 1
            d += timedelta(days=1)
    return added


def reset_today(today: date | None = None) -> None:
    """Demo helper: forget today's calls/escalations so 'Run now' calls people again."""
    today = today or today_ist()
    with db.session_scope() as s:
        call_ids = [c for c in s.scalars(select(db.Call.id).where(db.Call.call_date == today))]
        if call_ids:
            s.execute(delete(db.Turn).where(db.Turn.call_id.in_(call_ids)))
        s.execute(delete(db.Escalation).where(db.Escalation.day == today))
        s.execute(delete(db.Call).where(db.Call.call_date == today))


def backfill_call_history(today: date | None = None, seed: int | None = None) -> int:
    """Simulated past call outcomes for days before today, so weekly/monthly trends have data.

    For each past working day, everyone who hadn't checked in by the roster time gets one call
    record with a reason drawn from their persona (no transcript). Marked meta.backfilled = true.
    """
    import random
    from uuid import uuid4

    from ..agents.schemas import NEEDS_TIME, REASON_LABELS
    from ..timeutil import at_ist, naive_ist

    seed = settings.data_seed if seed is None else seed
    today = today or today_ist()
    added = 0
    with db.session_scope() as s:
        if s.scalar(select(func.count()).select_from(db.Call).where(db.Call.call_date < today)):
            return 0
        staff = {st.id: st for st in s.scalars(select(db.Staff))}
        cutoff = settings.roster_time
        for sid, day, t in s.execute(select(db.Attendance.staff_id, db.Attendance.day, db.Attendance.checkin_at)
                                     .where(db.Attendance.day < today)):
            if t is not None and t.time() <= cutoff:
                continue
            st = staff[sid]
            r = random.Random(f"{seed}|hist|{sid}|{day.isoformat()}")
            p = st.persona
            if r.random() > p["answer_rate"] ** 2:  # unanswered twice
                status, reason, exp = r.choice(["no_answer", "voicemail"]), "no_answer", None
            else:
                keys = list(p["reasons"])
                reason = r.choices(keys, weights=[p["reasons"][k] for k in keys])[0]
                status = "done"
                exp = f"{r.choice([11, 12, 12, 13, 14]):02d}:{r.choice(['00', '30'])}" if reason in NEEDS_TIME else None
            when = naive_ist(at_ist(day, cutoff))
            s.add(db.Call(id=f"h-{uuid4().hex[:12]}", staff_id=sid, call_date=day, attempt=1, source="text",
                          dedupe_key=f"{sid}:{day.isoformat()}:1", status=status, language=st.language,
                          started_at=when, ended_at=when, reason=reason, expected_checkin=exp,
                          confidence=0.9 if status == "done" else 1.0,
                          summary_en=REASON_LABELS[reason] + (f"; expects to check in by {exp}." if exp else "."),
                          meta={"backfilled": True}))
            added += 1
    log.info("Backfilled %d past call outcomes", added)
    return added
