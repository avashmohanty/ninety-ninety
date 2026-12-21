import contextlib
import io
import os
import tempfile
import unittest
from datetime import date, timedelta

from ninety_ninety import cli
from ninety_ninety.core import (Config, Task, analyse, assess, evaluate, load_rows, load_snapshots,
                                parse_date, parse_pct, program_summary)
from ninety_ninety.report import to_html, to_markdown, write_all

HERE = os.path.dirname(__file__)
SAMPLE = os.path.join(HERE, "..", "sample_data")
D0 = date(2026, 1, 5)


def make_task(pcts, due_weeks=6, tid="T-1", status="Green"):
    t = Task(task_id=tid, task_name="demo", due_date=D0 + timedelta(weeks=due_weeks))
    for i, p in enumerate(pcts):
        t.history.append((D0 + timedelta(weeks=i), float(p), status))
    return t


class ParsingTests(unittest.TestCase):
    def test_dates_in_common_formats(self):
        self.assertEqual(parse_date("2026-11-02"), date(2026, 11, 2))
        self.assertEqual(parse_date("2026-11-02T09:30:00Z"), date(2026, 11, 2))
        self.assertEqual(parse_date("02-Nov-2026"), date(2026, 11, 2))

    def test_bad_date_raises(self):
        with self.assertRaises(ValueError):
            parse_date("next tuesday")

    def test_percent_formats(self):
        self.assertEqual(parse_pct("85%"), 85.0)
        self.assertEqual(parse_pct("0.85"), 85.0)   # fraction exports
        self.assertEqual(parse_pct("140"), 100.0)   # clamp
        self.assertEqual(parse_pct(""), 0.0)

    def test_column_aliases_from_other_tools(self):
        rows = [{"Key": "ABC-1", "Summary": "x", "Status Date": "2026-01-05", "% Complete": "10", "Finish": "2026-02-01"}]
        tasks = load_rows(rows)
        self.assertIn("ABC-1", tasks)
        self.assertEqual(tasks["ABC-1"].due_date, date(2026, 2, 1))

    def test_missing_required_column(self):
        with self.assertRaises(ValueError):
            load_rows([{"Summary": "no id here", "date": "2026-01-01"}])


class AssessTests(unittest.TestCase):
    def test_stuck_at_ninety_is_stalled(self):
        f = assess(make_task([40, 70, 88, 90, 90, 91, 91]), D0 + timedelta(weeks=6))
        self.assertEqual(f.flag, "STALLED")

    def test_steady_task_is_ok(self):
        f = assess(make_task([10, 25, 40, 55, 70, 85], due_weeks=7), D0 + timedelta(weeks=5))
        self.assertEqual(f.flag, "OK")

    def test_slow_task_is_at_risk(self):
        f = assess(make_task([5, 8, 11, 14, 17, 20], due_weeks=7), D0 + timedelta(weeks=5))
        self.assertEqual(f.flag, "AT RISK")
        self.assertGreater(f.slip_days, 14)

    def test_low_percent_plateau_is_at_risk_not_stalled(self):
        f = assess(make_task([10, 30, 40, 40, 40, 40]), D0 + timedelta(weeks=5))
        self.assertEqual(f.flag, "AT RISK")
        self.assertIsNone(f.projected_finish)

    def test_done_and_too_new(self):
        self.assertEqual(assess(make_task([50, 100]), D0 + timedelta(weeks=1)).flag, "DONE")
        self.assertEqual(assess(make_task([10, 20]), D0 + timedelta(weeks=1)).flag, "TOO NEW")

    def test_as_of_ignores_future_snapshots(self):
        t = make_task([40, 70, 88, 90, 90, 91, 100])
        self.assertEqual(assess(t, D0 + timedelta(weeks=5)).flag, "STALLED")
        self.assertEqual(assess(t, D0 + timedelta(weeks=6)).flag, "DONE")

    def test_recent_start_not_penalised_for_idle_weeks(self):
        # Sat at 0% for weeks, then started and is moving fast.
        f = assess(make_task([0, 0, 0, 0, 20, 40], due_weeks=9), D0 + timedelta(weeks=5))
        self.assertEqual(f.flag, "OK")

    def test_thresholds_are_configurable(self):
        t = make_task([40, 70, 75, 76, 77, 78])
        self.assertEqual(assess(t, D0 + timedelta(weeks=5), Config(stall_floor=80)).flag, "AT RISK")
        self.assertEqual(assess(t, D0 + timedelta(weeks=5), Config(stall_floor=70)).flag, "STALLED")


class SummaryAndEvalTests(unittest.TestCase):
    def test_program_summary_counts_green_flags(self):
        tasks = {"A": make_task([40, 70, 88, 90, 90, 91], tid="A"),
                 "B": make_task([50, 100, 100, 100, 100, 100], tid="B")}
        s = program_summary(analyse(tasks, D0 + timedelta(weeks=5)))
        self.assertEqual(s["done_only_pct"], 50.0)
        self.assertEqual(s["flagged_reported_green"], 1)

    def test_evaluate_scores_hits_and_false_alarms(self):
        a = make_task([40, 70, 88, 90, 90, 91], tid="A")
        b = make_task([10, 25, 40, 55, 70, 85], tid="B", due_weeks=7)
        findings = analyse({"A": a, "B": b}, D0 + timedelta(weeks=5))
        actuals = {"A": a.due_date + timedelta(days=30), "B": b.due_date}
        r = evaluate(findings, actuals)
        self.assertEqual((r["slipped"], r["caught"], r["false_alarms"]), (1, 1, 0))


class SampleDataTests(unittest.TestCase):
    """Locks in the measured result quoted in the README."""

    def test_measured_result_on_sample_data(self):
        out = io.StringIO()
        with contextlib.redirect_stdout(out):
            cli.main(["evaluate", "--snapshots", os.path.join(SAMPLE, "snapshots.csv"),
                      "--actuals", os.path.join(SAMPLE, "actuals.csv")])
        text = out.getvalue()
        self.assertIn("Flagged 14/14 tasks that later slipped 14+ days", text)
        self.assertIn("False alarms: 3 of 34", text)

    def test_reports_are_written(self):
        tasks = load_snapshots(os.path.join(SAMPLE, "snapshots.csv"))
        findings = analyse(tasks)
        with tempfile.TemporaryDirectory() as tmp:
            paths = write_all(findings, date(2026, 11, 2), tmp)
            for p in paths:
                self.assertTrue(os.path.getsize(p) > 200, p)
        self.assertIn("Created by Avash Mohanty", to_markdown(findings, date(2026, 11, 2)))
        self.assertIn("<table>", to_html(findings, date(2026, 11, 2)))


if __name__ == "__main__":
    unittest.main()
