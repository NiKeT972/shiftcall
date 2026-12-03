"""Alerts right after a run: one e-mail per manager listing the escalations they need to act on."""
from __future__ import annotations

from collections import defaultdict
from html import escape

from .. import db
from ..timeutil import now_ist
from .mailer import send_email
from .templates import badge, page, table


async def send_run_alerts(run_id: str, escalations: list[dict]) -> dict:
    if not escalations:
        return {"emails": 0, "recipients": 0}
    per_manager: dict[int, list[tuple[str, dict]]] = defaultdict(list)
    managers: dict[int, tuple[str, str, str]] = {}
    with db.session_scope() as s:
        for e in escalations:
            st = s.get(db.Staff, e["staff_id"])
            for level in e["levels"]:
                m = {"BM": st.bm, "ZM": st.zm, "HR": st.hr}[level]
                managers[m.id] = (m.name, m.email, m.role)
                per_manager[m.id].append((level, e))
    sent = 0
    for mid, items in per_manager.items():
        name, email, role = managers[mid]
        rows = [[badge(e["severity"]), escape(e["title"]), escape(e["name"]), escape(e["branch"]),
                 escape(e["detail"].split(" · ", 1)[-1])] for _, e in
                sorted(items, key=lambda x: {"high": 0, "medium": 1, "low": 2}.get(x[1]["severity"], 3))]
        high = sum(e["severity"] == "high" for _, e in items)
        intro = (f"Dear {escape(name.split()[0])},<br><br>Today's 11:00 attendance check found "
                 f"<b>{len(items)}</b> item(s) that need your attention"
                 + (f", including <b>{high} high-priority</b>" if high else "") + ". Details are below; "
                 "you can close each one on the Escalations page once handled.")
        html = page(f"Attendance alerts · {now_ist().strftime('%d %b %Y')}", intro,
                    table(["Priority", "Issue", "Staff", "Branch", "Details"], rows))
        text = "\n".join(f"- [{e['severity']}] {e['title']}: {e['name']} ({e['branch']}) - {e['detail']}"
                         for _, e in items)
        await send_email("alert", email, name, f"[ShiftCall] {len(items)} attendance alert(s) for {role} "
                         f"{name}", html, text, period=run_id)
        sent += 1
    return {"emails": sent, "recipients": len(per_manager)}
