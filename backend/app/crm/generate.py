"""Seeded synthetic CRM for the fictional "Aqualine Industries".

Everything here is invented: company, branches, people, phone numbers (all start "+91 00000",
which is not a valid Indian mobile prefix) and e-mail addresses (on the reserved `.example` domain).

The generator is deterministic: the same seed gives the same staff, managers, leave and
attendance history. Attendance for any single day is derived from (seed, staff id, day), so the
simulated CRM can produce "today" on later days without regenerating the past.
"""
from __future__ import annotations

import hashlib
import random
from dataclasses import dataclass, field
from datetime import date, datetime, time, timedelta
from typing import Optional

LANGS = ["hi", "ta", "te", "ml", "mr", "en"]
LANG_NAMES = {"hi": "Hindi", "ta": "Tamil", "te": "Telugu", "ml": "Malayalam", "mr": "Marathi", "en": "English"}

# (code, city, state, zone, language mix)
BRANCHES = [
    ("MUM", "Mumbai", "Maharashtra", "West", {"mr": 0.55, "hi": 0.30, "en": 0.15}),
    ("PUN", "Pune", "Maharashtra", "West", {"mr": 0.70, "hi": 0.15, "en": 0.15}),
    ("BLR", "Bengaluru", "Karnataka", "West", {"en": 0.40, "hi": 0.20, "ta": 0.20, "te": 0.20}),
    ("DEL", "Delhi", "Delhi", "North", {"hi": 0.85, "en": 0.15}),
    ("LKO", "Lucknow", "Uttar Pradesh", "North", {"hi": 0.92, "en": 0.08}),
    ("JAI", "Jaipur", "Rajasthan", "North", {"hi": 0.90, "en": 0.10}),
    ("HYD", "Hyderabad", "Telangana", "South-East", {"te": 0.70, "hi": 0.15, "en": 0.15}),
    ("VJA", "Vijayawada", "Andhra Pradesh", "South-East", {"te": 0.85, "en": 0.15}),
    ("CHE", "Chennai", "Tamil Nadu", "South-East", {"ta": 0.80, "en": 0.20}),
    ("CBE", "Coimbatore", "Tamil Nadu", "South-West", {"ta": 0.85, "en": 0.15}),
    ("KOC", "Kochi", "Kerala", "South-West", {"ml": 0.80, "en": 0.20}),
    ("TVM", "Thiruvananthapuram", "Kerala", "South-West", {"ml": 0.85, "en": 0.15}),
]
ZONES = ["West", "North", "South-East", "South-West"]
STAFF_PER_BRANCH = 15

# Generic first names / surnames per language region (combinations are random and fictional)
FIRST = {
    "hi": ["Aman", "Rohit", "Neha", "Pooja", "Vikas", "Sunita", "Rahul", "Kavita", "Ankit", "Ritu", "Deepak",
           "Manoj", "Seema", "Arjun", "Priya", "Sanjay", "Nikhil", "Komal", "Gaurav", "Shalini"],
    "mr": ["Sagar", "Prachi", "Omkar", "Snehal", "Tushar", "Ashwini", "Mahesh", "Rupali", "Ganesh", "Swati",
           "Akshay", "Vaishali", "Sachin", "Madhuri", "Prasad"],
    "ta": ["Karthik", "Divya", "Senthil", "Lakshmi", "Murugan", "Priya", "Arun", "Kavitha", "Vignesh",
           "Revathi", "Saravanan", "Malathi", "Dinesh", "Anitha", "Prakash"],
    "te": ["Srinivas", "Lavanya", "Ravi", "Sravani", "Venkat", "Swathi", "Kiran", "Bhavani", "Naresh",
           "Madhavi", "Suresh", "Keerthi", "Praveen", "Sirisha", "Ramesh"],
    "ml": ["Anoop", "Reshma", "Vishnu", "Aswathy", "Jithin", "Neethu", "Arjun", "Divya", "Sreejith",
           "Anjali", "Rahul", "Lakshmi", "Akhil", "Sruthi", "Midhun"],
    "en": ["Aditya", "Shreya", "Varun", "Isha", "Karan", "Nisha", "Rohan", "Tanvi", "Siddharth", "Ananya"],
}
LAST = {
    "hi": ["Sharma", "Verma", "Gupta", "Singh", "Yadav", "Mishra", "Pandey", "Chauhan", "Saxena", "Tiwari"],
    "mr": ["Patil", "Jadhav", "Kulkarni", "Deshmukh", "Pawar", "Shinde", "Joshi", "Gaikwad", "More", "Bhosale"],
    "ta": ["Kumar", "Raman", "Subramanian", "Krishnan", "Pandian", "Natarajan", "Selvam", "Murthy"],
    "te": ["Reddy", "Rao", "Naidu", "Chowdary", "Varma", "Prasad", "Goud", "Raju"],
    "ml": ["Nair", "Menon", "Pillai", "Kurup", "Varghese", "Thomas", "Panicker", "Namboothiri"],
    "en": ["Mehta", "Kapoor", "Iyer", "Das", "Bose", "Malhotra", "Fernandes", "Sinha"],
}

