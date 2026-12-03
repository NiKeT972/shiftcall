"""Escalation rules, manager alerts, summaries (Excel + PDF) and the Outbox."""
from datetime import date, datetime
from uuid import uuid4

from openpyxl import load_workbook
from sqlalchemy import func, select

from app import db, runs
from app.agents.escalation import escalate_call, escalate_run, load_rules
from app.mail.mailer import reports_dir
from app.reports.summaries import build_report, send_summaries

from .conftest import NOW, TODAY


def _call(staff_id, status="done", reason=None, attempt=1, needs_help=False, confidence=0.85, run_id=None):
    cid = f"e-{uuid4().hex[:8]}"
    with db.session_scope() as s:
        s.add(db.Call(id=cid, run_id=run_id, staff_id=staff_id, call_date=TODAY, attempt=attempt, source="text",
                      status=status, reason=reason, needs_help=needs_help, confidence=confidence, language="en",
                      summary_en="test"))
    return cid


def _rules_hit(cid):
    return {e["rule_id"]: e for e in escalate_call(cid)}


def test_rules_file_is_valid():
    ids = {r["id"] for r in load_rules()}
    assert {"unreachable", "sick_or_emergency", "leave_not_applied", "late_week", "late_month"} <= ids


def test_sick_goes_to_bm_and_hr(clean_today):
    hit = _rules_hit(_call("FS020", reason="sick"))
    assert hit["sick_or_emergency"]["levels"] == ["BM", "HR"]


def test_leave_not_applied_goes_to_hr(clean_today):
    hit = _rules_hit(_call("FS021", reason="leave_not_applied"))
    assert list(hit) == ["leave_not_applied"] and hit["leave_not_applied"]["levels"] == ["HR"]


def test_unreachable_only_after_retry(clean_today):
    assert _rules_hit(_call("FS022", status="no_answer", reason="no_answer", attempt=1)) == {}
    hit = _rules_hit(_call("FS023", status="no_answer", reason="no_answer", attempt=2))
    assert hit["unreachable"]["levels"] == ["BM"]


def test_forgot_is_not_escalated(clean_today):
    assert _rules_hit(_call("FS024", reason="forgot_to_mark")) == {}


def test_history_rules_and_dedupe(clean_today):
    # Find someone with 5+ late days this month in the seeded history
    from app.agents.escalation import late_days
    with db.session_scope() as s:
        rid = "run-esc-test"
        if not s.get(db.Run, rid):
            s.add(db.Run(id=rid, run_date=TODAY, kind="manual", mode="text", started_at=NOW))
        worst = max((st.id for st in s.scalars(select(db.Staff))),
                    key=lambda sid: late_days(s, sid, date(2026, 3, 1), TODAY))
        n = late_days(s, worst, date(2026, 3, 1), TODAY)
    assert n >= 5
    _call(worst, reason="forgot_to_mark", run_id="run-esc-test")
    first = {e["rule_id"] for e in escalate_run("run-esc-test", TODAY)}
    again = escalate_run("run-esc-test", TODAY)
    assert "late_month" in first and again == []  # once per person per month


async def test_run_sends_alerts_to_managers(clean_today):
    with db.session_scope() as s:
        before = s.scalar(select(func.count()).select_from(db.Email).where(db.Email.kind == "alert"))
    rid = runs.start_run(kind="manual", mode="text")
    await runs.wait(rid)
    with db.session_scope() as s:
        stats = s.get(db.Run, rid).stats
        alerts = list(s.scalars(select(db.Email).where(db.Email.kind == "alert", db.Email.period == rid)))
        escs = list(s.scalars(select(db.Escalation).where(db.Escalation.run_id == rid)))
        after = s.scalar(select(func.count()).select_from(db.Email).where(db.Email.kind == "alert"))
    assert stats["escalations"] == len(escs) > 0
    assert len(alerts) == after - before > 0
    assert all(a.status == "captured" for a in alerts)
    assert all(a.to_addr.endswith("@aqualine.example") for a in alerts)


def test_daily_report_files():
    with db.session_scope() as s:
        bm = s.scalars(select(db.Manager).where(db.Manager.role == "BM")).first()
    rep = build_report("daily", bm.id, TODAY)
    xlsx, pdf = (reports_dir() / f for f in rep["files"])
    assert xlsx.exists() and pdf.exists() and pdf.read_bytes()[:4] == b"%PDF"
    wb = load_workbook(xlsx)
    assert {"Summary", "By branch", "Reasons", "Trend", "Repeat cases", "Calls"} <= set(wb.sheetnames)
    assert rep["metrics"]["kpis"]["staff"] == 15  # one branch only


def test_weekly_and_monthly_scopes():
    with db.session_scope() as s:
        zm = s.scalars(select(db.Manager).where(db.Manager.role == "ZM")).first()
        hr = s.scalars(select(db.Manager).where(db.Manager.role == "HR")).first()
    w = build_report("weekly", zm.id, TODAY)
    m = build_report("monthly", hr.id, TODAY)
    assert w["metrics"]["start"] == "2026-03-09" and w["metrics"]["end"] == "2026-03-15"
    assert m["metrics"]["start"] == "2026-02-01" and m["metrics"]["end"] == "2026-02-28"
    assert len(w["metrics"]["by_branch"]) == 3 and w["metrics"]["kpis"]["late_rate"] > 0
    assert m["metrics"]["kpis"]["staff"] == 90


async def test_send_summaries_emails_each_manager():
    out = await send_summaries("daily", TODAY)
    assert out["emails"] == 12 and set(out["statuses"]) == {"captured"}
    with db.session_scope() as s:
        mail = s.scalars(select(db.Email).where(db.Email.kind == "daily").order_by(db.Email.id.desc())).first()
        assert len(mail.attachments) == 2 and "Daily attendance summary" in mail.subject


async def test_smtp_mode_refuses_fictional_recipients(monkeypatch):
    from app.config import settings
    from app.mail.mailer import send_email
    monkeypatch.setattr(settings, "mail_mode", "smtp")
    monkeypatch.setattr(settings, "smtp_user", "me@example.com")
    monkeypatch.setattr(settings, "smtp_password", "x")
    monkeypatch.setattr(settings, "mail_redirect_to", "")
    r = await send_email("alert", "bm@aqualine.example", "BM", "s", "<p>x</p>")
    assert r["status"] == "failed" and "MAIL_REDIRECT_TO" in r["detail"]
