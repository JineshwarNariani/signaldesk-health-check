# SignalDesk Weekly Health Check

**Track A** — Fictional Domain Packet.

## What I built

A CLI answering one question for the Monday before a rollout decision:
**should you roll out the new prompt more widely?**

Not yet. The export says Lead summary acceptance rose **10.2 points**. A
repeated row and a demo account explain **8.9** of those. What's left is
**+1.3** — inside the range ordinary week-to-week variation produces on its
own, and two further problems would have qualified a bigger number too.

```bash
pip install -r requirements.txt
python health_check.py          # the report
python health_check.py --html   # also writes weekly_read.html
python selftest.py              # 4 checks, no network
```

## Who it is for

The SignalDesk PM. Each finding shows a headline and its consequence; the
explanation folds away behind a toggle. A bridge chart shows where the
reported improvement goes.

## Data

`data/product_usage_events.csv`, unmodified. Nothing is hardcoded —
`selftest.py` re-runs the check against a renamed domain.

## Assumptions

Acceptance is accepted ÷ **finished** sessions. Dividing by every session
started mixes "did it run" with "was it good" — 22 points apart. Volume-
weighted; nothing imputed.

## Issues noticed

- `df.drop_duplicates()` removes **0 rows** — the copies differ only in a
  comment field, so the check appears to run and pass.
- The week starts **Saturday**: before Sat/Sun/Mon, after Tue–Fri.
- A **second change** ("review policy changed mid-day") lands inside it.
- On 08-07 acceptance fell 32 points **while model confidence hit its high**.
- Estimated time saved is highest on the workflow users accept least.

## Next

Ask for a per-row prompt version column and flag reason codes.

*Ran over the 90-minute target. Held to it, I'd have shipped the first
section and the chart, and stopped.*
