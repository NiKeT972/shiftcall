"""Starting and tracking roster runs. Only one run at a time; people-level idempotency is in the roster agent."""
from __future__ import annotations

import asyncio
import logging
import time
from collections import Counter
from datetime import date, datetime
from typing import Optional
from uuid import uuid4

from sqlalchemy import select

from . import db
from .agents.events import BUS
from .agents.roster import default_as_of
from .agents.run_graph import execute
from .config import settings
from .timeutil import naive_ist, now_ist, today_ist

log = logging.getLogger("shiftcall.runs")
_TASKS: dict[str, asyncio.Task] = {}


class RunBusy(Exception):
    def __init__(self, run_id: str):
        super().__init__(f"Run {run_id} is still in progress")
        self.run_id = run_id


def active_run_id() -> Optional[str]:
    for rid, t in _TASKS.items():
        if not t.done():
            return rid
    return None


def start_run(kind: str = "manual", force_all: bool = False, mode: Optional[str] = None,
              day: Optional[date] = None, as_of: Optional[datetime] = None) -> str:
    """Create a run and start it in the background. Raises RunBusy if one is running."""
    busy = active_run_id()
    if busy:
        raise RunBusy(busy)
    mode = mode or settings.call_mode
    day = day or today_ist()
    as_of = as_of or default_as_of(day)
    run_id = f"run-{now_ist().strftime('%Y%m%d-%H%M%S')}-{uuid4().hex[:4]}"
    with db.session_scope() as s:
        s.add(db.Run(id=run_id, run_date=day, kind=kind, mode=mode, status="running",
                     started_at=naive_ist(now_ist()), stats={"force_all": force_all}))
    BUS.publish(run_id, {"type": "status", "status": "running", "kind": kind, "mode": mode,
                         "as_of": as_of.strftime("%H:%M")})
    _TASKS[run_id] = asyncio.get_running_loop().create_task(_drive(run_id, day, as_of, mode, force_all))
    return run_id


async def _drive(run_id: str, day: date, as_of: datetime, mode: str, force_all: bool) -> None:
    t0 = time.perf_counter()
    try:
        state = await execute(run_id, day, as_of, mode, force_all)
        stats = run_stats(run_id, state, time.perf_counter() - t0)
        with db.session_scope() as s:
            r = s.get(db.Run, run_id)
            r.status, r.finished_at, r.stats = "completed", naive_ist(now_ist()), {**(r.stats or {}), **stats}
        BUS.publish(run_id, {"type": "status", "status": "completed", "stats": stats})
        log.info("run %s finished: %s", run_id, stats)
    except Exception as e:  # noqa: BLE001
        log.exception("run %s failed", run_id)
        with db.session_scope() as s:
            r = s.get(db.Run, run_id)
            r.status, r.error, r.finished_at = "error", str(e), naive_ist(now_ist())
        BUS.publish(run_id, {"type": "status", "status": "error", "error": str(e)})


async def wait(run_id: str) -> None:
    t = _TASKS.get(run_id)
    if t:
        await t


def run_stats(run_id: str, state: dict, seconds: float) -> dict:
    """Headline numbers for a finished run (also used by the evaluation)."""
    roster = state.get("roster") or {}
    first = state.get("results") or []
    retries = state.get("retry_results") or []
    with db.session_scope() as s:
        calls = list(s.scalars(select(db.Call).where(db.Call.run_id == run_id)))
        on_leave = set(roster.get("on_leave") or [])
        called_on_leave = sorted({c.staff_id for c in calls} & on_leave)
        final = {}
        for c in sorted(calls, key=lambda c: c.attempt):
            final[c.staff_id] = c
        reasons = Counter(c.reason for c in final.values() if c.reason)
        truth = [(c.meta or {}).get("truth") for c in calls if (c.meta or {}).get("truth")
                 and c.status == "done"]
        correct = sum(1 for c in calls if c.status == "done" and (c.meta or {}).get("truth")
                      and c.meta["truth"].get("reason") == c.reason)
        t_ok = sum(1 for c in calls if c.status == "done" and (c.meta or {}).get("truth")
                   and c.meta["truth"].get("reason") == c.reason
                   and c.meta["truth"].get("expected_checkin") == c.expected_checkin)
    return {
        "seconds": round(seconds, 1),
        "people_called": len({c.staff_id for c in calls}),
        "calls_made": len(calls),
        "retries": len(retries),
        "reached": sum(1 for c in final.values() if c.status in ("done", "wrong_person")),
        "unreachable": sum(1 for c in final.values() if c.status in ("no_answer", "voicemail")),
        "failed": sum(1 for c in calls if c.status == "failed"),
        "escalations": len(state.get("escalations") or []),
        "reasons": dict(reasons),
        "roster": roster.get("counts", {}),
        "holiday": roster.get("holiday"),
        "called_on_leave": called_on_leave,
        "reason_accuracy": round(correct / len(truth), 3) if truth else None,
        "reason_and_time_accuracy": round(t_ok / len(truth), 3) if truth else None,
        "first_round": len(first),
    }
