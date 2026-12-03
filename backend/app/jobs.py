"""Bodies of the scheduled jobs (see scheduler.py). Later phases fill these in."""
from __future__ import annotations

import logging

from . import db
from .agents.roster import build_roster, default_as_of
from .crm.seed import ensure_attendance
from .timeutil import today_ist

log = logging.getLogger("shiftcall.jobs")


async def roster_job() -> None:
    day = today_ist()
    with db.session_scope() as s:
        r = build_roster(s, day, default_as_of(day))
    log.info("11:00 roster check: %s", r.summary()["counts"])


async def daily_job() -> None:
    log.info("daily summary (not implemented yet)")


async def weekly_job() -> None:
    log.info("weekly summary (not implemented yet)")


async def monthly_job() -> None:
    log.info("monthly summary (not implemented yet)")


async def crm_tick_job() -> None:
    log.info("CRM tick: +%d attendance rows", ensure_attendance())


JOBS = {"roster": roster_job, "daily": daily_job, "weekly": weekly_job, "monthly": monthly_job,
        "crm_tick": crm_tick_job}
