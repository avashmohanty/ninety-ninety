# ninety-ninety

![ninety-ninety: catch tasks stuck at 90% before they slip](docs/ninety-ninety-thumbnail.png)

**Catch tasks stuck at "almost done" before they slip.**

There's an old joke in delivery: the first 90% of the work takes 90% of the time, and the last 10% takes the other 90%. Every program has a handful of tasks that hit 85 or 90 percent and then sit there, week after week, still reported Green. `ninety-ninety` reads the percent-complete history you already have and points at them.

## Problem

Percent complete looks like the simplest field in a plan. It's a number, and it goes up. What could go wrong?

Plenty. People estimate the visible part of a task and forget the tail: sign-off, the last integration defect, the data fix nobody owns, the reviewer who is on leave. So a task climbs fast to 90% and then crawls. Each week it moves a point or two. The owner reports it as nearly done because, from where they sit, it is.

Nobody looks at the *trend*. Status meetings look at this week's number. By the time someone notices the task has said "90%" for a month, the due date is close, the downstream team is blocked, and recovery costs real money.

Fixing it by hand is tedious. You'd need to line up every weekly snapshot for every task, check how much each one moved, and do the projection maths. Nobody does that across 60 tasks every Monday.

## Approach

Export snapshots of your plan (one row per task per status date) and run the tool. For each open task it looks at the last three weeks and asks two questions:

1. **Is it stalled?** The task claims at least 70% and has moved less than 5 points in the window.
2. **Will it land on time?** Take the pace over the window and project the finish date. If that lands more than 14 days after the due date, or the task isn't moving at all, it's at risk.

It also reports program completion two ways: the average of reported percentages, and the 0/100 rule from earned value (a task counts only when it's finished). The gap between those two numbers is usually the conversation you need to have.

A few details that matter in practice:

- Weeks before a task started don't count against its pace.
- Column names from Jira, Azure DevOps, MS Project, Smartsheet and Excel are recognised (`Key`, `% Complete`, `Status Date`, `Finish`, and so on).
- Percentages exported as fractions (0.85) are handled.
- Every threshold is a command-line flag.

The output is a Markdown report for your status pack, a CSV for your tracker, and a single HTML page you can open in any browser.

## Measured result

The sample data is a fictional 60-task rollout with nine weekly snapshots (7 Sep to 2 Nov 2026) and a separate file of what actually happened afterwards. Ten tasks were seeded to stall in the high 80s and 90s; four more were simply too slow.

Judged as of 2 Nov 2026, using only data available that day:

> **Flagged 14 of 14 tasks that later slipped two weeks or more, on average 3.5 weeks before their due date. 10 of those 14 were still reported Green.**
> False alarms: 3 of 34 tasks that finished on time. All three had paused for two weeks waiting on a review, then caught up.

The plan said 73.1% complete. Counting only finished work, it was 20.0%.

Reproduce it:

```bash
python -m ninety_ninety evaluate --snapshots sample_data/snapshots.csv --actuals sample_data/actuals.csv
```

```
As of 2026-11-02, 48 open tasks with a due date.
Flagged 14/14 tasks that later slipped 14+ days, on average 3.5 weeks before their due date (earliest warning margin 2.1 weeks).
10 of the caught tasks were still reported Green.
False alarms: 3 of 34 tasks that finished on time.
```

The sample data comes from `scripts/make_sample_data.py` with a fixed seed, so you get the same numbers every time. A unit test locks these figures in.

## Quick start

Needs Python 3.9 or newer. Nothing to install.

```bash
git clone https://github.com/avashmohanty/ninety-ninety.git
cd ninety-ninety

# weekly report from the sample data
python -m ninety_ninety report --snapshots sample_data/snapshots.csv --out out
# -> out/report.md, out/findings.csv, out/report.html

# your own export, judged as of a given date, with tighter thresholds
python -m ninety_ninety report --snapshots my_plan_history.csv --as-of 2026-12-14 \
    --stall-floor 80 --window-days 14 --min-gain 3

# run the tests
python -m unittest discover -s tests
```

**Input format.** One row per task per snapshot. Required: `task_id`, `snapshot_date`, `percent_complete`. Optional: `task_name`, `workstream`, `owner_role`, `due_date`, `reported_status`.

```csv
task_id,task_name,workstream,owner_role,snapshot_date,percent_complete,due_date,reported_status
LRK-147,Document vendor master,Data Migration,Change Lead,2026-10-26,93,2026-12-03,Green
LRK-147,Document vendor master,Data Migration,Change Lead,2026-11-02,95,2026-12-03,Green
```

**Getting snapshots.** If your tool keeps history (Jira, Azure DevOps Analytics, Smartsheet cell history), export it. If not, save a copy of the plan every Monday and stack the copies. After three weeks the tool has enough to work with.

## Who it's for

Program and project managers, PMO leads and delivery heads who own a plan with more than a few dozen tasks. Some places it fits:

- **Health.** A clinical system go-live has "interface validation" at 90% for four weeks. The integration engine vendor is waiting on test messages from a lab system nobody chased. The report surfaces it a month before the go/no-go.
- **Consumer Products.** A seasonal range launch has packaging artwork "nearly approved" across 30 SKUs. Most move. Six stay at 88% because legal review is queued behind another brand. You see those six, not the 30.
- **Automotive & Transport.** A supplier PPAP package sits at 92% while one dimensional report is re-run. The stall shows up before the SOP readiness review, not during it.
- **Freight Operations.** A warehouse system cutover tracks label templates, carrier integrations and dock scheduling. Two carrier connections stall at 90% waiting on certification slots. The report gives you a date you can escalate on.
- **Banking.** A regulatory reporting change has data lineage sign-off "basically done" for six weeks. The 0/100 view shows the plan is far less finished than the status deck says.

## Project layout

```
ninety_ninety/      core logic, report writers, CLI
tests/              unit tests (unittest, also run under pytest)
sample_data/        synthetic snapshots and actuals
scripts/            sample data generator
docs/               README thumbnail (1200x627, also used for social preview)
push_to_github.sh   publish script (bash); push_to_github.ps1 for Windows
```

## License

MIT. See [LICENSE](LICENSE). Use it, change it, ship it inside your PMO toolkit.

---

Created by Avash Mohanty, 2026
