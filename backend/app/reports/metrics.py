"""Numbers behind the daily / weekly / monthly summaries (also used by the Reports page charts).

Late day = a working day where the person checked in after LATE_AFTER (10:00) or never marked
attendance. Late rate = late days / working staff-days.
"""
from __future__ import annotations

from collections import Counter, defaultdict
from datetime import date, timedelta
from typing import Optional

from sqlalchemy import select

from .. import db
from ..agents.schemas import REASON_LABELS
from ..config import settings


def _scope_staff(s, branch_id: Optional[int], zone_id: Optional[int], hr_id: Optional[int]) -> list[db.Staff]:
    q = select(db.Staff).join(db.Branch).where(db.Staff.active.is_(True))
    if branch_id:
        q = q.where(db.Staff.branch_id == branch_id)
    if zone_id:
        q = q.where(db.Branch.zone_id == zone_id)
    if hr_id:
        q = q.where(db.Staff.hr_id == hr_id)
    return list(s.scalars(q))


def period_metrics(start: date, end: date, branch_id: Optional[int] = None, zone_id: Optional[int] = None,
                   hr_id: Optional[int] = None, include_calls: bool = False) -> dict:
    with db.session_scope() as s:
        staff = _scope_staff(s, branch_id, zone_id, hr_id)
        ids = {st.id for st in staff}
        by_id = {st.id: st for st in staff}

        days = defaultdict(lambda: [0, 0])  # day -> [staff-days, late]
        branches = defaultdict(lambda: [0, 0])
        late_per_staff: Counter = Counter()
        for sid, d, t in s.execute(select(db.Attendance.staff_id, db.Attendance.day, db.Attendance.checkin_at)
                                   .where(db.Attendance.day >= start, db.Attendance.day <= end)):
            if sid not in ids:
                continue
            late = t is None or t.time() > settings.late_after
            b = by_id[sid].branch.city
            days[d][0] += 1
            branches[b][0] += 1
            if late:
                days[d][1] += 1
                branches[b][1] += 1
                late_per_staff[sid] += 1

        calls = [c for c in s.scalars(select(db.Call).where(db.Call.call_date >= start, db.Call.call_date <= end,
                                                             db.Call.dedupe_key.is_not(None)))
                 if c.staff_id in ids]
        final: dict[tuple, db.Call] = {}
        for c in sorted(calls, key=lambda c: c.attempt):
            final[(c.staff_id, c.call_date)] = c
        reasons = Counter(c.reason for c in final.values() if c.reason)
        calls_per_staff = Counter(k[0] for k in final)
        reason_per_staff: dict[str, Counter] = defaultdict(Counter)
        for (sid, _), c in final.items():
            if c.reason:
                reason_per_staff[sid][c.reason] += 1

        escs = [e for e in s.scalars(select(db.Escalation).where(db.Escalation.day >= start,
                                                                  db.Escalation.day <= end)) if e.staff_id in ids]
        repeat = []
        for sid in set(late_per_staff) | set(calls_per_staff):
            lt, cl = late_per_staff[sid], calls_per_staff[sid]
            if lt >= 3 or cl >= 2:
                st = by_id[sid]
                top = reason_per_staff[sid].most_common(1)
                repeat.append({"staff_id": sid, "name": st.name, "branch": st.branch.city, "late_days": lt,
                               "calls": cl, "top_reason": REASON_LABELS.get(top[0][0], top[0][0]) if top else "-",
                               "pattern": st.pattern})
        repeat.sort(key=lambda r: (-r["late_days"], -r["calls"], r["staff_id"]))

        staff_days = sum(v[0] for v in days.values())
        late_total = sum(v[1] for v in days.values())
        reached = sum(1 for c in final.values() if c.status in ("done", "wrong_person"))
        out = {
            "start": start.isoformat(), "end": end.isoformat(),
            "kpis": {
                "staff": len(staff), "staff_days": staff_days, "late_days": late_total,
                "late_rate": round(100 * late_total / staff_days, 1) if staff_days else 0.0,
                "calls": len(final), "reached_rate": round(100 * reached / len(final), 1) if final else 0.0,
                "escalations": len(escs), "open_escalations": sum(e.status == "open" for e in escs),
            },
            "by_branch": [{"branch": b, "staff_days": v[0], "late_days": v[1],
                           "late_rate": round(100 * v[1] / v[0], 1) if v[0] else 0.0}
                          for b, v in sorted(branches.items())],
            "trend": [{"day": d.isoformat(), "late_rate": round(100 * v[1] / v[0], 1) if v[0] else 0.0,
                       "late_days": v[1]} for d, v in sorted(days.items())],
            "reasons": [{"reason": r, "label": REASON_LABELS.get(r, r), "count": n} for r, n in reasons.most_common()],
            "escalations_by_rule": dict(Counter(e.title for e in escs)),
            "repeat_cases": repeat[:15],
        }
        if include_calls:
            out["calls"] = [{"staff_id": c.staff_id, "name": c.staff.name, "branch": c.staff.branch.city,
                             "status": c.status, "reason": REASON_LABELS.get(c.reason or "", c.reason or "-"),
                             "expected_checkin": c.expected_checkin or "-", "summary": c.summary_en or "",
                             "language": c.language, "escalated": c.escalated}
                            for c in sorted(final.values(), key=lambda c: (c.staff.branch.city, c.staff_id))]
            out["escalation_list"] = [{"title": e.title, "name": e.staff.name, "severity": e.severity,
                                       "levels": "+".join(e.levels), "status": e.status}
                                      for e in sorted(escs, key=lambda e: e.id)]
        return out


def last_week(day: date) -> tuple[date, date]:
    start = day - timedelta(days=day.weekday() + 7)
    return start, start + timedelta(days=6)


def last_month(day: date) -> tuple[date, date]:
    end = day.replace(day=1) - timedelta(days=1)
    return end.replace(day=1), end
