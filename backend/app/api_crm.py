"""Read-only CRM endpoints: health, configuration summary, branches and staff."""
from __future__ import annotations

from fastapi import APIRouter, HTTPException, Response
from sqlalchemy import func, select

from . import db
from .config import settings
from .crm.generate import LANG_NAMES
from .timeutil import now_ist

router = APIRouter(prefix="/api")


@router.get("/health")
def health():
    return {"ok": True, "now_ist": now_ist().isoformat(timespec="seconds")}


@router.get("/config")
def config():
    """What is switched on, so the UI can say what is real and what is simulated."""
    return {
        "company": settings.company_name,
        "timezone": settings.timezone,
        "now_ist": now_ist().isoformat(timespec="seconds"),
        "roster_time": settings.roster_time.strftime("%H:%M"),
        "call_mode": settings.call_mode,
        "llm": settings.llm_backend,
        "llm_model": settings.groq_model if settings.llm_backend == "groq" else "rule-based extractor",
        "stt": settings.stt_engine if settings.stt_available else "none",
        "tts": settings.tts_engine,
        "mail_mode": settings.mail_mode,
        "twilio": settings.twilio_configured,
        "scheduler": settings.enable_scheduler,
        "languages": LANG_NAMES,
    }


@router.get("/branches")
def branches():
    with db.session_scope() as s:
        rows = s.execute(select(db.Branch, func.count(db.Staff.id)).join(db.Staff, db.Staff.branch_id == db.Branch.id)
                         .group_by(db.Branch.id).order_by(db.Branch.id)).all()
        bms = {m.branch_id: m for m in s.scalars(select(db.Manager).where(db.Manager.role == "BM"))}
        return [{"id": b.id, "code": b.code, "city": b.city, "state": b.state, "zone": b.zone.name, "staff": n,
                 "bm": bms[b.id].name if b.id in bms else None} for b, n in rows]


def staff_row(st: db.Staff) -> dict:
    return {"id": st.id, "name": st.name, "role": st.role, "language": st.language, "phone": st.phone,
            "branch": st.branch.city, "branch_code": st.branch.code, "bm": st.bm.name, "zm": st.zm.name,
            "hr": st.hr.name, "pattern": st.pattern}


@router.get("/staff")
def staff(branch: str | None = None, language: str | None = None):
    with db.session_scope() as s:
        q = select(db.Staff).join(db.Branch).order_by(db.Staff.id)
        if branch:
            q = q.where(db.Branch.code == branch)
        if language:
            q = q.where(db.Staff.language == language)
        return [staff_row(st) for st in s.scalars(q)]


@router.get("/staff/{staff_id}")
def staff_one(staff_id: str):
    with db.session_scope() as s:
        st = s.get(db.Staff, staff_id)
        if not st:
            raise HTTPException(404, "No such staff member")
        return {**staff_row(st), "persona": st.persona}


@router.get("/roster/today")
def roster_today(force_all: bool = False):
    """Preview of the roster agent's decision right now (does not call anyone)."""
    from .agents.roster import build_roster, default_as_of
    from .timeutil import today_ist

    day = today_ist()
    with db.session_scope() as s:
        return build_roster(s, day, default_as_of(day), force_all=force_all).summary()


@router.get("/tts")
async def tts_preview(text: str, lang: str = "en"):
    """Speak a line (used by the About page to check that text-to-speech works)."""
    from .voice.tts import get_tts
    audio = await get_tts().synthesize(text[:300], lang)
    if not audio:
        raise HTTPException(503, "Text-to-speech is not available (offline or TTS_ENGINE=none)")
    return Response(content=audio[0], media_type=audio[1])
