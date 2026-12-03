"""ShiftCall API (FastAPI). Routers are added phase by phase; see CLAUDE.md for the plan."""
from __future__ import annotations

import logging
from contextlib import asynccontextmanager

from fastapi import FastAPI
from fastapi.middleware.cors import CORSMiddleware

from . import api_crm, api_ops, api_runs, jobs
from .mail.mailer import start_local_smtp, stop_local_smtp
from .voice import simulator, twilio_calls
from .agents.checkpoint import close_checkpointer, get_checkpointer
from .config import settings
from .crm.seed import ensure_attendance, seed_database
from .scheduler import build_scheduler, describe

logging.basicConfig(level=logging.INFO, format="%(asctime)s %(levelname)s %(name)s: %(message)s")
log = logging.getLogger("shiftcall")


@asynccontextmanager
async def lifespan(app: FastAPI):
    info = seed_database(force=settings.reseed_on_start)
    added = ensure_attendance()
    log.info("CRM ready: %s (+%d attendance rows)", info, added)
    sch = None
    if settings.enable_scheduler:
        sch = build_scheduler(**jobs.JOBS)
        sch.start()
        log.info("Scheduler on: %s", describe(sch))
    app.state.scheduler = sch
    await get_checkpointer()
    start_local_smtp()
    yield
    stop_local_smtp()
    if sch:
        sch.shutdown(wait=False)
    await close_checkpointer()


app = FastAPI(title="ShiftCall", version="0.1.0", lifespan=lifespan)
app.add_middleware(CORSMiddleware, allow_origins=settings.cors_list, allow_methods=["*"], allow_headers=["*"])
app.include_router(api_crm.router)
app.include_router(api_runs.router)
app.include_router(api_ops.router)
app.include_router(simulator.router)
app.include_router(twilio_calls.router)


# ----------------------------------------------------------------------------- built React UI
# `npm run build` writes frontend/dist; when it exists the API serves it, so one process runs everything.
def _mount_frontend() -> None:
    from fastapi import HTTPException
    from fastapi.responses import FileResponse
    from fastapi.staticfiles import StaticFiles

    dist = settings.frontend_dist
    if not (dist / "index.html").exists():
        log.info("No built UI at %s (run `npm run build` in frontend/ or use the Vite dev server)", dist)
        return
    if (dist / "assets").is_dir():
        app.mount("/assets", StaticFiles(directory=dist / "assets"), name="assets")

    @app.get("/{path:path}", include_in_schema=False)
    def spa(path: str):
        if path.startswith(("api/", "ws/")):
            raise HTTPException(404)
        f = (dist / path).resolve()
        if path and f.is_file() and f.is_relative_to(dist.resolve()):
            return FileResponse(f)
        return FileResponse(dist / "index.html")


_mount_frontend()
