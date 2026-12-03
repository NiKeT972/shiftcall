"""Bodies of the scheduled jobs (see scheduler.py)."""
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
    from .reports.summaries import send_summaries
    log.info("daily summaries: %s", await send_summaries("daily"))


async def weekly_job() -> None:
    from .reports.summaries import send_summaries
    log.info("weekly summaries: %s", await send_summaries("weekly"))


async def monthly_job() -> None:
    from .reports.summaries import send_summaries
    log.info("monthly summaries: %s", await send_summaries("monthly"))


async def crm_tick_job() -> None:
    log.info("CRM tick: +%d attendance rows", ensure_attendance())


JOBS = {"roster": roster_job, "daily": daily_job, "weekly": weekly_job, "monthly": monthly_job,
        "crm_tick": crm_tick_job}
