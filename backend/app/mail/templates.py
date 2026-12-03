"""HTML e-mail layout: formal, dark blue and white, works in Gmail/Outlook (inline styles, tables)."""
from __future__ import annotations

from html import escape

from ..config import settings

NAVY = "#0b2545"
BLUE = "#13315c"
LIGHT = "#eef2f7"
SEV = {"high": "#b42318", "medium": "#b54708", "low": "#475467"}


def page(title: str, intro: str, body_html: str, footer: str = "") -> str:
    return f"""<!doctype html><html><body style="margin:0;background:{LIGHT};font-family:Segoe UI,Arial,sans-serif;color:#1d2939">
<table width="100%" cellpadding="0" cellspacing="0" style="background:{LIGHT};padding:24px 0"><tr><td align="center">
<table width="680" cellpadding="0" cellspacing="0" style="background:#fff;border:1px solid #d0d5dd">
<tr><td style="background:{NAVY};color:#fff;padding:18px 24px">
  <div style="font-size:12px;letter-spacing:1px;opacity:.8">{escape(settings.company_name.upper())} · SHIFTCALL</div>
  <div style="font-size:20px;font-weight:600;margin-top:4px">{escape(title)}</div></td></tr>
<tr><td style="padding:20px 24px;font-size:14px;line-height:1.5">{intro}</td></tr>
<tr><td style="padding:0 24px 20px">{body_html}</td></tr>
<tr><td style="padding:14px 24px;background:{LIGHT};font-size:11px;color:#667085">
  {footer or "Automated message from ShiftCall. All people and data are fictional (demo)."}</td></tr>
</table></td></tr></table></body></html>"""


def table(headers: list[str], rows: list[list], widths: list[str] | None = None) -> str:
    th = "".join(f'<th align="left" style="background:{BLUE};color:#fff;padding:7px 8px;font-size:12px;'
                 f'font-weight:600{";width:" + widths[i] if widths else ""}">{escape(h)}</th>'
                 for i, h in enumerate(headers))
    trs = []
    for i, r in enumerate(rows):
        bg = "#fff" if i % 2 == 0 else "#f8fafc"
        tds = "".join(f'<td style="padding:6px 8px;font-size:12.5px;border-bottom:1px solid #eaecf0">{c}</td>'
                      for c in r)
        trs.append(f'<tr style="background:{bg}">{tds}</tr>')
    if not rows:
        trs.append(f'<tr><td colspan="{len(headers)}" style="padding:10px;font-size:12.5px;color:#667085">'
                   f'Nothing to report.</td></tr>')
    return f'<table width="100%" cellpadding="0" cellspacing="0" style="border-collapse:collapse">' \
           f'<tr>{th}</tr>{"".join(trs)}</table>'


def kpis(items: list[tuple[str, str]]) -> str:
    cells = "".join(f'<td align="center" style="padding:10px;border:1px solid #eaecf0">'
                    f'<div style="font-size:20px;font-weight:700;color:{NAVY}">{escape(v)}</div>'
                    f'<div style="font-size:11px;color:#667085">{escape(k)}</div></td>' for k, v in items)
    return f'<table width="100%" cellpadding="0" cellspacing="0" style="border-collapse:collapse;' \
           f'margin-bottom:16px"><tr>{cells}</tr></table>'


def badge(sev: str) -> str:
    return (f'<span style="background:{SEV.get(sev, "#475467")};color:#fff;border-radius:3px;padding:1px 6px;'
            f'font-size:11px">{escape(sev.upper())}</span>')
