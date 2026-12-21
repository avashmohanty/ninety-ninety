"""Command line entry point: python -m ninety_ninety <command> ..."""
from __future__ import annotations

import argparse
import sys

from .core import Config, analyse, evaluate, latest_date, load_actuals, load_snapshots, parse_date, program_summary
from .report import write_all


def _add_common(p: argparse.ArgumentParser) -> None:
    p.add_argument("--snapshots", required=True, help="CSV of task percent-complete snapshots")
    p.add_argument("--as-of", help="judge the plan as of this date (default: latest snapshot)")
    p.add_argument("--stall-floor", type=float, default=70.0, help="only flag stalls at or above this %% (default 70)")
    p.add_argument("--window-days", type=int, default=21, help="look-back window for movement (default 21)")
    p.add_argument("--min-gain", type=float, default=5.0, help="points of movement that count as progress (default 5)")
    p.add_argument("--slip-tolerance", type=int, default=14, help="days past due before AT RISK (default 14)")


def _config(a) -> Config:
    return Config(stall_floor=a.stall_floor, window_days=a.window_days, min_gain=a.min_gain,
                  slip_tolerance_days=a.slip_tolerance)


def main(argv=None) -> int:
    parser = argparse.ArgumentParser(prog="ninety_ninety",
                                     description="Find tasks that are 'almost done' and have stopped moving.")
    sub = parser.add_subparsers(dest="command", required=True)

    rp = sub.add_parser("report", help="write report.md, findings.csv and report.html")
    _add_common(rp)
    rp.add_argument("--out", default="out", help="output folder (default ./out)")

    ev = sub.add_parser("evaluate", help="score the flags against what actually happened")
    _add_common(ev)
    ev.add_argument("--actuals", required=True, help="CSV with task_id, actual_finish")
    ev.add_argument("--slip-days", type=int, default=14, help="a slip is this many days late or more (default 14)")

    a = parser.parse_args(argv)
    tasks = load_snapshots(a.snapshots)
    as_of = parse_date(a.as_of) if a.as_of else latest_date(tasks)
    findings = analyse(tasks, as_of, _config(a))

    if a.command == "report":
        paths = write_all(findings, as_of, a.out)
        s = program_summary(findings)
        print(f"As of {as_of}: reported {s['reported_pct']}% complete, finished-work only {s['done_only_pct']}%.")
        print(f"Stalled {s['counts'].get('STALLED', 0)}, at risk {s['counts'].get('AT RISK', 0)}, "
              f"of which {s['flagged_reported_green']} are still reported Green.")
        for p in paths:
            print(f"  wrote {p}")
        return 0

    result = evaluate(findings, load_actuals(a.actuals), a.slip_days)
    print(f"As of {as_of}, {result['open_tasks']} open tasks with a due date.")
    print(f"Flagged {result['caught']}/{result['slipped']} tasks that later slipped {a.slip_days}+ days, "
          f"on average {result['avg_weeks_before_due']} weeks before their due date "
          f"(earliest warning margin {result['min_weeks_before_due']} weeks).")
    print(f"{result['caught_while_green']} of the caught tasks were still reported Green.")
    print(f"False alarms: {result['false_alarms']} of {result['healthy']} tasks that finished on time.")
    if result["missed"]:
        print("Missed: " + ", ".join(result["missed"]))
    return 0


if __name__ == "__main__":
    sys.exit(main())
