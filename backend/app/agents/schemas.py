"""Structured call outcome: what the calling agent hands to the escalation agent."""
from __future__ import annotations

import re
from enum import Enum
from typing import Optional

from pydantic import BaseModel, Field, field_validator


class Reason(str, Enum):
    forgot_to_mark = "forgot_to_mark"
    dealer_visit = "dealer_visit"
    travelling = "travelling"
    sick = "sick"
    personal_emergency = "personal_emergency"
    leave_not_applied = "leave_not_applied"
    no_answer = "no_answer"
    refused = "refused"
    other = "other"


REASON_LABELS = {
    "forgot_to_mark": "Forgot to mark", "dealer_visit": "At dealer visit", "travelling": "Travelling",
    "sick": "Sick", "personal_emergency": "Personal emergency", "leave_not_applied": "On leave, not applied",
    "no_answer": "No answer", "refused": "Refused", "other": "Other",
}

# Reasons where it makes sense to ask "when will you check in?"
NEEDS_TIME = {"forgot_to_mark", "dealer_visit", "travelling", "other"}
# Reasons where the person is not coming in today, so no time is expected
NOT_COMING = {"sick", "personal_emergency", "leave_not_applied"}

_HHMM = re.compile(r"^([01]\d|2[0-3]):[0-5]\d$")


class CallOutcome(BaseModel):
    """The structured result of one call (validated before it is stored)."""
    reason: Reason = Field(description="Why attendance is not marked")
    expected_checkin: Optional[str] = Field(None, description="Expected check-in time today, 24h HH:MM, IST")
    needs_help: bool = Field(False, description="The person asked for or clearly needs help from the company")
    confidence: float = Field(0.5, ge=0.0, le=1.0, description="How sure the extractor is about the reason")
    summary_en: str = Field("", max_length=300, description="One-line summary in English")

    @field_validator("expected_checkin", mode="before")
    @classmethod
    def _time(cls, v):
        if v in (None, "", "null", "None"):
            return None
        v = str(v).strip()
        m = re.match(r"^(\d{1,2})[:.](\d{2})", v)
        if m:
            v = f"{int(m.group(1)):02d}:{m.group(2)}"
        return v if _HHMM.match(v) else None


class TurnAnalysis(BaseModel):
    """What the extractor makes of the conversation after each staff reply."""
    language: str = "en"  # hi ta te ml mr en
    translation_en: str = ""
    unclear: bool = False  # nothing usable was said (noise, "hello?", "repeat please")
    wrong_person: bool = False
    outcome: Optional[CallOutcome] = None
    backend: str = "rules"
    latency_ms: int = 0