# A fictional company holiday calendar (month, day, name); the same dates every year.
HOLIDAYS = [
    (1, 1, "New Year's Day"), (1, 26, "Republic Day"), (3, 14, "Holi"), (4, 14, "Regional New Year"),
    (5, 1, "Labour Day"), (8, 15, "Independence Day"), (10, 2, "Gandhi Jayanti"), (10, 20, "Dussehra"),
    (11, 8, "Diwali"), (12, 25, "Christmas"),
]

PATTERNS = {  # share of staff
    "punctual": 0.58, "late": 0.15, "forgetful": 0.11, "worsening": 0.08, "erratic": 0.08,
}

REASONS = ["forgot_to_mark", "dealer_visit", "travelling", "sick", "personal_emergency",
           "leave_not_applied", "refused", "other"]

HISTORY_DAYS = 90


# ----------------------------------------------------------------------------- helpers
def _rng(*parts) -> random.Random:
    """A random generator seeded from any parts (stable across Python runs, unlike hash())."""
    h = hashlib.sha256("|".join(str(p) for p in parts).encode()).hexdigest()
    return random.Random(int(h[:16], 16))


def _pick_weighted(rng: random.Random, weights: dict):
    keys = list(weights)
    return rng.choices(keys, weights=[weights[k] for k in keys], k=1)[0]


def _name(rng: random.Random, lang: str, used: set) -> str:
    for _ in range(200):
        n = f"{rng.choice(FIRST[lang])} {rng.choice(LAST[lang])}"
        if n not in used:
            used.add(n)
            return n
    n = f"{rng.choice(FIRST[lang])} {rng.choice(LAST[lang])} {len(used)}"
    used.add(n)
    return n


def _email(name: str) -> str:
    return ".".join(name.lower().split()[:2]) + "@aqualine.example"


def _phone(n: int) -> str:
    return f"+91 00000 {n:05d}"


def holidays_between(start: date, end: date) -> list[tuple[date, str]]:
    out = []
    for y in range(start.year, end.year + 1):
        for m, d, name in HOLIDAYS:
            day = date(y, m, d)
            if start <= day <= end:
                out.append((day, name))
    return sorted(out)


# ----------------------------------------------------------------------------- people
@dataclass
class Generated:
    zones: list[dict] = field(default_factory=list)
    branches: list[dict] = field(default_factory=list)
    managers: list[dict] = field(default_factory=list)
    staff: list[dict] = field(default_factory=list)
    leaves: list[dict] = field(default_factory=list)
    holidays: list[dict] = field(default_factory=list)


def _persona(rng: random.Random, pattern: str, lang: str) -> dict:
    """How this person behaves on the phone. Used ONLY by the text-test mode."""
    base = {
        "punctual": {"forgot_to_mark": 5, "dealer_visit": 4, "travelling": 2, "sick": 1, "other": 1},
        "late": {"travelling": 5, "dealer_visit": 3, "forgot_to_mark": 2, "personal_emergency": 1, "other": 1},
        "forgetful": {"forgot_to_mark": 8, "dealer_visit": 2, "other": 1},
        "worsening": {"sick": 3, "personal_emergency": 2, "leave_not_applied": 3, "travelling": 2, "refused": 1},
        "erratic": {"dealer_visit": 3, "travelling": 3, "leave_not_applied": 2, "sick": 2, "refused": 1, "other": 1},
    }[pattern]
    alt = "en" if lang != "en" else rng.choice(["hi", "en"])
    return {
        "style": rng.choice(["brief", "polite", "chatty"]),
        "answer_rate": round(rng.uniform(0.80, 0.97), 2),
        "voicemail_share": round(rng.uniform(0.2, 0.5), 2),  # of unanswered calls, how many hit voicemail
        "reasons": base,
        "code_switch": round(rng.uniform(0.0, 0.25), 2),  # chance a reply switches language
        "alt_language": alt,
        "unclear_rate": round(rng.uniform(0.03, 0.12), 2),  # first reply is mumbled / inaudible
        "wrong_person_rate": 0.01,
        "needs_help_rate": round(rng.uniform(0.0, 0.15), 2),
    }


