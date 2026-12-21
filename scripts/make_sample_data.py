"""Regenerate the synthetic sample data. Deterministic (fixed seed).

The program, people and tasks are invented. "Larkspur Systems" is a
fictional company running a fictional platform rollout.

    python scripts/make_sample_data.py
"""
import csv
import os
import random
from datetime import date, timedelta

SEED = 42
FIRST = date(2026, 9, 7)
AS_OF = date(2026, 11, 2)
SNAPSHOTS = [FIRST + timedelta(weeks=i) for i in range(9)]  # 7 Sep .. 2 Nov

WORKSTREAMS = ["Data Migration", "Integrations", "Reporting", "Training", "Cutover", "Testing"]
ROLES = ["Tech Lead", "Business Analyst", "Developer", "Test Lead", "Change Lead", "Data Engineer"]
VERBS = ["Build", "Map", "Validate", "Configure", "Document", "Review", "Load", "Sign off"]
NOUNS = ["vendor master", "pricing rules", "user roles", "audit trail", "invoice feed", "KPI pack",
         "label templates", "batch schedule", "access matrix", "archive job", "SLA alerts", "trainer guide"]

OUT = os.path.join(os.path.dirname(__file__), "..", "sample_data")


def linear(start, due, day, rng, noise=1.5):
    if day <= start:
        return 0.0
    frac = (day - start).days / max((due - start).days, 1)
    return max(0.0, min(100.0, frac * 100 + rng.uniform(-noise, noise)))


def monotone(values):
    out, best = [], 0.0
    for v in values:
        best = max(best, v)
        out.append(round(best))
    return out


def main():
    rng = random.Random(SEED)
    rows, actuals, n = [], [], 0

    def add(kind, series, due, status_fn, actual):
        nonlocal n
        n += 1
        tid = f"LRK-{100 + n}"
        name = f"{rng.choice(VERBS)} {rng.choice(NOUNS)}"
        ws, role = rng.choice(WORKSTREAMS), rng.choice(ROLES)
        for day, pct in zip(SNAPSHOTS, series):
            rows.append([tid, name, ws, role, day.isoformat(), pct, due.isoformat(), status_fn(pct)])
        actuals.append([tid, actual.isoformat(), kind])

    green = lambda pct: "Green"

    # 12 tasks that finish inside the window
    for _ in range(12):
        start = FIRST - timedelta(days=rng.randint(10, 40))
        due = FIRST + timedelta(days=rng.randint(14, 45))
        series = monotone([linear(start, due, d, rng) for d in SNAPSHOTS])
        series = [100 if d >= due else v for d, v in zip(SNAPSHOTS, series)]
        add("done", series, due, green, due + timedelta(days=rng.randint(-3, 3)))

    # 31 healthy tasks still in flight (3 of them started recently)
    for i in range(31):
        start = FIRST - timedelta(days=rng.randint(0, 30)) if i < 28 else AS_OF - timedelta(days=rng.randint(12, 20))
        due = AS_OF + timedelta(days=rng.randint(14, 49))
        series = monotone([min(linear(start, due, d, rng), 97) for d in SNAPSHOTS])
        add("healthy", series, due, green, due + timedelta(days=rng.randint(-5, 6)))

    # 3 healthy tasks with a two-week pause (waiting on a review), then they catch up
    for _ in range(3):
        start = FIRST - timedelta(days=rng.randint(0, 14))
        due = AS_OF + timedelta(days=rng.randint(28, 42))
        base = monotone([linear(start, due, d, rng) for d in SNAPSHOTS])
        series = base[:-2] + [base[-3], base[-3]]
        add("paused-then-recovered", series, due, green, due + timedelta(days=rng.randint(-2, 5)))

    # 10 seeded "ninety percent" stalls
    for i in range(10):
        start = FIRST - timedelta(days=rng.randint(14, 35))
        plateau = rng.randint(84, 94)
        reach_week = rng.randint(3, 5)
        series, pct = [], 0.0
        for w, _day in enumerate(SNAPSHOTS):
            if w < reach_week:
                pct = plateau * (w + 1) / (reach_week + 1) + rng.uniform(0, 4)
            elif w == reach_week:
                pct = plateau
            else:
                pct = pct + rng.choice([0, 0, 0, 1, 1, 2])
            series.append(min(pct, 97))
        due = AS_OF + timedelta(days=rng.randint(14, 35))
        status = green if i < 8 else (lambda pct: "Amber")
        add("stall", monotone(series), due, status, due + timedelta(days=rng.randint(21, 45)))

    # 4 tasks that are simply too slow (lower % but behind pace)
    for i in range(4):
        start = FIRST - timedelta(days=rng.randint(0, 10))
        due = AS_OF + timedelta(days=rng.randint(21, 35))
        needed = (due - start).days
        series = monotone([linear(start, start + timedelta(days=needed * 2.2), d, rng, 2) for d in SNAPSHOTS])
        status = green if i < 2 else (lambda pct: "Amber")
        add("slow", series, due, status, due + timedelta(days=rng.randint(18, 35)))

    os.makedirs(OUT, exist_ok=True)
    with open(os.path.join(OUT, "snapshots.csv"), "w", newline="") as fh:
        w = csv.writer(fh)
        w.writerow(["task_id", "task_name", "workstream", "owner_role", "snapshot_date",
                    "percent_complete", "due_date", "reported_status"])
        w.writerows(rows)
    with open(os.path.join(OUT, "actuals.csv"), "w", newline="") as fh:
        w = csv.writer(fh)
        w.writerow(["task_id", "actual_finish", "seeded_as"])
        w.writerows(actuals)
    print(f"wrote {len(rows)} snapshot rows for {n} tasks to {os.path.abspath(OUT)}")


if __name__ == "__main__":
    main()
