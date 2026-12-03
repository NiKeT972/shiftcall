"""Generate the synthetic Aqualine CRM and write it to data/generated/ as CSV + JSON.

    python data/generate.py               # seed from .env (DATA_SEED, default 42)
    python data/generate.py --seed 7      # another fictional company
    python data/generate.py --db          # also (re)load it into the app database

The app seeds its own database on first start, so running this is optional; it is handy for
looking at the data in Excel. All names, phones and e-mails are fictional.
"""
from __future__ import annotations

import argparse
import csv
import json
import sys
from collections import Counter
from datetime import timedelta
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT / "backend"))

from app.crm.generate import HISTORY_DAYS, LANG_NAMES, attendance_for, generate, is_working_day  # noqa: E402
from app.timeutil import today_ist  # noqa: E402


def main() -> None:
    ap = argparse.ArgumentParser()
    ap.add_argument("--seed", type=int, default=None)
    ap.add_argument("--db", action="store_true", help="reload the app database with this data")
    args = ap.parse_args()

    from app.config import settings
    seed = settings.data_seed if args.seed is None else args.seed
    today = today_ist()
    g = generate(seed, today)
    out = ROOT / "data" / "generated"
    out.mkdir(parents=True, exist_ok=True)

    def write_csv(name, rows):
        if not rows:
            return
        with (out / name).open("w", newline="", encoding="utf-8") as fh:
            w = csv.DictWriter(fh, fieldnames=list(rows[0]))
            w.writeheader()
            w.writerows(rows)

    write_csv("branches.csv", g.branches)
    write_csv("managers.csv", [{k: v for k, v in m.items() if k != "covers"} for m in g.managers])
    write_csv("staff.csv", [{k: v for k, v in s.items() if k != "persona"} for s in g.staff])
    write_csv("leaves.csv", g.leaves)
    write_csv("holidays.csv", g.holidays)
    (out / "personas.json").write_text(json.dumps({s["id"]: s["persona"] for s in g.staff}, indent=1), "utf-8")

    holidays = {h["day"] for h in g.holidays}
    leaves: dict = {}
    for lv in g.leaves:
        if lv["status"] == "approved":
            leaves.setdefault(lv["staff_id"], []).append((lv["start"], lv["end"]))
    rows = []
    for i in range(HISTORY_DAYS, -1, -1):
        d = today - timedelta(days=i)
        for s in g.staff:
            if is_working_day(s, d, holidays, leaves.get(s["id"], [])):
                t = attendance_for(seed, s, d, today)
                rows.append({"staff_id": s["id"], "day": d, "checkin": t.strftime("%H:%M") if t else ""})
    write_csv("attendance.csv", rows)

    langs = Counter(LANG_NAMES[s["language"]] for s in g.staff)
    pats = Counter(s["pattern"] for s in g.staff)
    print(f"Seed {seed}: {len(g.staff)} staff in {len(g.branches)} branches, "
          f"{sum(m['role'] == 'BM' for m in g.managers)} BMs, {sum(m['role'] == 'ZM' for m in g.managers)} ZMs, "
          f"{sum(m['role'] == 'HR' for m in g.managers)} HR partners")
    print("Languages:", dict(langs))
    print("Patterns: ", dict(pats))
    print(f"{len(rows)} attendance rows, {len(g.leaves)} leave spells, {len(g.holidays)} holidays -> {out}")

    if args.db:
        from app.crm.seed import seed_database
        print(seed_database(seed=seed, today=today, force=True))


if __name__ == "__main__":
    main()
