"""Roster agent: leave/holiday/weekly-off checks, cut-off time, ordering, idempotency, IST scheduling."""
from datetime import date, datetime, timedelta

from sqlalchemy import select

from app import db, timeutil
from app.agents.roster import build_roster, claim_calls, default_as_of
from app.scheduler import build_scheduler

from .conftest import NOW, TODAY


def _roster(day=TODAY, as_of=None, **kw):
    with db.session_scope() as s:
        return build_roster(s, day, as_of or timeutil.at_ist(day, NOW.time()), **kw)


def test_never_calls_people_on_approved_leave_or_weekly_off(clean_today):
    r = _roster()
    ids = {e.staff_id for e in r.to_call}
    with db.session_scope() as s:
        on_leave = set(s.scalars(select(db.Leave.staff_id).where(
            db.Leave.status == "approved", db.Leave.start <= TODAY, db.Leave.end >= TODAY)))
        off = set(s.scalars(select(db.Staff.id).where(db.Staff.weekly_off == TODAY.weekday())))
    assert on_leave and not (ids & on_leave)
    assert not (ids & off)
    assert set(r.on_leave) == on_leave - off


def test_pending_leave_is_still_called(clean_today):
    with db.session_scope() as s:
        pending = set(s.scalars(select(db.Leave.staff_id).where(
            db.Leave.status == "pending", db.Leave.start <= TODAY, db.Leave.end >= TODAY)))
        approved = set(s.scalars(select(db.Leave.staff_id).where(
            db.Leave.status == "approved", db.Leave.start <= TODAY, db.Leave.end >= TODAY)))
    r = _roster()
    expected = {p for p in pending - approved if p not in r.weekly_off}
    called_or_checked = {e.staff_id for e in r.to_call}
    # pending-leave people are either on the call list or already checked in, never "on leave"
    assert not (expected & set(r.on_leave))
    assert expected & called_or_checked or r.checked_in > 0


def test_holiday_means_no_calls():
    with db.session_scope() as s:
        hol = s.scalars(select(db.Holiday)).first()
    r = _roster(day=hol.day, as_of=timeutil.at_ist(hol.day, NOW.time()))
    assert r.holiday == hol.name and r.to_call == []


def test_checkins_before_cutoff_are_not_called(clean_today):
    early = _roster(as_of=timeutil.at_ist(TODAY, datetime(2026, 1, 1, 9, 0).time()))
    late = _roster(as_of=timeutil.at_ist(TODAY, datetime(2026, 1, 1, 12, 45).time()))
    assert len(early.to_call) > len(late.to_call)
    assert len(late.to_call) > 0  # some people never mark attendance at all


def test_counts_add_up(clean_today):
    r = _roster()
    c = r.summary()["counts"]
    assert c["weekly_off"] + c["on_leave"] + c["checked_in"] + c["already_called"] + c["to_call"] == 180


def test_repeat_offenders_first(clean_today):
    r = _roster()
    pr = [e.priority for e in r.to_call]
    assert pr == sorted(pr, reverse=True) and pr[0] > pr[-1]


def _make_run(run_id):
    with db.session_scope() as s:
        if not s.get(db.Run, run_id):
            s.add(db.Run(id=run_id, run_date=TODAY, kind="manual", mode="text", started_at=NOW))


def test_running_twice_never_calls_anyone_twice(clean_today):
    _make_run("run-a")
    _make_run("run-b")
    first = _roster()
    with db.session_scope() as s:
        a = claim_calls(s, first.to_call, TODAY, "run-a", "text")
    second = _roster()
    with db.session_scope() as s:
        b = claim_calls(s, first.to_call, TODAY, "run-b", "text")  # even a stale list can't double-call
    assert len(a) == len(first.to_call) > 0
    assert second.to_call == [] and len(second.already_called) == len(a)
    assert b == []


def test_force_all_ignores_checkins(clean_today):
    r = _roster(force_all=True)
    assert r.checked_in == 0 and len(r.to_call) == 180 - len(r.weekly_off) - len(r.on_leave)


def test_cutoff_uses_ist_not_machine_time():
    # 05:31 UTC is 11:01 IST: a manual run then uses "now", so the cut-off is 11:01 IST
    timeutil.set_now(datetime(2026, 3, 18, 5, 31, tzinfo=timeutil.ZoneInfo("UTC")))
    try:
        as_of = default_as_of(TODAY)
        assert as_of.utcoffset() == timedelta(hours=5, minutes=30)
        assert (as_of.hour, as_of.minute) == (11, 1)
    finally:
        timeutil.set_now(NOW)
    timeutil.set_now(datetime(2026, 3, 18, 8, 0))  # before 11:00 IST -> cut-off is 11:00
    try:
        assert default_as_of(TODAY).strftime("%H:%M") == "11:00"
    finally:
        timeutil.set_now(NOW)


async def test_scheduler_fires_at_11_ist_mon_to_sat():
    async def noop():
        return None

    sch = build_scheduler(roster=noop, daily=noop, weekly=noop, monthly=noop, crm_tick=noop)
    trig = sch.get_job("roster").trigger if sch.get_job("roster") else None
    sch.start(paused=True)
    try:
        trig = sch.get_job("roster").trigger
        sat = datetime(2026, 3, 21, 11, 30, tzinfo=timeutil.IST)  # Saturday, after the run
        nxt = trig.get_next_fire_time(None, sat)
        assert nxt.strftime("%A %H:%M") == "Monday 11:00"  # Sunday skipped
        assert nxt.utcoffset() == timedelta(hours=5, minutes=30)
        assert nxt.astimezone(timeutil.ZoneInfo("UTC")).strftime("%H:%M") == "05:30"
    finally:
        sch.shutdown(wait=False)
