"""Understanding the staff member's reply.

Two interchangeable extractors return the same `TurnAnalysis`:

* `GroqExtractor`  – an LLM on Groq, asked for strict JSON and validated with Pydantic.
                     One call per staff reply gives language, English translation and the outcome.
* `RuleExtractor`  – keyword and pattern rules for all six languages. Used when there is no
                     GROQ_API_KEY (demo/CI) and as the baseline in the evaluation. If Groq fails
                     or returns invalid JSON twice, the call falls back to it, so a call never stalls.
"""
from __future__ import annotations

import json
import logging
import re
import time
from datetime import datetime, timedelta
from typing import Optional, Protocol

from pydantic import ValidationError

from ..config import settings
from .schemas import NEEDS_TIME, CallOutcome, Reason, REASON_LABELS, TurnAnalysis

log = logging.getLogger("shiftcall.llm")
LANG_NAMES = {"hi": "Hindi", "ta": "Tamil", "te": "Telugu", "ml": "Malayalam", "mr": "Marathi", "en": "English"}

# ----------------------------------------------------------------------------- language detection
_SCRIPTS = [("ta", 0x0B80, 0x0BFF), ("te", 0x0C00, 0x0C7F), ("ml", 0x0D00, 0x0D7F), ("deva", 0x0900, 0x097F)]
# Common Marathi words/endings that Hindi doesn't use
_MARATHI = re.compile(r"(आहे|नाही|मी |माझ|तुम्ही|झाल|करतो|लावतो|वाजता|विसरलो|आत्ता|होतो|होते|परत|सांगा|इथे|कोणी|ॲप|ळ)")


def detect_language(text: str, fallback: str = "en") -> str:
    """Language of a reply from its script (Devanagari is split into Hindi/Marathi by common words)."""
    counts = {k: 0 for k, *_ in _SCRIPTS}
    latin = 0
    for ch in text:
        o = ord(ch)
        for k, a, b in _SCRIPTS:
            if a <= o <= b:
                counts[k] += 1
                break
        else:
            if ch.isascii() and ch.isalpha():
                latin += 1
    best = max(counts, key=counts.get)
    if counts[best] == 0:
        return "en" if latin else fallback
    if counts[best] < latin * 0.3:  # mostly English with a word or two of script
        return "en"
    if best == "deva":
        return "mr" if _MARATHI.search(text) else "hi"
    return best


# ----------------------------------------------------------------------------- time extraction
_REL = [  # (pattern, minutes from now)
    (r"half an hour|आधे घंटे|अर्ध्या तास|அரை மணி|అరగంట|അര മണിക്കൂ|aadhe ghante", 30),
    (r"(in )?(one|an|1) hour|एक घंटे|एका तास|ஒரு மணி நேர|ఒక గంట|ഒരു മണിക്കൂ|ek ghante", 60),
    (r"two hours|दो घंटे|दोन तास|இரண்டு மணி நேர|రెండు గంట|രണ്ട് മണിക്കൂ", 120),
]
_HALF = r"(साढ़े|साडे|sadhe|saade)\s*(\d{1,2})"
_CLOCK = re.compile(r"(?<![\d:])(\d{1,2})(?:\s*[:.]\s*(\d{2}))?(?!\d)")
_TIME_CONTEXT = re.compile(r"बजे|वाजता|மணி|గంట|కి|മണി|o'?clock|am|pm|by|around|baje|लगभग|साधारण|சுமார்|సుమారు|ഏകദേശം|तक|ന്")


def extract_time(text: str, now: datetime) -> Optional[str]:
    t = text.lower()
    for pat, mins in _REL:
        if re.search(pat, t):
            return (now + timedelta(minutes=mins)).strftime("%H:%M")
    m = re.search(_HALF, t)
    if m:
        h, mm = int(m.group(2)), 30
    else:
        m = None
        for cand in _CLOCK.finditer(t):
            tail = t[cand.end(): cand.end() + 14]
            head = t[max(0, cand.start() - 10): cand.start()]
            if _TIME_CONTEXT.search(tail) or _TIME_CONTEXT.search(head) or cand.group(2):
                m = cand
                break
        if not m:
            return None
        h, mm = int(m.group(1)), int(m.group(2) or 0)
    if "pm" in t and h < 12:
        h += 12
    elif "am" not in t and h < 12 and (h <= 7 or h < now.hour):
        h += 12  # "by 1", "4 o'clock" during the working day mean the afternoon
    if not (0 <= h <= 23 and 0 <= mm <= 59):
        return None
    return f"{h:02d}:{mm:02d}"


