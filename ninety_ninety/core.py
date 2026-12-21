"""Core logic for ninety-ninety: spot tasks stuck near "almost done".

Everything here uses the Python standard library only. Input is a CSV of
weekly (or any cadence) snapshots of task percent-complete, the kind of
thing you can export from Jira, Azure DevOps, MS Project, Smartsheet or a
plain Excel tracker.
"""
from __future__ import annotations

import csv
import statistics
from dataclasses import dataclass, field
from datetime import date, datetime, timedelta
from typing import Dict, Iterable, List, Optional

# Column names vary by tool. Map the common ones onto ours.
ALIASES = {
    "task_id": ["task_id", "id", "key", "issue key", "issue_key", "work item id", "uid", "row id"],
    "task_name": ["task_name", "name", "summary", "title", "task"],
    "workstream": ["workstream", "stream", "epic", "area path", "area", "project", "phase"],
    "owner_role": ["owner_role", "owner", "assignee", "role", "resource"],
    "snapshot_date": ["snapshot_date", "as_of", "as of", "date", "status date", "week"],
    "percent_complete": ["percent_complete", "% complete", "%complete", "pct", "progress", "percent"],
    "due_date": ["due_date", "due", "finish", "target date", "end date", "baseline finish"],
    "reported_status": ["reported_status", "status", "rag", "health"],
}

DATE_FORMATS = ("%Y-%m-%d", "%d/%m/%Y", "%m/%d/%Y", "%d-%b-%Y", "%Y/%m/%d", "%d.%m.%Y")


def parse_date(value: str) -> date:
    value = (value or "").strip()
    if not value:
        raise ValueError("empty date")
    # Accept ISO datetimes too (2026-11-02T09:00:00)
    if "T" in value:
        value = value.split("T", 1)[0]
    for fmt in DATE_FORMATS:
        try:
            return datetime.strptime(value, fmt).date()
        except ValueError:
            continue
    raise ValueError(f"unrecognised date: {value!r}")


def parse_pct(value: str) -> float:
    value = (value or "").strip().rstrip("%").strip()
    if not value:
        return 0.0
    pct = float(value)
    # Some tools export 0-1 fractions instead of 0-100.
    if 0 < pct <= 1 and "." in value:
        pct *= 100
    return max(0.0, min(100.0, pct))


def _resolve_columns(header: Iterable[str]) -> Dict[str, str]:
    lowered = {h.strip().lower(): h for h in header}
    resolved = {}
    for canonical, options in ALIASES.items():
        for opt in options:
            if opt in lowered:
                resolved[canonical] = lowered[opt]
                break
    missing = [c for c in ("task_id", "snapshot_date", "percent_complete") if c not in resolved]
    if missing:
        raise ValueError(f"CSV is missing required column(s): {', '.join(missing)}")
    return resolved


@dataclass
class Task:
    task_id: str
    task_name: str = ""
    workstream: str = ""
    owner_role: str = ""
    due_date: Optional[date] = None
    history: List[tuple] = field(default_factory=list)  # (date, pct, reported_status)

    def series_until(self, as_of: date) -> List[tuple]:
        return sorted((h for h in self.history if h[0] <= as_of), key=lambda h: h[0])


def load_snapshots(path: str) -> Dict[str, Task]:
    with open(path, newline="", encoding="utf-8-sig") as fh:
        reader = csv.DictReader(fh)
        cols = _resolve_columns(reader.fieldnames or [])
        return load_rows(reader, cols)


def load_rows(rows: Iterable[dict], cols: Optional[Dict[str, str]] = None) -> Dict[str, Task]:
    tasks: Dict[str, Task] = {}
    for row in rows:
        if cols is None:
            cols = _resolve_columns(row.keys())
        get = lambda key: (row.get(cols[key], "") if key in cols else "") or ""
        tid = get("task_id").strip()
        if not tid:
            continue
        task = tasks.setdefault(tid, Task(task_id=tid))
        task.task_name = get("task_name").strip() or task.task_name
        task.workstream = get("workstream").strip() or task.workstream
        task.owner_role = get("owner_role").strip() or task.owner_role
        due = get("due_date").strip()
        if due:
            task.due_date = parse_date(due)
        task.history.append((parse_date(get("snapshot_date")), parse_pct(get("percent_complete")),
                             get("reported_status").strip()))
    return tasks


@dataclass
class Config:
    stall_floor: float = 70.0      # only call it "stuck" once a task claims at least this much
    window_days: int = 21          # how far back to look for real movement
    min_gain: float = 5.0          # less than this many points over the window = stuck
    slip_tolerance_days: int = 14  # projected finish this far past due = at risk
    min_points: int = 3            # need this many snapshots before judging


@dataclass
class Finding:
    task: Task
    as_of: date
    pct: float
    gain_in_window: float
    velocity_per_week: float
    projected_finish: Optional[date]
    slip_days: Optional[int]
    flag: str          # DONE, STALLED, AT RISK, OK, TOO NEW
    reason: str
    reported_status: str


def _pct_at(series: List[tuple], day: date) -> float:
    """Percent complete as known on `day` (last snapshot on or before it)."""
    value = series[0][1]
    for d, pct, _ in series:
        if d <= day:
            value = pct
        else:
            break
    return value


