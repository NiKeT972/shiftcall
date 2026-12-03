"""Database models (SQLAlchemy 2.0) and session helpers.

SQLite by default; set DATABASE_URL to a Postgres URL to use Postgres instead.
Datetimes are stored as naive IST wall-clock values (see timeutil.naive_ist).

Idempotency lives in the schema: a roster call has a `dedupe_key` of staff:date:attempt with a
UNIQUE constraint, so the same person can never be called twice for the same day by two runs.
"""
from __future__ import annotations

from contextlib import contextmanager
from datetime import date, datetime
from typing import Iterator, Optional

from sqlalchemy import (JSON, Boolean, Date, DateTime, Float, ForeignKey, Integer, String, Text,
                        UniqueConstraint, create_engine, event)
from sqlalchemy.orm import DeclarativeBase, Mapped, Session, mapped_column, relationship, sessionmaker

from .config import settings


class Base(DeclarativeBase):
    pass


# ----------------------------------------------------------------------------- organisation
class Zone(Base):
    __tablename__ = "zones"
    id: Mapped[int] = mapped_column(primary_key=True)
    name: Mapped[str] = mapped_column(String(40), unique=True)


class Branch(Base):
    __tablename__ = "branches"
    id: Mapped[int] = mapped_column(primary_key=True)
    code: Mapped[str] = mapped_column(String(8), unique=True)
    city: Mapped[str] = mapped_column(String(40))
    state: Mapped[str] = mapped_column(String(40))
    zone_id: Mapped[int] = mapped_column(ForeignKey("zones.id"))
    zone: Mapped[Zone] = relationship()


class Manager(Base):
    """Branch Managers (BM), Zonal Managers (ZM) and HR partners (HR)."""
    __tablename__ = "managers"
    id: Mapped[int] = mapped_column(primary_key=True)
    code: Mapped[str] = mapped_column(String(12), unique=True)
    name: Mapped[str] = mapped_column(String(80))
    role: Mapped[str] = mapped_column(String(4))  # BM | ZM | HR
    email: Mapped[str] = mapped_column(String(120))
    phone: Mapped[str] = mapped_column(String(24))
    branch_id: Mapped[Optional[int]] = mapped_column(ForeignKey("branches.id"), nullable=True)
    zone_id: Mapped[Optional[int]] = mapped_column(ForeignKey("zones.id"), nullable=True)


class Staff(Base):
    __tablename__ = "staff"
    id: Mapped[str] = mapped_column(String(8), primary_key=True)  # e.g. FS001
    name: Mapped[str] = mapped_column(String(80))
    role: Mapped[str] = mapped_column(String(40))
    language: Mapped[str] = mapped_column(String(2))  # hi ta te ml mr en
    phone: Mapped[str] = mapped_column(String(24))
    email: Mapped[str] = mapped_column(String(120))
    branch_id: Mapped[int] = mapped_column(ForeignKey("branches.id"))
    bm_id: Mapped[int] = mapped_column(ForeignKey("managers.id"))
    zm_id: Mapped[int] = mapped_column(ForeignKey("managers.id"))
    hr_id: Mapped[int] = mapped_column(ForeignKey("managers.id"))
    weekly_off: Mapped[int] = mapped_column(Integer, default=6)  # 0=Mon .. 6=Sun
    pattern: Mapped[str] = mapped_column(String(20))  # punctual | late | forgetful | worsening | erratic
    persona: Mapped[dict] = mapped_column(JSON, default=dict)
    active: Mapped[bool] = mapped_column(Boolean, default=True)

    branch: Mapped[Branch] = relationship()
    bm: Mapped[Manager] = relationship(foreign_keys=[bm_id])
    zm: Mapped[Manager] = relationship(foreign_keys=[zm_id])
    hr: Mapped[Manager] = relationship(foreign_keys=[hr_id])


# ----------------------------------------------------------------------------- CRM data
class Attendance(Base):
    """One row per staff member per working day. checkin_at NULL = attendance not marked."""
    __tablename__ = "attendance"
    __table_args__ = (UniqueConstraint("staff_id", "day"),)
    id: Mapped[int] = mapped_column(primary_key=True)
    staff_id: Mapped[str] = mapped_column(ForeignKey("staff.id"), index=True)
    day: Mapped[date] = mapped_column(Date, index=True)
    checkin_at: Mapped[Optional[datetime]] = mapped_column(DateTime, nullable=True)


