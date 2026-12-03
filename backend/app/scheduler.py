"""APScheduler jobs, all in Asia/Kolkata time.

    roster run       Mon–Sat at ROSTER_TIME (11:00)
    daily summary    Mon–Sat at DAILY_SUMMARY_TIME (13:00), one email per Branch Manager
    weekly summary   Mondays at WEEKLY_SUMMARY_TIME, one email per Zonal Manager (last week)
    monthly summary  1st of the month at MONTHLY_SUMMARY_TIME, to HR (last month)
    CRM tick         every day at 00:05: the simulated CRM adds the new day's attendance rows

Job bodies are passed in by main.py so this module stays free of circular imports.
Sunday is skipped by the cron; holidays and individual weekly offs are handled by the roster agent.
"""
from __future__ import annotations

import logging
from typing import Awaitable, Callable

from apscheduler.schedulers.asyncio import AsyncIOScheduler
from apscheduler.triggers.cron import CronTrigger

from .config import settings

log = logging.getLogger("shiftcall.scheduler")
Job = Callable[[], Awaitable[None]]


def build_scheduler(*, roster: Job, daily: Job, weekly: Job, monthly: Job, crm_tick: Job) -> AsyncIOScheduler:
    tz = settings.timezone
    sch = AsyncIOScheduler(timezone=tz)

    def cron(t, **kw) -> CronTrigger:
        return CronTrigger(hour=t.hour, minute=t.minute, timezone=tz, **kw)

    # misfire_grace_time: if the laptop was asleep at 11:00, still run when it wakes within 2 hours
    common = {"coalesce": True, "max_instances": 1, "misfire_grace_time": 7200}
    sch.add_job(roster, cron(settings.roster_time, day_of_week="mon-sat"), id="roster", **common)
    sch.add_job(daily, cron(settings.daily_summary_time, day_of_week="mon-sat"), id="daily_summary", **common)
    sch.add_job(weekly, cron(settings.weekly_summary_time, day_of_week="mon"), id="weekly_summary", **common)
    sch.add_job(monthly, cron(settings.monthly_summary_time, day="1"), id="monthly_summary", **common)
    sch.add_job(crm_tick, CronTrigger(hour=0, minute=5, timezone=tz), id="crm_tick", **common)
    return sch


def describe(sch: AsyncIOScheduler | None) -> list[dict]:
    if not sch:
        return []
    return [{"id": j.id, "next_run": j.next_run_time.isoformat(timespec="minutes") if j.next_run_time else None}
            for j in sch.get_jobs()]
