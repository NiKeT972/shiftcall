"""Runtime settings, read from environment variables and the repo-root `.env` file.

Every setting has a safe default, so a fresh clone runs in demo mode with no keys.
`pydantic-settings` validates types, so a typo such as `CALL_CONCURRENCY=ten` fails at start-up
with a clear message instead of somewhere deep inside a run.
"""
from __future__ import annotations

from datetime import time
from functools import lru_cache
from pathlib import Path
from typing import Literal

from pydantic import field_validator
from pydantic_settings import BaseSettings, SettingsConfigDict

BACKEND_DIR = Path(__file__).resolve().parent.parent
REPO_DIR = BACKEND_DIR.parent


def _parse_hhmm(v: str | time) -> time:
    if isinstance(v, time):
        return v
    h, m = str(v).strip().split(":")
    return time(int(h), int(m))


class Settings(BaseSettings):
    model_config = SettingsConfigDict(
        env_file=(REPO_DIR / ".env", BACKEND_DIR / ".env"),
        env_file_encoding="utf-8",
        extra="ignore",
    )

    # --- general ---------------------------------------------------------------------------
    company_name: str = "Aqualine Industries"
    timezone: str = "Asia/Kolkata"
    database_url: str = "sqlite:///./var/shiftcall.db"
    checkpoint_db: str = "./var/checkpoints.db"
    data_seed: int = 42
    reseed_on_start: bool = False
    cors_origins: str = "http://localhost:5173,http://127.0.0.1:5173,http://localhost:8000"
    frontend_dist: Path = REPO_DIR / "frontend" / "dist"
    var_dir_path: str = ""  # VAR_DIR_PATH: where reports, outbox and audio go (default backend/var)

    # --- schedule --------------------------------------------------------------------------
    enable_scheduler: bool = True
    roster_time: time = time(11, 0)
    daily_summary_time: time = time(13, 0)
    weekly_summary_time: time = time(9, 30)
    monthly_summary_time: time = time(9, 45)
    late_after: time = time(10, 0)

    # --- calling ---------------------------------------------------------------------------
    call_mode: Literal["text", "twilio"] = "text"
    call_concurrency: int = 12
    retry_after_minutes: int = 15
    sim_retry_wait_seconds: float = 2.0
    sim_turn_delay_ms: int = 150
    max_turns: int = 3

    # --- language model --------------------------------------------------------------------
    groq_api_key: str = ""
    groq_model: str = "llama-3.3-70b-versatile"
    llm_force_rules: bool = False

    # --- speech ----------------------------------------------------------------------------
    stt_engine: Literal["groq", "local", "none"] = "groq"
    groq_stt_model: str = "whisper-large-v3-turbo"
    local_whisper_model: str = "small"
    tts_engine: Literal["edge", "none"] = "edge"
    tts_voice_hi: str = "hi-IN-SwaraNeural"
    tts_voice_ta: str = "ta-IN-PallaviNeural"
    tts_voice_te: str = "te-IN-ShrutiNeural"
    tts_voice_ml: str = "ml-IN-SobhanaNeural"
    tts_voice_mr: str = "mr-IN-AarohiNeural"
    tts_voice_en: str = "en-IN-NeerjaNeural"
    store_audio: bool = False

    # --- email -----------------------------------------------------------------------------
    mail_mode: Literal["local", "smtp"] = "local"
    local_smtp_port: int = 2525
    smtp_host: str = "smtp.gmail.com"
    smtp_port: int = 587
    smtp_user: str = ""
    smtp_password: str = ""
    smtp_from: str = ""
    smtp_from_name: str = "ShiftCall (Aqualine HR)"
    mail_redirect_to: str = ""

    # --- twilio ----------------------------------------------------------------------------
    twilio_enabled: bool = False
    twilio_account_sid: str = ""
    twilio_auth_token: str = ""
    twilio_from_number: str = ""
    twilio_test_to_number: str = ""
    public_base_url: str = ""
    twilio_max_calls_per_run: int = 1

    _hhmm = field_validator(
        "roster_time", "daily_summary_time", "weekly_summary_time", "monthly_summary_time", "late_after",
        mode="before",
    )(lambda cls, v: _parse_hhmm(v))

    # ------------------------------------------------------------------------------------------
    @property
    def var_dir(self) -> Path:
        d = Path(self.var_dir_path) if self.var_dir_path else BACKEND_DIR / "var"
        d.mkdir(parents=True, exist_ok=True)
        return d

    @property
    def resolved_database_url(self) -> str:
        """Relative SQLite paths are resolved against backend/, whatever the working directory."""
        url = self.database_url
        if url.startswith("sqlite:///./"):
            path = (BACKEND_DIR / url.removeprefix("sqlite:///./")).resolve()
            path.parent.mkdir(parents=True, exist_ok=True)
            return f"sqlite:///{path.as_posix()}"
        return url

    @property
    def resolved_checkpoint_db(self) -> str:
        p = Path(self.checkpoint_db)
        if not p.is_absolute():
            p = (BACKEND_DIR / p).resolve()
        p.parent.mkdir(parents=True, exist_ok=True)
        return str(p)

    @property
    def llm_backend(self) -> str:
        return "groq" if self.groq_api_key and not self.llm_force_rules else "rules"

    @property
    def stt_available(self) -> bool:
        if self.stt_engine == "groq":
            return bool(self.groq_api_key)
        return self.stt_engine == "local"

    @property
    def smtp_configured(self) -> bool:
        return bool(self.smtp_host and self.smtp_user and self.smtp_password)

    @property
    def twilio_configured(self) -> bool:
        return bool(
            self.twilio_enabled and self.twilio_account_sid and self.twilio_auth_token
            and self.twilio_from_number and self.twilio_test_to_number and self.public_base_url
        )

    @property
    def cors_list(self) -> list[str]:
        return [o.strip() for o in self.cors_origins.split(",") if o.strip()]


@lru_cache
def get_settings() -> Settings:
    return Settings()


settings = get_settings()