class Leave(Base):
    __tablename__ = "leaves"
    id: Mapped[int] = mapped_column(primary_key=True)
    staff_id: Mapped[str] = mapped_column(ForeignKey("staff.id"), index=True)
    start: Mapped[date] = mapped_column(Date)
    end: Mapped[date] = mapped_column(Date)
    kind: Mapped[str] = mapped_column(String(20))  # casual | sick | earned
    status: Mapped[str] = mapped_column(String(12), default="approved")  # approved | pending | rejected


class Holiday(Base):
    __tablename__ = "holidays"
    day: Mapped[date] = mapped_column(Date, primary_key=True)
    name: Mapped[str] = mapped_column(String(60))


# ----------------------------------------------------------------------------- runs and calls
class Run(Base):
    __tablename__ = "runs"
    id: Mapped[str] = mapped_column(String(40), primary_key=True)
    run_date: Mapped[date] = mapped_column(Date, index=True)
    kind: Mapped[str] = mapped_column(String(12))  # scheduled | manual | eval
    mode: Mapped[str] = mapped_column(String(10))  # text | twilio
    status: Mapped[str] = mapped_column(String(12), default="running")  # running | completed | error
    started_at: Mapped[datetime] = mapped_column(DateTime)
    finished_at: Mapped[Optional[datetime]] = mapped_column(DateTime, nullable=True)
    stats: Mapped[dict] = mapped_column(JSON, default=dict)
    error: Mapped[Optional[str]] = mapped_column(Text, nullable=True)


class RunEvent(Base):
    """Progress events, kept so the live view can replay a run after a refresh."""
    __tablename__ = "run_events"
    id: Mapped[int] = mapped_column(primary_key=True)
    run_id: Mapped[str] = mapped_column(ForeignKey("runs.id"), index=True)
    seq: Mapped[int] = mapped_column(Integer)
    payload: Mapped[dict] = mapped_column(JSON)


class Call(Base):
    __tablename__ = "calls"
    id: Mapped[str] = mapped_column(String(40), primary_key=True)
    run_id: Mapped[Optional[str]] = mapped_column(ForeignKey("runs.id"), nullable=True, index=True)
    staff_id: Mapped[str] = mapped_column(ForeignKey("staff.id"), index=True)
    call_date: Mapped[date] = mapped_column(Date, index=True)
    attempt: Mapped[int] = mapped_column(Integer, default=1)
    source: Mapped[str] = mapped_column(String(10))  # text | simulator | twilio
    # NULL for simulator calls; staff:date:attempt for roster calls (UNIQUE => idempotent runs)
    dedupe_key: Mapped[Optional[str]] = mapped_column(String(40), unique=True, nullable=True)
    status: Mapped[str] = mapped_column(String(14), default="queued")
    # queued | ringing | talking | done | no_answer | voicemail | wrong_person | failed
    language: Mapped[str] = mapped_column(String(2))
    started_at: Mapped[Optional[datetime]] = mapped_column(DateTime, nullable=True)
    ended_at: Mapped[Optional[datetime]] = mapped_column(DateTime, nullable=True)
    reason: Mapped[Optional[str]] = mapped_column(String(24), nullable=True)
    expected_checkin: Mapped[Optional[str]] = mapped_column(String(5), nullable=True)
    needs_help: Mapped[bool] = mapped_column(Boolean, default=False)
    confidence: Mapped[Optional[float]] = mapped_column(Float, nullable=True)
    summary_en: Mapped[Optional[str]] = mapped_column(Text, nullable=True)
    escalated: Mapped[bool] = mapped_column(Boolean, default=False)
    meta: Mapped[dict] = mapped_column(JSON, default=dict)

    staff: Mapped[Staff] = relationship()
    turns: Mapped[list["Turn"]] = relationship(order_by="Turn.idx", cascade="all, delete-orphan")