def generate(seed: int, today: date) -> Generated:
    """Build the organisation, staff, leave calendar and holidays. Attendance comes from attendance_for()."""
    rng = random.Random(seed)
    g = Generated()
    used: set[str] = set()
    phone_no = 100

    g.zones = [{"id": i + 1, "name": z} for i, z in enumerate(ZONES)]
    zone_id = {z["name"]: z["id"] for z in g.zones}

    # HR partners: one for North + West, one for the two southern zones
    hr = []
    for i, (lang, zones) in enumerate((("hi", ["North", "West"]), ("ta", ["South-East", "South-West"]))):
        name = _name(rng, lang, used)
        phone_no += 1
        m = {"id": len(g.managers) + 1, "code": f"HR{i + 1}", "name": name, "role": "HR", "email": _email(name),
             "phone": _phone(phone_no), "branch_id": None, "zone_id": None, "covers": zones}
        g.managers.append(m)
        hr.append(m)

    zms = {}
    for z in ZONES:
        lang = {"West": "mr", "North": "hi", "South-East": "te", "South-West": "ml"}[z]
        name = _name(rng, lang, used)
        phone_no += 1
        m = {"id": len(g.managers) + 1, "code": f"ZM-{z[:2].upper()}{len(zms) + 1}", "name": name, "role": "ZM",
             "email": _email(name), "phone": _phone(phone_no), "branch_id": None, "zone_id": zone_id[z]}
        g.managers.append(m)
        zms[z] = m

    staff_no = 0
    for b_i, (code, city, state, zone, mix) in enumerate(BRANCHES):
        branch = {"id": b_i + 1, "code": code, "city": city, "state": state, "zone_id": zone_id[zone]}
        g.branches.append(branch)
        bm_lang = max(mix, key=mix.get)
        name = _name(rng, bm_lang, used)
        phone_no += 1
        bm = {"id": len(g.managers) + 1, "code": f"BM-{code}", "name": name, "role": "BM", "email": _email(name),
              "phone": _phone(phone_no), "branch_id": branch["id"], "zone_id": zone_id[zone]}
        g.managers.append(bm)
        hr_m = hr[0] if zone in ("North", "West") else hr[1]

        for _ in range(STAFF_PER_BRANCH):
            staff_no += 1
            lang = _pick_weighted(rng, mix)
            name_lang = lang if lang != "en" else bm_lang if bm_lang != "en" else "en"
            name = _name(rng, name_lang, used)
            pattern = _pick_weighted(rng, PATTERNS)
            phone_no += 1
            g.staff.append({
                "id": f"FS{staff_no:03d}", "name": name,
                "role": "Senior Field Sales Executive" if rng.random() < 0.25 else "Field Sales Executive",
                "language": lang, "phone": _phone(phone_no),
                "email": f"{name.lower().replace(' ', '.')}.{staff_no}@aqualine.example",
                "branch_id": branch["id"], "bm_id": bm["id"], "zm_id": zms[zone]["id"], "hr_id": hr_m["id"],
                "weekly_off": 6 if rng.random() < 0.9 else 1,  # most have Sunday off, a few Tuesday
                "pattern": pattern, "persona": _persona(rng, pattern, lang),
            })

    # Leave calendar: past spells, a few covering today, a few upcoming; some pending (not approved)
    start = today - timedelta(days=HISTORY_DAYS)
    for s in g.staff:
        r = _rng(seed, "leave", s["id"])
        for _ in range(r.choice([0, 1, 1, 2, 2, 3])):
            d0 = start + timedelta(days=r.randrange(0, HISTORY_DAYS + 20))
            g.leaves.append({"staff_id": s["id"], "start": d0, "end": d0 + timedelta(days=r.choice([0, 0, 1, 2, 4])),
                             "kind": r.choice(["casual", "casual", "sick", "earned"]),
                             "status": "approved" if r.random() < 0.88 else "pending"})
    # Guarantee the demo shows the leave check working: 4 people on approved leave today, 2 with pending leave
    picks = random.Random(seed + 7).sample(g.staff, 6)
    for i, s in enumerate(picks):
        g.leaves.append({"staff_id": s["id"], "start": today - timedelta(days=i % 2), "end": today + timedelta(days=1),
                         "kind": "casual", "status": "approved" if i < 4 else "pending"})

    g.holidays = [{"day": d, "name": n} for d, n in holidays_between(start, today + timedelta(days=60))]
    return g


# ----------------------------------------------------------------------------- attendance
def _late_probability(pattern: str, day: date, today: date) -> tuple[float, float]:
    """(chance of checking in late, chance of not marking at all) for this pattern on this day."""
    if pattern == "punctual":
        return 0.04, 0.02
    if pattern == "late":
        return 0.45, 0.05
    if pattern == "forgetful":
        return 0.06, 0.25
    if pattern == "erratic":
        return 0.25, 0.10
    # worsening: gets steadily worse over the 90 days
    k = max(0.0, min(1.0, 1 - (today - day).days / HISTORY_DAYS))
    return 0.05 + 0.55 * k, 0.03 + 0.20 * k


def is_working_day(staff: dict, day: date, holiday_days: set[date], approved_leave: list[tuple[date, date]]) -> bool:
    if day.weekday() == staff["weekly_off"] or day in holiday_days:
        return False
    return not any(a <= day <= b for a, b in approved_leave)


def attendance_for(seed: int, staff: dict, day: date, today: date) -> Optional[datetime]:
    """Check-in time for one person on one working day, or None if they never marked attendance.

    For `today` this can be later than 11:00 (the person marks attendance after the call), which
    is exactly what the roster check needs to see: not marked yet at 11:00.
    """
    r = _rng(seed, "att", staff["id"], day.isoformat())
    p_late, p_missing = _late_probability(staff["pattern"], day, today)
    if r.random() < p_missing:
        return None
    if r.random() < p_late:
        minutes = r.randint(10 * 60 + 5, 12 * 60 + 30)  # 10:05 .. 12:30
    else:
        minutes = r.randint(8 * 60 + 50, 9 * 60 + 58)  # 08:50 .. 09:58
    return datetime.combine(day, time(minutes // 60, minutes % 60))
