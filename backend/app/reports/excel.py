"""Excel summary (openpyxl): KPIs, late rate by branch (chart), reasons (chart), trend (chart),
repeat cases and, for daily reports, today's calls."""
from __future__ import annotations

from pathlib import Path

from openpyxl import Workbook
from openpyxl.chart import BarChart, LineChart, Reference
from openpyxl.styles import Alignment, Font, PatternFill
from openpyxl.utils import get_column_letter

NAVY = "0B2545"
HEAD = Font(bold=True, color="FFFFFF")
FILL = PatternFill("solid", fgColor=NAVY)


def _sheet(wb, title: str, headers: list[str], rows: list[list], widths: list[int] | None = None):
    ws = wb.create_sheet(title)
    ws.append(headers)
    for c in ws[1]:
        c.font, c.fill, c.alignment = HEAD, FILL, Alignment(vertical="center")
    for r in rows:
        ws.append(r)
    for i, w in enumerate(widths or [18] * len(headers), 1):
        ws.column_dimensions[get_column_letter(i)].width = w
    ws.freeze_panes = "A2"
    return ws


def build_xlsx(report: dict, path: Path) -> Path:
    m = report["metrics"]
    wb = Workbook()
    ws = wb.active
    ws.title = "Summary"
    ws["A1"] = report["title"]
    ws["A1"].font = Font(bold=True, size=14, color=NAVY)
    ws["A2"] = f"{report['scope_label']} · {m['start']} to {m['end']}"
    ws["A3"] = "Synthetic demo data (fictional company and people)."
    ws["A3"].font = Font(italic=True, color="667085")
    labels = {"staff": "Staff in scope", "staff_days": "Working staff-days", "late_days": "Late / unmarked days",
              "late_rate": "Late rate (%)", "calls": "Calls made", "reached_rate": "Reached (%)",
              "escalations": "Escalations", "open_escalations": "Open escalations"}
    for i, (k, label) in enumerate(labels.items(), start=5):
        ws.cell(i, 1, label).font = Font(bold=True)
        ws.cell(i, 2, m["kpis"][k])
    ws.column_dimensions["A"].width = 26
    ws.column_dimensions["B"].width = 14

    b = _sheet(wb, "By branch", ["Branch", "Staff-days", "Late days", "Late rate (%)"],
               [[r["branch"], r["staff_days"], r["late_days"], r["late_rate"]] for r in m["by_branch"]])
    if m["by_branch"]:
        ch = BarChart()
        ch.title, ch.y_axis.title, ch.height, ch.width = "Late rate by branch (%)", "%", 8, 18
        ch.add_data(Reference(b, min_col=4, min_row=1, max_row=len(m["by_branch"]) + 1), titles_from_data=True)
        ch.set_categories(Reference(b, min_col=1, min_row=2, max_row=len(m["by_branch"]) + 1))
        b.add_chart(ch, "F2")

    r = _sheet(wb, "Reasons", ["Reason", "Calls"], [[x["label"], x["count"]] for x in m["reasons"]], [26, 10])
    if m["reasons"]:
        ch = BarChart()
        ch.type, ch.title, ch.height, ch.width = "bar", "Top reasons", 8, 16
        ch.add_data(Reference(r, min_col=2, min_row=1, max_row=len(m["reasons"]) + 1), titles_from_data=True)
        ch.set_categories(Reference(r, min_col=1, min_row=2, max_row=len(m["reasons"]) + 1))
        r.add_chart(ch, "D2")

    t = _sheet(wb, "Trend", ["Day", "Late rate (%)", "Late days"],
               [[x["day"], x["late_rate"], x["late_days"]] for x in m["trend"]], [12, 14, 10])
    if len(m["trend"]) > 1:
        ch = LineChart()
        ch.title, ch.height, ch.width = "Daily late rate (%)", 8, 18
        ch.add_data(Reference(t, min_col=2, min_row=1, max_row=len(m["trend"]) + 1), titles_from_data=True)
        ch.set_categories(Reference(t, min_col=1, min_row=2, max_row=len(m["trend"]) + 1))
        t.add_chart(ch, "E2")

    _sheet(wb, "Repeat cases", ["Staff ID", "Name", "Branch", "Late days", "Calls", "Top reason"],
           [[x["staff_id"], x["name"], x["branch"], x["late_days"], x["calls"], x["top_reason"]]
            for x in m["repeat_cases"]], [10, 22, 18, 10, 8, 22])
    if "calls" in m:
        _sheet(wb, "Calls", ["Staff ID", "Name", "Branch", "Status", "Reason", "Expected", "Summary", "Escalated"],
               [[c["staff_id"], c["name"], c["branch"], c["status"], c["reason"], c["expected_checkin"],
                 c["summary"], "yes" if c["escalated"] else ""] for c in m["calls"]],
               [10, 22, 16, 12, 22, 10, 60, 10])
    wb.save(path)
    return path
