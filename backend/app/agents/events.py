"""Run progress events: stored in the database (so the live view can replay after a refresh) and
fanned out to any connected Server-Sent-Event listeners."""
from __future__ import annotations

import asyncio
import time
from collections import defaultdict

from sqlalchemy import select

from .. import db


class EventBus:
    def __init__(self) -> None:
        self._subs: dict[str, set[asyncio.Queue]] = defaultdict(set)
        self._seq: dict[str, int] = {}

    def _next_seq(self, run_id: str) -> int:
        if run_id not in self._seq:
            with db.session_scope() as s:
                last = s.scalars(select(db.RunEvent.seq).where(db.RunEvent.run_id == run_id)
                                 .order_by(db.RunEvent.seq.desc()).limit(1)).first()
            self._seq[run_id] = -1 if last is None else last
        self._seq[run_id] += 1
        return self._seq[run_id]

    def publish(self, run_id: str, event: dict) -> dict:
        ev = {**event, "seq": self._next_seq(run_id), "ts": round(time.time(), 3)}
        with db.session_scope() as s:
            s.add(db.RunEvent(run_id=run_id, seq=ev["seq"], payload=ev))
        for q in list(self._subs[run_id]):
            q.put_nowait(ev)
        return ev

    def history(self, run_id: str, since: int = 0) -> list[dict]:
        with db.session_scope() as s:
            return [e.payload for e in s.scalars(select(db.RunEvent).where(
                db.RunEvent.run_id == run_id, db.RunEvent.seq >= since).order_by(db.RunEvent.seq))]

    def subscribe(self, run_id: str) -> asyncio.Queue:
        q: asyncio.Queue = asyncio.Queue()
        self._subs[run_id].add(q)
        return q

    def unsubscribe(self, run_id: str, q: asyncio.Queue) -> None:
        self._subs[run_id].discard(q)


BUS = EventBus()