def assess(task: Task, as_of: date, cfg: Config = Config()) -> Finding:
    series = task.series_until(as_of)
    if not series:
        return Finding(task, as_of, 0.0, 0.0, 0.0, None, None, "TOO NEW", "no snapshots yet", "")
    last_day, pct, status = series[-1]
    if pct >= 100:
        return Finding(task, as_of, pct, 0.0, 0.0, last_day, None, "DONE", "complete", status)
    if len(series) < cfg.min_points:
        return Finding(task, as_of, pct, 0.0, 0.0, None, None, "TOO NEW",
                       f"only {len(series)} snapshot(s)", status)

    window_start = last_day - timedelta(days=cfg.window_days)
    # Don't count weeks before work began; a task that started 10 days ago
    # should be judged on 10 days of pace, not 21.
    first_moving = next((i for i, (_, p, _) in enumerate(series) if p > 0), 0)
    began = series[max(0, first_moving - 1)][0]  # last snapshot still at 0%
    if began > window_start:
        window_start = began
    base = _pct_at(series, window_start)
    gain = pct - base
    span_weeks = max((last_day - window_start).days / 7.0, 1e-9)
    velocity = gain / span_weeks

    projected = None
    if velocity > 0.01:
        weeks_left = (100.0 - pct) / velocity
        projected = last_day + timedelta(days=round(weeks_left * 7))
    slip = (projected - task.due_date).days if (projected and task.due_date) else None

    if pct >= cfg.stall_floor and gain < cfg.min_gain:
        flag = "STALLED"
        reason = (f"sitting at {pct:.0f}% and moved {gain:+.0f} pts in the last "
                  f"{(last_day - window_start).days} days")
    elif task.due_date and projected is None:
        flag = "AT RISK"
        reason = f"no forward movement in {(last_day - window_start).days} days"
    elif slip is not None and slip > cfg.slip_tolerance_days:
        flag = "AT RISK"
        reason = f"at {velocity:.1f} pts/week it lands {slip} days after due"
    else:
        flag = "OK"
        reason = "moving at a pace that meets the due date" if task.due_date else "moving"
    return Finding(task, as_of, pct, gain, velocity, projected, slip, flag, reason, status)


def latest_date(tasks: Dict[str, Task]) -> date:
    return max(h[0] for t in tasks.values() for h in t.history)


def analyse(tasks: Dict[str, Task], as_of: Optional[date] = None, cfg: Config = Config()) -> List[Finding]:
    as_of = as_of or latest_date(tasks)
    order = {"STALLED": 0, "AT RISK": 1, "OK": 2, "TOO NEW": 3, "DONE": 4}
    findings = [assess(t, as_of, cfg) for t in tasks.values()]
    findings.sort(key=lambda f: (order[f.flag], -(f.slip_days or 0), -f.pct, f.task.task_id))
    return findings


def program_summary(findings: List[Finding]) -> dict:
    """Reported % vs the 0/100 rule (only finished work counts)."""
    if not findings:
        return {"tasks": 0}
    reported = statistics.mean(f.pct for f in findings)
    done_only = 100.0 * sum(1 for f in findings if f.flag == "DONE") / len(findings)
    flagged = [f for f in findings if f.flag in ("STALLED", "AT RISK")]
    green_but_flagged = [f for f in flagged if f.reported_status.lower() in ("green", "g", "on track")]
    counts: Dict[str, int] = {}
    for f in findings:
        counts[f.flag] = counts.get(f.flag, 0) + 1
    return {
        "tasks": len(findings),
        "reported_pct": round(reported, 1),
        "done_only_pct": round(done_only, 1),
        "counts": counts,
        "flagged": len(flagged),
        "flagged_reported_green": len(green_but_flagged),
        "stuck_80_plus": sum(1 for f in findings if f.flag == "STALLED" and f.pct >= 80),
    }


def load_actuals(path: str) -> Dict[str, date]:
    out = {}
    with open(path, newline="", encoding="utf-8-sig") as fh:
        for row in csv.DictReader(fh):
            tid = (row.get("task_id") or "").strip()
            fin = (row.get("actual_finish") or "").strip()
            if tid and fin:
                out[tid] = parse_date(fin)
    return out


def evaluate(findings: List[Finding], actuals: Dict[str, date], slip_threshold_days: int = 14) -> dict:
    """Compare flags raised on as_of with what actually happened later."""
    open_findings = [f for f in findings if f.flag != "DONE" and f.task.due_date and f.task.task_id in actuals]
    slipped = {f.task.task_id for f in open_findings
               if (actuals[f.task.task_id] - f.task.due_date).days >= slip_threshold_days}
    flagged = {f.task.task_id for f in open_findings if f.flag in ("STALLED", "AT RISK")}
    caught = slipped & flagged
    false_alarms = flagged - slipped
    lead_weeks = [((f.task.due_date - f.as_of).days / 7.0) for f in open_findings if f.task.task_id in caught]
    green_caught = [f for f in open_findings if f.task.task_id in caught
                    and f.reported_status.lower() in ("green", "g", "on track")]
    return {
        "open_tasks": len(open_findings),
        "slipped": len(slipped),
        "caught": len(caught),
        "missed": sorted(slipped - flagged),
        "false_alarms": len(false_alarms),
        "healthy": len(open_findings) - len(slipped),
        "avg_weeks_before_due": round(statistics.mean(lead_weeks), 1) if lead_weeks else 0.0,
        "min_weeks_before_due": round(min(lead_weeks), 1) if lead_weeks else 0.0,
        "caught_while_green": len(green_caught),
    }
