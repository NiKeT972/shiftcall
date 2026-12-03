"""LangGraph SQLite checkpointer, one connection per event loop.

Every call is its own checkpointed thread (thread_id = call id) and every roster run is one too
(thread_id = run id), so an interrupted run or call can be inspected afterwards with
`graph.aget_state(...)`. aiosqlite connections belong to the loop that opened them, so tests
(which use a new loop per test) get a fresh connection automatically.
"""
from __future__ import annotations

import asyncio

import aiosqlite
from langgraph.checkpoint.sqlite.aio import AsyncSqliteSaver

from ..config import settings

_SAVERS: dict[int, AsyncSqliteSaver] = {}


async def get_checkpointer() -> AsyncSqliteSaver:
    loop_id = id(asyncio.get_running_loop())
    saver = _SAVERS.get(loop_id)
    if saver is None:
        conn = await aiosqlite.connect(settings.resolved_checkpoint_db)
        await conn.execute("PRAGMA journal_mode=WAL")
        saver = AsyncSqliteSaver(conn)
        await saver.setup()
        _SAVERS[loop_id] = saver
    return saver


async def close_checkpointer() -> None:
    saver = _SAVERS.pop(id(asyncio.get_running_loop()), None)
    if saver is not None:
        await saver.conn.close()
        # compiled graphs hold the closed saver: drop them so the next loop compiles fresh ones
        from . import call_graph, run_graph
        call_graph._COMPILED.pop(id(saver), None)
        run_graph._COMPILED.pop(id(saver), None)
