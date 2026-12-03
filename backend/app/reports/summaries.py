"""Reporting agent: daily (each BM, their branch), weekly (each ZM, their zone) and monthly (each HR
partner, the zones they cover) summaries as Excel + PDF + e-mail."""
from __future__ import annotations

import asyncio
import re
from datetime import date
from html import escape
from pathlib import Path
from typing import Optional

from sqlalchemy import select

from .. import db
from ..mail.mailer import reports_dir, send_email
from ..mail.templates import kpis, page, table
from ..timeutil import today_ist
from .excel import build_xlsx
from .metrics import last_month, last_week, period_metrics
from .pdf import build_pdf


def _slug(s: str) -> str:
    return re.sub(r"[^a-z0-9]+", "-", s.lower()).strip("-")


def build_report(kind: str, manager_id: int, day: Optional[date] = None) -> dict:
    """Compute metrics for one manager's scope and write the .xlsx and .pdf. Returns the report dict."""
    day = day or today_ist()
    with db.session_scope() as s:
        m = s.get(db.Manager, manager_id)
        if kind == "daily":
            start = end = day
            scope = {"branch_id": m.branch_id}
            label = f"{s.get(db.Branch, m.branch_id).city} branch"
        elif kind == "weekly":
            start, end = last_week(day)
            scope = {"zone_id": m.zone_id}
            label = f"{s.get(db.Zone, m.zone_id).name} zone"
        elif kind == "monthly":
            start, end = last_month(day)
            scope = {"hr_id": m.id}
            label = "Zones covered by " + m.name
        else:
            raise ValueError(f"unknown report kind {kind!r}")
        who = {"name": m.name, "email": m.email, "role": m.role, "code": m.code}
    metrics = period_metrics(start, end, include_calls=(kind == "daily"), **scope)
    title = {"daily": "Daily attendance summary", "weekly": "Weekly attendance summary",
             "monthly": "Monthly attendance summary"}[kind]
    report = {"kind": kind, "title": title, "scope_label": label, "metrics": metrics, "manager": who,
              "period": f"{start.isoformat()}_{end.isoformat()}" if start != end else start.isoformat()}
    base = reports_dir() / f"{kind}_{_slug(who['code'])}_{report['period']}"
    report["files"] = [build_xlsx(report, base.with_suffix(".xlsx")).name,
                       build_pdf(report, base.with_suffix(".pdf")).name]
    return report


def _email_html(report: dict) -> str:
    m, k = report["metrics"], report["metrics"]["kpis"]
    body = kpis([("Late rate", f"{k['late_rate']}%"), ("Calls", str(k["calls"])),
                 ("Reached", f"{k['reached_rate']}%"), ("Escalations", str(k["escalations"]))])
    if m["by_branch"] and report["kind"] != "daily":
        body += "<h3 style='color:#0b2545;font-size:14px'>Late rate by branch</h3>" + table(
            ["Branch", "Staff-days", "Late days", "Late rate"],
            [[escape(b["branch"]), b["staff_days"], b["late_days"], f"{b['late_rate']}%"] for b in m["by_branch"]])
    if m["reasons"]:
        body += "<h3 style='color:#0b2545;font-size:14px'>Top reasons</h3>" + table(
            ["Reason", "Calls"], [[escape(r["label"]), r["count"]] for r in m["reasons"][:6]])
    if m.get("calls"):
        body += "<h3 style='color:#0b2545;font-size:14px'>Today's calls</h3>" + table(
            ["Name", "Status", "Reason", "Expected"],
            [[escape(c["name"]), c["status"], escape(c["reason"]), c["expected_checkin"]] for c in m["calls"]])
    if m["repeat_cases"]:
        body += "<h3 style='color:#0b2545;font-size:14px'>Repeat cases</h3>" + table(
            ["Name", "Branch", "Late days", "Calls", "Top reason"],
            [[escape(r["name"]), escape(r["branch"]), r["late_days"], r["calls"], escape(r["top_reason"])]
             for r in m["repeat_cases"][:8]])
    intro = (f"Dear {escape(report['manager']['name'].split()[0])},<br><br>Here is the "
             f"{report['kind']} attendance summary for <b>{escape(report['scope_label'])}</b> "
             f"({m['start']}{' to ' + m['end'] if m['end'] != m['start'] else ''}). "
             "The Excel and PDF versions are attached.")
    return page(f"{report['title']} · {report['scope_label']}", intro, body)


async def send_summaries(kind: str, day: Optional[date] = None) -> dict:
    """Build and e-mail the summary for every manager of the right role. Returns counts."""
    role = {"daily": "BM", "weekly": "ZM", "monthly": "HR"}[kind]
    with db.session_scope() as s:
        mids = list(s.scalars(select(db.Manager.id).where(db.Manager.role == role).order_by(db.Manager.id)))
    sent = []
    for mid in mids:
        report = await asyncio.to_thread(build_report, kind, mid, day)
        files = [reports_dir() / f for f in report["files"]]
        r = await send_email(kind, report["manager"]["email"], report["manager"]["name"],
                             f"[ShiftCall] {report['title']} · {report['scope_label']} · {report['period']}",
                             _email_html(report), attachments=files, period=report["period"])
        sent.append(r["status"])
    return {"kind": kind, "emails": len(sent), "statuses": sent}


def list_report_files() -> list[dict]:
    out = []
    for p in sorted(reports_dir().glob("*.*"), key=lambda p: p.stat().st_mtime, reverse=True):
        kind = p.name.split("_", 1)[0]
        out.append({"name": p.name, "kind": kind, "size_kb": round(p.stat().st_size / 1024, 1),
                    "type": p.suffix.lstrip(".")})
    return out


def report_path(name: str) -> Optional[Path]:
    p = (reports_dir() / name).resolve()
    if p.parent != reports_dir().resolve() or not p.exists():
        return None
    return p
