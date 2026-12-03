"""Bodies of the scheduled jobs (see scheduler.py). Later phases fill these in."""
from __future__ import annotations

import logging

from .crm.seed import ensure_attendance

log = logging.getLogger("shiftcall.jobs")


async def roster_job() -> None:
    """11:00 IST: start the daily run (roster -> calls -> escalations -> alerts)."""
    from . import runs
    ensure_attendance()
    try:
        rid = runs.start_run(kind="scheduled")
        log.info("Scheduled roster run started: %s", rid)
    except runs.RunBusy as e:
        log.warning("Scheduled run skipped: %s", e)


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
