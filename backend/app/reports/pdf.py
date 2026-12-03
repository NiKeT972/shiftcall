"""PDF summary (reportlab): KPIs, charts (late rate by branch, reasons, trend) and tables."""
from __future__ import annotations

from pathlib import Path

from reportlab.graphics.charts.barcharts import HorizontalBarChart, VerticalBarChart
from reportlab.graphics.charts.lineplots import LinePlot
from reportlab.graphics.shapes import Drawing, String
from reportlab.lib import colors
from reportlab.lib.pagesizes import A4
from reportlab.lib.styles import ParagraphStyle, getSampleStyleSheet
from reportlab.lib.units import mm
from reportlab.platypus import Paragraph, SimpleDocTemplate, Spacer, Table, TableStyle

NAVY = colors.HexColor("#0b2545")
BLUE = colors.HexColor("#13315c")
ACCENT = colors.HexColor("#3e7cb1")
GRID = colors.HexColor("#d0d5dd")
STRIPE = colors.HexColor("#f5f7fa")


def _table(headers, rows, widths):
    t = Table([headers] + rows, colWidths=widths, repeatRows=1)
    t.setStyle(TableStyle([
        ("BACKGROUND", (0, 0), (-1, 0), BLUE), ("TEXTCOLOR", (0, 0), (-1, 0), colors.white),
        ("FONTNAME", (0, 0), (-1, 0), "Helvetica-Bold"), ("FONTSIZE", (0, 0), (-1, -1), 8),
        ("ROWBACKGROUNDS", (0, 1), (-1, -1), [colors.white, STRIPE]), ("GRID", (0, 0), (-1, -1), 0.25, GRID),
        ("VALIGN", (0, 0), (-1, -1), "TOP"),
    ]))
    return t


def _bar_by_branch(rows) -> Drawing:
    d = Drawing(170 * mm, 62 * mm)
    d.add(String(0, 58 * mm, "Late rate by branch (%)", fontName="Helvetica-Bold", fontSize=9, fillColor=NAVY))
    ch = VerticalBarChart()
    ch.x, ch.y, ch.width, ch.height = 12 * mm, 14 * mm, 155 * mm, 40 * mm
    ch.data = [[r["late_rate"] for r in rows] or [0]]
    ch.categoryAxis.categoryNames = [r["branch"][:10] for r in rows] or [""]
    ch.categoryAxis.labels.fontSize, ch.categoryAxis.labels.angle = 6.5, 30
    ch.categoryAxis.labels.boxAnchor = "ne"
    ch.valueAxis.valueMin, ch.valueAxis.labels.fontSize = 0, 7
    ch.bars[0].fillColor = ACCENT
    d.add(ch)
    return d


def _bar_reasons(rows) -> Drawing:
    d = Drawing(170 * mm, 55 * mm)
    d.add(String(0, 51 * mm, "Top reasons (calls)", fontName="Helvetica-Bold", fontSize=9, fillColor=NAVY))
    ch = HorizontalBarChart()
    ch.x, ch.y, ch.width, ch.height = 38 * mm, 4 * mm, 125 * mm, 43 * mm
    rows = list(reversed(rows[:8]))
    ch.data = [[r["count"] for r in rows] or [0]]
    ch.categoryAxis.categoryNames = [r["label"] for r in rows] or [""]
    ch.categoryAxis.labels.fontSize = 7
    ch.valueAxis.valueMin, ch.valueAxis.labels.fontSize = 0, 7
    ch.bars[0].fillColor = NAVY
    d.add(ch)
    return d


def _trend(rows) -> Drawing:
    d = Drawing(170 * mm, 50 * mm)
    d.add(String(0, 46 * mm, "Daily late rate (%)", fontName="Helvetica-Bold", fontSize=9, fillColor=NAVY))
    lp = LinePlot()
    lp.x, lp.y, lp.width, lp.height = 12 * mm, 8 * mm, 155 * mm, 34 * mm
    lp.data = [[(i, r["late_rate"]) for i, r in enumerate(rows)]]
    lp.lines[0].strokeColor, lp.lines[0].strokeWidth = ACCENT, 1.5
    lp.xValueAxis.visible = False
    lp.yValueAxis.valueMin, lp.yValueAxis.labels.fontSize = 0, 7
    d.add(lp)
    return d


