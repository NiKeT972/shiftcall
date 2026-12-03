"""Shared fixtures: every test session gets a fresh SQLite file and a frozen IST clock.

The fixed "today" is Wednesday 2026-03-18 11:00 IST (not a holiday, not a Sunday).
External services are always off in tests: rule-based LLM, no TTS/STT, local mail only.
"""
from __future__ import annotations

import os
from datetime import date, datetime

os.environ.update({
    "GROQ_API_KEY": "", "LLM_FORCE_RULES": "true", "TTS_ENGINE": "none", "STT_ENGINE": "none",
    "MAIL_MODE": "local", "ENABLE_SCHEDULER": "false", "TWILIO_ENABLED": "false", "CALL_MODE": "text",
    "SIM_TURN_DELAY_MS": "0", "SIM_RETRY_WAIT_SECONDS": "0", "LOCAL_SMTP_PORT": "0",
})

import pytest  # noqa: E402

from app import db, timeutil  # noqa: E402
from app.config import settings  # noqa: E402

TODAY = date(2026, 3, 18)
NOW = datetime(2026, 3, 18, 11, 0)

# The env above is read when settings are created; make sure the cached object agrees.
for k, v in {"groq_api_key": "", "llm_force_rules": True, "tts_engine": "none", "stt_engine": "none",
             "mail_mode": "local", "enable_scheduler": False, "twilio_enabled": False, "call_mode": "text",
             "sim_turn_delay_ms": 0, "sim_retry_wait_seconds": 0.0, "local_smtp_port": 0}.items():
    setattr(settings, k, v)


@pytest.fixture(scope="session", autouse=True)
def _database(tmp_path_factory):
    path = tmp_path_factory.mktemp("db") / "test.db"
    settings.checkpoint_db = str(tmp_path_factory.mktemp("ck") / "checkpoints.db")
    settings.var_dir_path = str(tmp_path_factory.mktemp("var"))
    db.configure(f"sqlite:///{path.as_posix()}")
    timeutil.set_now(NOW)
    from app.crm.seed import seed_database
    seed_database(seed=42, today=TODAY, force=True)
    yield
    timeutil.set_now(None)


@pytest.fixture
def clean_today():
    """Remove today's calls/escalations so each test starts from a fresh morning."""
    from app.crm.seed import reset_today
    reset_today(TODAY)
    timeutil.set_now(NOW)
    yield
    reset_today(TODAY)
    timeutil.set_now(NOW)


@pytest.fixture(autouse=True)
async def _close_checkpointer():
    """aiosqlite connections run in a worker thread; close them or the process can't exit."""
    yield
    from app.agents.checkpoint import close_checkpointer
    await close_checkpointer()
