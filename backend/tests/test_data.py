"""Synthetic CRM: right shape, deterministic, realistic patterns, nothing real-looking."""
from collections import Counter
from datetime import timedelta

from sqlalchemy import func, select

from app import db
from app.crm.generate import attendance_for, generate

from .conftest import TODAY


def test_shape_matches_brief():
    g = generate(42, TODAY)
    roles = Counter(m["role"] for m in g.managers)
    assert len(g.staff) == 180 and len(g.branches) == 12
    assert roles == {"BM": 12, "ZM": 4, "HR": 2}
    assert set(s["language"] for s in g.staff) == {"hi", "ta", "te", "ml", "mr", "en"}


def test_deterministic():
    a, b = generate(42, TODAY), generate(42, TODAY)
    assert [s["name"] for s in a.staff] == [s["name"] for s in b.staff]
    assert generate(7, TODAY).staff[0]["name"] != a.staff[0]["name"] or generate(7, TODAY).staff[1]["name"] != a.staff[1]["name"]


def test_contacts_are_obviously_fake():
    g = generate(42, TODAY)
    for p in g.staff + g.managers:
        assert p["phone"].startswith("+91 00000 ")
        assert p["email"].endswith("@aqualine.example")


def test_patterns_show_up_in_history():
    g = generate(42, TODAY)
    late_people = [s for s in g.staff if s["pattern"] == "late"][:5]
    punctual = [s for s in g.staff if s["pattern"] == "punctual"][:5]

    def late_share(people):
        late = total = 0
        for s in people:
            for i in range(1, 60):
                t = attendance_for(42, s, TODAY - timedelta(days=i), TODAY)
                total += 1
                late += t is None or t.hour >= 10
        return late / total

    assert late_share(late_people) > late_share(punctual) + 0.2


def test_database_seeded():
    with db.session_scope() as s:
        assert s.scalar(select(func.count()).select_from(db.Staff)) == 180
        assert s.scalar(select(func.count()).select_from(db.Attendance)) > 10000
        on_leave = s.scalar(select(func.count()).select_from(db.Leave).where(
            db.Leave.status == "approved", db.Leave.start <= TODAY, db.Leave.end >= TODAY))
        assert on_leave >= 4
