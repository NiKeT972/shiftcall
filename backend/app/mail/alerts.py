"""Manager alerts after a run (filled in in phase 5)."""
from __future__ import annotations


async def send_run_alerts(run_id: str, escalations: list[dict]) -> dict:
    return {"emails": 0, "recipients": 0}