# ----------------------------------------------------------------------------- rule extractor
# Checked in this order: the first match wins (leave before "forgot", emergency before sick, ...)
KEYWORDS: list[tuple[str, str]] = [
    ("wrong_person", r"wrong number|wrong person|गलत नंबर|चुकीचा नंबर|தவறான எண்|రాంగ్ నంబర్|റോങ് നമ്പർ|galat number"),
    ("leave_not_applied", r"\bleave\b|\bon leave|छुट्टी|रजेवर|रजेचा|रजा |விடுப்|సెలవు|ലീവ|അവധി|chutti"),
    ("personal_emergency", r"emergency|hospital|accident|इमरजेंसी|अस्पताल|इमर्जन्सी|हॉस्पिटल|அவசர|மருத்துவமனை|ఎమర్జెన్సీ|ఆసుపత్రి|"
                           r"ഹോസ്പിറ്റൽ|എമർജൻസി|ആശുപത്രി"),
    ("sick", r"fever|\bsick\b|unwell|not feeling well|बुखार|तबीयत|बीमार|ताप|तब्येत|காய்ச்சல்|உடம்பு சரியில்லை|జ్వరం|"
             r"ఒంట్లో బాగాలేదు|പനി|സുഖമില്ല|bukhar"),
    ("refused", r"don'?t want|not discuss|none of your|बात नहीं करना|बोलायचं नाही|பேச விரும்ப|మాట్లాడను|താൽപ്പര്യമില്ല|"
                r"won'?t tell|not going to tell"),
    ("dealer_visit", r"dealer|डीलर|டீலர்|డీలర్|ഡീല|customer visit|client visit"),
    ("travelling", r"travel|\bbus\b|train|traffic|on the way|सफ़र|सफर|बस |बस,|ट्रैफ़िक|रास्ते|प्रवास|ट्रॅफिक|रस्त्यात|பயண|பஸ்|"
                   r"டிராஃபிக்|ప్రయాణ|బస్సు|ట్రాఫిక్|దారిలో|യാത്ര|ബസ്|ട്രാഫിക്|വഴിയിൽ"),
    ("forgot_to_mark", r"forgot|forget|भूल|विसर|மறந்து|மற‌ந்து|మర్చిపో|മറന്ന|bhool"),
    ("other", r"battery|phone|app was not|charge|फ़ोन|फोन|ऐप|ॲप|போன்|ஆப்|ఫోన్|యాప్|ഫോൺ|ആപ്പ്"),
]
UNCLEAR = re.compile(r"network|repeat|can'?t hear|नेटवर्क|फिर से बोलिए|परत सांगा|சிக்னல்|మళ్ళీ చెప్పండి|సిగ్నల్|റേഞ്ച്|"
                     r"ഒന്നുകൂടി പറയാമോ|^\W*(hello|हैलो|हॅलो|ஹலோ|హలో|ഹലോ)\W*$", re.I)
HELP = re.compile(r"\bhelp\b|मदद|मदत|உதவ|సహాయం|സഹായ|support")


def _summary(reason: str, t: Optional[str], help_: bool) -> str:
    s = REASON_LABELS.get(reason, reason)
    if t:
        s += f"; expects to check in by {t}"
    if help_:
        s += "; asked for help"
    return s + "."


class RuleExtractor:
    name = "rules"

    async def analyse(self, history: list[dict], staff_lang: str, now: datetime,
                      last_en_hint: str = "") -> TurnAnalysis:
        t0 = time.perf_counter()
        staff_text = [h["text"] for h in history if h["speaker"] == "staff"]
        last = staff_text[-1] if staff_text else ""
        lang = detect_language(last, staff_lang)
        all_text = " ".join(staff_text)

        found = [r for r, pat in KEYWORDS if re.search(pat, all_text, re.I)]
        wrong = "wrong_person" in found
        found = [r for r in found if r != "wrong_person"]
        unclear = (not last.strip() or bool(UNCLEAR.search(last))) and not found
        t = None
        for txt in reversed(staff_text):  # latest time mentioned wins
            t = extract_time(txt, now)
            if t:
                break
        outcome = None
        if found and not wrong:
            reason = found[0]
            # "forgot to apply leave" is leave; "phone died" only counts if nothing more specific matched
            conf = 0.85 if len(found) == 1 else 0.65
            help_ = bool(HELP.search(all_text)) or reason == "personal_emergency"
            if reason not in NEEDS_TIME:
                t = None
            outcome = CallOutcome(reason=Reason(reason), expected_checkin=t, needs_help=help_, confidence=conf,
                                  summary_en=_summary(reason, t, help_))
        elif wrong:
            outcome = CallOutcome(reason=Reason.other, confidence=0.9, summary_en="Wrong person answered the phone.")
        elif t and not unclear:  # only a time ("around 12") with no reason yet
            outcome = CallOutcome(reason=Reason.other, expected_checkin=t, confidence=0.3,
                                  summary_en=_summary("other", t, False))
        return TurnAnalysis(language=lang, translation_en=last_en_hint, unclear=unclear, wrong_person=wrong,
                            outcome=outcome, backend=self.name,
                            latency_ms=int((time.perf_counter() - t0) * 1000))


