"""Escalation agent: turns call outcomes and attendance history into alerts for BM / ZM / HR.

Rules live in config/escalation.yaml (see the comments there). Each escalation has a dedupe key
rule:staff:period, so re-running a day, or a person being late on several days of the same week,
never produces duplicates.
"""
from __future__ import annotations

import logging
from datetime import date
from functools import lru_cache
from pathlib import Path
from typing import Optional

import yaml
from sqlalchemy import select
from sqlalchemy.exc import IntegrityError

from .. import db
from ..config import REPO_DIR, settings
from ..timeutil import month_bounds, naive_ist, now_ist, week_bounds

log = logging.getLogger("shiftcall.escalation")
RULES_FILE = REPO_DIR / "config" / "escalation.yaml"
CALL_KEYS = {"status_in", "reason_in", "reason_not_in", "attempt_gte", "needs_help", "confidence_lt"}
HISTORY_KEYS = {"late_days_week_gte", "late_days_month_gte"}


@lru_cache
def load_rules(path: Optional[str] = None) -> list[dict]:
    data = yaml.safe_load(Path(path or RULES_FILE).read_text("utf-8")) or {}
    rules = data.get("rules") or []
    for r in rules:
        unknown = set(r.get("when", {})) - CALL_KEYS - HISTORY_KEYS
        if unknown:
            raise ValueError(f"Rule {r.get('id')}: unknown condition(s) {sorted(unknown)}")
        if not r.get("levels") or not set(r["levels"]) <= {"BM", "ZM", "HR"}:
            raise ValueError(f"Rule {r.get('id')}: levels must be BM, ZM and/or HR")
    return rules


def _call_matches(when: dict, c: db.Call) -> bool:
    if "status_in" in when and c.status not in when["status_in"]:
        return False
    if "reason_in" in when and c.reason not in when["reason_in"]:
        return False
    if "reason_not_in" in when and c.reason in when["reason_not_in"]:
        return False
    if "attempt_gte" in when and c.attempt < when["attempt_gte"]:
        return False
    if "needs_help" in when and bool(c.needs_help) != bool(when["needs_help"]):
        return False
    if "confidence_lt" in when and (c.confidence is None or c.confidence >= when["confidence_lt"]):
        return False
    return True


def late_days(s, staff_id: str, start: date, end: date) -> int:
    """Working days in [start, end] where the person checked in after LATE_AFTER or never marked."""
    n = 0
    for t in s.scalars(select(db.Attendance.checkin_at).where(
            db.Attendance.staff_id == staff_id, db.Attendance.day >= start, db.Attendance.day <= end)):
        if t is None or t.time() > settings.late_after:
            n += 1
    return n


def _period_key(period: str, day: date) -> str:
    if period == "week":
        return f"w{week_bounds(day)[0].isoformat()}"
    if period == "month":
        return day.strftime("m%Y-%m")
    return day.isoformat()


def _owner(st: db.Staff, levels: list[str]) -> int:
    return {"BM": st.bm_id, "ZM": st.zm_id, "HR": st.hr_id}[levels[0]]


def _detail(st: db.Staff, c: Optional[db.Call], extra: str = "") -> str:
    bits = [f"{st.name} ({st.id}, {st.branch.city})"]
    if c is not None:
        if c.summary_en:
            bits.append(c.summary_en)
        bits.append(f"call {c.status}, attempt {c.attempt}, language {c.language}")
    if extra:
        bits.append(extra)
    return " · ".join(bits)


def _create(s, rule: dict, st: db.Staff, day: date, call: Optional[db.Call], run_id: Optional[str],
            extra: str = "") -> Optional[dict]:
    key = f"{rule['id']}:{st.id}:{_period_key(rule.get('period', 'day'), day)}"
    if s.scalar(select(db.Escalation.id).where(db.Escalation.dedupe_key == key)):
        return None
    levels = list(rule["levels"])
    e = db.Escalation(dedupe_key=key, rule_id=rule["id"], staff_id=st.id, call_id=call.id if call else None,
                      run_id=run_id, day=day, levels=levels, owner_id=_owner(st, levels),
                      severity=rule.get("severity", "medium"), title=rule.get("title", rule["id"]),
                      detail=_detail(st, call, extra), status="open", created_at=naive_ist(now_ist()))
    try:
        with s.begin_nested():
            s.add(e)
            s.flush()
    except IntegrityError:  # another run created it a moment ago
        return None
    if call is not None:
        call.escalated = True
    return {"id": e.id, "rule_id": e.rule_id, "staff_id": st.id, "name": st.name, "branch": st.branch.city,
            "levels": levels, "severity": e.severity, "title": e.title, "detail": e.detail, "call_id": e.call_id}


def _evaluate(s, calls: list[db.Call], day: date, run_id: Optional[str], include_history: bool) -> list[dict]:
    rules = load_rules()
    created = []
    # Only the latest attempt per person counts (a retry replaces the first call's result)
    latest: dict[str, db.Call] = {}
    for c in sorted(calls, key=lambda c: c.attempt):
        latest[c.staff_id] = c
    wk, mo = week_bounds(day)[0], month_bounds(day)[0]
    for staff_id, c in latest.items():
        st = c.staff
        for rule in rules:
            when = rule.get("when", {})
            if set(when) & CALL_KEYS and not _call_matches(when, c):
                continue
            extra = ""
            if set(when) & HISTORY_KEYS:
                if not include_history:
                    continue
                if "late_days_week_gte" in when:
                    n = late_days(s, staff_id, wk, day)
                    if n < when["late_days_week_gte"]:
                        continue
                    extra = f"{n} late/unmarked days this week"
                if "late_days_month_gte" in when:
                    n = late_days(s, staff_id, mo, day)
                    if n < when["late_days_month_gte"]:
                        continue
                    extra = f"{n} late/unmarked days this month"
            e = _create(s, rule, st, day, c, run_id, extra)
            if e:
                created.append(e)
    return created


def escalate_run(run_id: str, day: date) -> list[dict]:
    """Apply all rules to the calls of one roster run."""
    with db.session_scope() as s:
        calls = list(s.scalars(select(db.Call).where(db.Call.run_id == run_id)))
        return _evaluate(s, calls, day, run_id, include_history=True)


def escalate_call(call_id: str) -> list[dict]:
    """Call-based rules for a single (simulator) call. History rules belong to the daily run."""
    with db.session_scope() as s:
        c = s.get(db.Call, call_id)
        if c is None:
            return []
        return _evaluate(s, [c], c.call_date, None, include_history=False)