class Turn(Base):
    __tablename__ = "turns"
    id: Mapped[int] = mapped_column(primary_key=True)
    call_id: Mapped[str] = mapped_column(ForeignKey("calls.id"), index=True)
    idx: Mapped[int] = mapped_column(Integer)
    speaker: Mapped[str] = mapped_column(String(6))  # agent | staff | system
    language: Mapped[str] = mapped_column(String(2))
    text: Mapped[str] = mapped_column(Text)
    text_en: Mapped[Optional[str]] = mapped_column(Text, nullable=True)
    at: Mapped[datetime] = mapped_column(DateTime)
    latency_ms: Mapped[Optional[int]] = mapped_column(Integer, nullable=True)


# ----------------------------------------------------------------------------- escalations and mail
class Escalation(Base):
    __tablename__ = "escalations"
    id: Mapped[int] = mapped_column(primary_key=True)
    dedupe_key: Mapped[str] = mapped_column(String(80), unique=True)  # rule:staff:period
    rule_id: Mapped[str] = mapped_column(String(40))
    staff_id: Mapped[str] = mapped_column(ForeignKey("staff.id"), index=True)
    call_id: Mapped[Optional[str]] = mapped_column(ForeignKey("calls.id"), nullable=True)
    run_id: Mapped[Optional[str]] = mapped_column(String(40), nullable=True)
    day: Mapped[date] = mapped_column(Date, index=True)
    levels: Mapped[list] = mapped_column(JSON)  # ["BM", "HR"]
    owner_id: Mapped[int] = mapped_column(ForeignKey("managers.id"))  # first level = owner
    severity: Mapped[str] = mapped_column(String(8))  # low | medium | high
    title: Mapped[str] = mapped_column(String(160))
    detail: Mapped[str] = mapped_column(Text)
    status: Mapped[str] = mapped_column(String(8), default="open")  # open | closed
    created_at: Mapped[datetime] = mapped_column(DateTime)
    closed_at: Mapped[Optional[datetime]] = mapped_column(DateTime, nullable=True)
    note: Mapped[Optional[str]] = mapped_column(Text, nullable=True)

    staff: Mapped[Staff] = relationship()
    owner: Mapped[Manager] = relationship()


class Email(Base):
    __tablename__ = "emails"
    id: Mapped[int] = mapped_column(primary_key=True)
    kind: Mapped[str] = mapped_column(String(10))  # alert | daily | weekly | monthly
    to_addr: Mapped[str] = mapped_column(String(120))
    to_name: Mapped[str] = mapped_column(String(80))
    subject: Mapped[str] = mapped_column(String(200))
    html: Mapped[str] = mapped_column(Text)
    attachments: Mapped[list] = mapped_column(JSON, default=list)  # file names under var/reports
    status: Mapped[str] = mapped_column(String(10), default="pending")  # captured | sent | failed
    detail: Mapped[Optional[str]] = mapped_column(Text, nullable=True)
    created_at: Mapped[datetime] = mapped_column(DateTime)
    period: Mapped[Optional[str]] = mapped_column(String(40), nullable=True)


# ----------------------------------------------------------------------------- engine
def _make_engine(url: str):
    kwargs: dict = {"future": True}
    if url.startswith("sqlite"):
        kwargs["connect_args"] = {"check_same_thread": False, "timeout": 30}
    eng = create_engine(url, **kwargs)
    if url.startswith("sqlite"):
        @event.listens_for(eng, "connect")
        def _pragmas(dbapi_conn, _):  # WAL lets the API read while a run is writing
            cur = dbapi_conn.cursor()
            cur.execute("PRAGMA journal_mode=WAL")
            cur.execute("PRAGMA foreign_keys=ON")
            cur.close()
    return eng


engine = _make_engine(settings.resolved_database_url)
SessionLocal = sessionmaker(bind=engine, expire_on_commit=False, autoflush=False)


def configure(url: str) -> None:
    """Point the app at another database (tests use a temporary file)."""
    global engine
    engine.dispose()
    engine = _make_engine(url)
    SessionLocal.configure(bind=engine)


def init_db() -> None:
    Base.metadata.create_all(engine)


def drop_all() -> None:
    Base.metadata.drop_all(engine)


@contextmanager
def session_scope() -> Iterator[Session]:
    s = SessionLocal()
    try:
        yield s
        s.commit()
    except Exception:
        s.rollback()
        raise
    finally:
        s.close()