def build_pdf(report: dict, path: Path) -> Path:
    m = report["metrics"]
    ss = getSampleStyleSheet()
    h1 = ParagraphStyle("h1", parent=ss["Title"], textColor=NAVY, fontSize=16, alignment=0, spaceAfter=2)
    sub = ParagraphStyle("sub", parent=ss["Normal"], textColor=colors.HexColor("#475467"), fontSize=9)
    h2 = ParagraphStyle("h2", parent=ss["Heading3"], textColor=NAVY, spaceBefore=8, spaceAfter=4)
    doc = SimpleDocTemplate(str(path), pagesize=A4, leftMargin=18 * mm, rightMargin=18 * mm, topMargin=15 * mm,
                            bottomMargin=15 * mm, title=report["title"])
    k = m["kpis"]
    kp = [["Staff", "Staff-days", "Late rate", "Calls", "Reached", "Escalations"],
          [k["staff"], k["staff_days"], f"{k['late_rate']}%", k["calls"], f"{k['reached_rate']}%",
           f"{k['escalations']} ({k['open_escalations']} open)"]]
    kt = Table(kp, colWidths=[29 * mm] * 6)
    kt.setStyle(TableStyle([("BACKGROUND", (0, 0), (-1, 0), NAVY), ("TEXTCOLOR", (0, 0), (-1, 0), colors.white),
                            ("FONTSIZE", (0, 0), (-1, 0), 8), ("FONTSIZE", (0, 1), (-1, 1), 12),
                            ("FONTNAME", (0, 1), (-1, 1), "Helvetica-Bold"), ("ALIGN", (0, 0), (-1, -1), "CENTER"),
                            ("BOX", (0, 0), (-1, -1), 0.5, GRID), ("INNERGRID", (0, 0), (-1, -1), 0.25, GRID)]))
    story = [Paragraph(report["title"], h1),
             Paragraph(f"{report['scope_label']} · {m['start']} to {m['end']} · synthetic demo data", sub),
             Spacer(1, 6 * mm), kt, Spacer(1, 4 * mm)]
    if len(m["by_branch"]) > 1:
        story.append(_bar_by_branch(m["by_branch"]))
    if m["reasons"]:
        story.append(_bar_reasons(m["reasons"]))
    if len(m["trend"]) > 1:
        story.append(_trend(m["trend"]))
    if m["repeat_cases"]:
        story += [Paragraph("Repeat cases", h2), _table(
            ["ID", "Name", "Branch", "Late days", "Calls", "Top reason"],
            [[r["staff_id"], r["name"], r["branch"], r["late_days"], r["calls"], r["top_reason"]]
             for r in m["repeat_cases"]], [16 * mm, 40 * mm, 32 * mm, 18 * mm, 14 * mm, 54 * mm])]
    if m.get("calls"):
        cell = ParagraphStyle("cell", parent=ss["Normal"], fontSize=7.5, leading=9)
        story += [Paragraph("Today's calls", h2), _table(
            ["Name", "Status", "Reason", "Expected", "Summary"],
            [[c["name"], c["status"], c["reason"], c["expected_checkin"], Paragraph(c["summary"], cell)]
             for c in m["calls"]], [34 * mm, 18 * mm, 30 * mm, 16 * mm, 76 * mm])]
    if m.get("escalation_list"):
        story += [Paragraph("Escalations", h2), _table(
            ["Issue", "Staff", "Severity", "To", "Status"],
            [[e["title"], e["name"], e["severity"], e["levels"], e["status"]] for e in m["escalation_list"]],
            [56 * mm, 40 * mm, 20 * mm, 24 * mm, 20 * mm])]
    doc.build(story)
    return path
