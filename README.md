# SignalDesk Weekly Health Check

**Track A** — Fictional Domain Packet.

## What I built

A one-page report, `weekly_read.html`, answering one question: **should you
roll out the new prompt more widely?**

Not yet. The export says acceptance rose **10.2 points**; a duplicate row and
a demo account explain **8.9** of that. What's left, **+1.3**, is inside the
range ordinary variation produces on its own. A bridge chart on the page shows
where the gain goes.

```bash
pip install -r requirements.txt
python health_check.py --html && open weekly_read.html   # the artifact
python health_check.py                                   # plain text
python selftest.py                                        # 4 checks
```

## Who it is for

The SignalDesk PM. Each finding is a headline and its consequence; the
explanation folds away behind a toggle, so the page reads end to end from the
bold lines alone. `health_check.py` without `--html` prints the same content
as plain text for a quick terminal check.

## Data

`data/product_usage_events.csv`, unmodified. Nothing is hardcoded — `selftest.py`
re-runs against a renamed domain.

## Assumptions

Acceptance is accepted ÷ finished sessions, not sessions started — 22 points
apart on this file. Volume-weighted; nothing imputed.

## Issues noticed

- `df.drop_duplicates()` removes **0 rows** — the copies differ only in a
  comment, so the check appears to run and pass.
- The week starts **Saturday**: before is weekend-heavy, after is not.
- A **second change** lands inside the same comparison window.
- On 08-07 acceptance fell 32 points **while model confidence hit its high**.
- Estimated time saved is highest on the workflow people accept least.

## Next

Ask for a per-row prompt version column and flag reason codes.

*Ran over the 90-minute target. Held to it, I'd have shipped the chart and
first section only.*