# ----------------------------------------------------------------------------- Groq extractor
SYSTEM_PROMPT = """You analyse a short phone call between an automated HR attendance agent and a field sales \
employee of an Indian company. The employee was called because they had not marked attendance by 11:00.
Replies may be in Hindi, Marathi, Tamil, Telugu, Malayalam or English, may mix languages, and come from \
speech recognition, so expect small transcription errors.

Return ONE JSON object and nothing else, with exactly these keys:
- "language": language of the LAST employee reply: one of "hi","mr","ta","te","ml","en"
- "translation_en": faithful English translation of the LAST employee reply
- "unclear": true only if the employee has not yet said anything usable (noise, "hello?", "can't hear")
- "wrong_person": true if someone says this is the wrong number / wrong person
- "reason": one of
    "forgot_to_mark" (working, just did not mark attendance in the app),
    "dealer_visit" (went directly to a dealer/customer visit),
    "travelling" (on the way, bus/train/traffic delay),
    "sick" (unwell, not coming),
    "personal_emergency" (family or personal emergency, hospital, accident),
    "leave_not_applied" (on leave today but did not apply in the system),
    "refused" (will not give a reason),
    "other" (any other reason, e.g. phone or app problems)
  Use the WHOLE conversation. If unclear, use "other".
- "expected_checkin": expected check-in time today as 24-hour "HH:MM" in IST, or null if none was given or \
they are not coming. Resolve relative times ("in half an hour") from the current time. Small clock numbers \
during the working day mean afternoon ("by 1" = "13:00").
- "needs_help": true if they ask for help or clearly need support from the company (e.g. an emergency)
- "confidence": number 0..1, how sure you are about "reason"
- "summary_en": one short English sentence summarising the reason and time"""


def _transcript(history: list[dict]) -> str:
    return "\n".join(f"{'AGENT' if h['speaker'] == 'agent' else 'EMPLOYEE'}: {h['text']}" for h in history)


class GroqExtractor:
    name = "groq"

    def __init__(self, api_key: str, model: str):
        from groq import AsyncGroq
        self.client = AsyncGroq(api_key=api_key, timeout=20.0, max_retries=1)
        self.model = model
        self.fallback = RuleExtractor()

    async def complete_json(self, system: str, user: str) -> dict:
        resp = await self.client.chat.completions.create(
            model=self.model, temperature=0, max_tokens=500,
            response_format={"type": "json_object"},
            messages=[{"role": "system", "content": system}, {"role": "user", "content": user}],
        )
        return json.loads(resp.choices[0].message.content or "{}")

    async def analyse(self, history: list[dict], staff_lang: str, now: datetime,
                      last_en_hint: str = "") -> TurnAnalysis:
        t0 = time.perf_counter()
        user = (f"Current time (IST): {now.strftime('%H:%M')}\n"
                f"Employee's preferred language: {LANG_NAMES.get(staff_lang, staff_lang)}\n\n"
                f"Conversation so far:\n{_transcript(history)}")
        last_err = None
        for _ in range(2):
            try:
                data = await self.complete_json(SYSTEM_PROMPT, user)
                outcome = CallOutcome(
                    reason=data.get("reason") or "other", expected_checkin=data.get("expected_checkin"),
                    needs_help=bool(data.get("needs_help")), confidence=float(data.get("confidence") or 0.5),
                    summary_en=str(data.get("summary_en") or "")[:300])
                if outcome.reason.value not in NEEDS_TIME:
                    outcome.expected_checkin = None
                lang = data.get("language") if data.get("language") in LANG_NAMES else detect_language(
                    history[-1]["text"], staff_lang)
                unclear = bool(data.get("unclear"))
                return TurnAnalysis(language=lang, translation_en=str(data.get("translation_en") or ""),
                                    unclear=unclear, wrong_person=bool(data.get("wrong_person")),
                                    outcome=None if unclear else outcome, backend=self.name,
                                    latency_ms=int((time.perf_counter() - t0) * 1000))
            except (ValidationError, ValueError, KeyError, TypeError) as e:
                last_err = e
            except Exception as e:  # network / rate limit: don't retry, fall back
                last_err = e
                break
        log.warning("Groq extraction failed (%s); using rules", last_err)
        res = await self.fallback.analyse(history, staff_lang, now, last_en_hint)
        res.backend = "rules-fallback"
        return res

    async def translate(self, text: str, lang: str) -> str:
        if lang == "en" or not text.strip():
            return text
        try:
            data = await self.complete_json(
                'Translate the user text to English. Return JSON {"en": "..."} only.', text)
            return str(data.get("en") or "")
        except Exception as e:  # noqa: BLE001
            log.warning("translate failed: %s", e)
            return ""


class Extractor(Protocol):
    name: str

    async def analyse(self, history: list[dict], staff_lang: str, now: datetime,
                      last_en_hint: str = "") -> TurnAnalysis: ...


_EXTRACTOR: Optional[Extractor] = None


def get_extractor() -> Extractor:
    global _EXTRACTOR
    want = settings.llm_backend
    if _EXTRACTOR is None or _EXTRACTOR.name != want:
        _EXTRACTOR = GroqExtractor(settings.groq_api_key, settings.groq_model) if want == "groq" else RuleExtractor()
    return _EXTRACTOR


async def translate(text: str, lang: str) -> str:
    """English translation for display (Groq only; rules mode has no translator)."""
    ex = get_extractor()
    if isinstance(ex, GroqExtractor):
        return await ex.translate(text, lang)
    return text if lang == "en" else ""
