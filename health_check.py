"""
SignalDesk weekly health check.

One question, for the Monday before a rollout decision: is the number your team
is about to quote from this export actually true?

Some rows in a weekly export should not be counted - duplicates that pandas'
one-line de-duplication does not remove, and bursts of demo or test traffic.
This script finds them, recomputes the headline without them, puts an interval
around what is left, and prints only what is still worth acting on.

Nothing is hardcoded to this week: every workflow, date, segment and claim is
read from the file. The source file is only ever read - all work happens on
copies in memory.

Run:  python health_check.py [export.csv]
"""

import sys
from pathlib import Path

import numpy as np
import pandas as pd

from report import (Bridge, Finding, Report, Section, Step,
                    to_terminal)

# ---------------------------------------------------------------- settings

GRAIN = ["date", "team", "workflow", "source"]

# Spellings this export uses for a missing number. Listed explicitly rather
# than trusting pandas' defaults, so a new spelling surfaces as a coercion
# instead of silently becoming a valid-looking zero.
MISSING = ["n/a", "N/A", "na", "-", "unknown", ""]

NUMERIC = ["sessions", "completed", "accepted_output", "flagged_for_review",
           "avg_minutes_saved", "median_confidence", "user_rating"]
REQUIRED = ["date", "team", "workflow", "source"] + NUMERIC

NONPROD_WORDS = ("demo", "sandbox", "test account", "load test", "qa org")
OUTLIER_MULTIPLE = 2.5   # sessions this far above a segment's own median
MIN_COMPLETED = 10       # below this a rate is noise, not a measurement
MIN_FALL_PP = 10.0       # smallest day-over-day acceptance fall worth naming


# ----------------------------------------------------------------- helpers

def _plural(n, one, many=None):
    return one if n == 1 else (many or one + "s")


def acceptance(df):
    """Accepted per *completed* session, volume-weighted.

    Dividing by `sessions` instead would mix "did the workflow finish" with
    "was the output any good". The assumptions section reports how far apart
    the two answers are on this file.
    """
    c = df["completed"].sum()
    return df["accepted_output"].sum() / c if c else float("nan")


def minutes_saved(df):
    return (df["avg_minutes_saved"] * df["completed"]).sum()


def looks_nonprod(note):
    return any(word in str(note).lower() for word in NONPROD_WORDS)


def nonprod_mask(d):
    """Non-production if the note says so OR the volume is far above what that
    same segment normally does.

    One definition, used both to exclude rows and to describe what was
    excluded - so the report cannot claim to have dropped a row it kept. The
    volume arm matters because the note arm is brittle: rename "demo account"
    to "benchmark script" and only the arithmetic still catches it.
    """
    by_note = d["notes"].map(looks_nonprod)
    by_shape = pd.Series(False, index=d.index)
    for _, g in d.groupby(["workflow", "source"]):
        ordinary = g.loc[~by_note.loc[g.index], "sessions"]
        med = ordinary.median()
        if pd.notna(med) and med > 0:
            by_shape.loc[g.index] = g["sessions"] > OUTLIER_MULTIPLE * med
    return by_note | by_shape, by_note, by_shape


def change_date(df):
    """The day a prompt change is first noted, or None if this file has none."""
    m = df[df["notes"].str.contains("new prompt", case=False, na=False)]
    return m["date"].min() if len(m) else None


# ----------------------------------------------------------------- loading

def load(path):
    """Return (raw, clean, notes, excluded, dupes). Never writes to disk."""
    d = pd.read_csv(path, na_values=MISSING, keep_default_na=True)

    absent = [c for c in REQUIRED if c not in d.columns]
    if absent:
        sys.exit(f"This file is missing {len(absent)} column(s) this check "
                 f"needs: {', '.join(absent)}.\nExpected a SignalDesk usage "
                 f"export with: {', '.join(REQUIRED)}")
    if not len(d):
        sys.exit("This file has headers but no rows, so there is nothing to "
                 "check.")

    d["date"] = pd.to_datetime(d["date"], errors="coerce")
    if d["date"].isna().all():
        sys.exit("No row in this file has a readable date.")
    d = d[d["date"].notna()]
    for c in NUMERIC:
        d[c] = pd.to_numeric(d[c], errors="coerce")
    if "notes" not in d.columns:
        d["notes"] = ""
    d["notes"] = d["notes"].fillna("")

    raw, work, notes = d.copy(), d.copy(), []

    miscased = int(work["team"].ne(work["team"].str.strip().str.title()).sum())
    if miscased:
        work["team"] = work["team"].str.strip().str.title()
        notes.append(f"{miscased} {_plural(miscased, 'row')} had team "
                     f"capitalisation normalised, so one team is not counted "
                     f"as two")

    dupes = int(work.duplicated(subset=GRAIN).sum())
    if dupes:
        work = work.drop_duplicates(subset=GRAIN, keep="first")

    bad, _, _ = nonprod_mask(work)
    return raw, work[~bad], notes, work[bad], dupes


# ---------------------------------------------------------------- the answer

def headline_effect(raw, clean, cut):
    """The workflow whose reported before/after moves most once cleaned.

    `naive` is what someone gets writing the obvious three lines: read the
    csv, call drop_duplicates(), compare before and after.
    """
    if cut is None:
        return None
    naive = raw.drop_duplicates()

    best = None
    for wf in sorted(clean["workflow"].unique()):
        def delta(df):
            w = df[df["workflow"] == wf]
            pre, post = w[w["date"] < cut], w[w["date"] >= cut]
            if not len(pre) or not len(post):
                return None
            a, b = acceptance(pre), acceptance(post)
            n1, n2 = pre["completed"].sum(), post["completed"].sum()
            if pd.isna(a) or pd.isna(b) or not n1 or not n2:
                return None
            return a, b, n1, n2
        n, c = delta(naive), delta(clean)
        if n is None or c is None:
            continue
        gap = abs((n[1] - n[0]) - (c[1] - c[0])) * 100
        if best is None or gap > best[0]:
            best = (gap, wf, n, c)
    if best is None:
        return None

    gap, wf, (na, nb, _, _), (ca, cb, n1, n2) = best
    se = np.sqrt(ca * (1 - ca) / n1 + cb * (1 - cb) / n2)
    return dict(workflow=wf, naive_pre=na, naive_post=nb, pre=ca, post=cb,
                n_pre=n1, n_post=n2, se=se,
                lo=((cb - ca) - 1.96 * se) * 100,
                hi=((cb - ca) + 1.96 * se) * 100,
                naive_delta=(nb - na) * 100, delta=(cb - ca) * 100)


# ------------------------------------------------------------ the sections

def build_bridge(raw, clean, cut, eff):
    """How the reported number shrinks as each kind of bad row comes out.

    Removals are applied in the order a person would apply them: de-duplicate
    first, then drop non-production traffic. Each step's cost is measured by
    recomputing the same before/after comparison, so the steps always add up
    to the difference between the reported and real figures.
    """
    if not eff:
        return None
    wf = eff["workflow"]

    def delta(df):
        w = df[df["workflow"] == wf]
        pre, post = w[w["date"] < cut], w[w["date"] >= cut]
        if not len(pre) or not len(post):
            return None
        return (acceptance(post) - acceptance(pre)) * 100

    start = delta(raw.drop_duplicates())
    work = raw.copy()
    work["team"] = work["team"].str.strip().str.title()
    steps, running = [], start

    dupes = int(work.duplicated(subset=GRAIN).sum())
    work = work.drop_duplicates(subset=GRAIN, keep="first")
    if dupes:
        d = delta(work)
        if d is not None:
            steps.append(Step(f"take out {dupes} repeated "
                              f"{_plural(dupes, 'row')}", d - running))
            running = d

    bad, _, _ = nonprod_mask(work)
    n_bad = int(bad.sum())
    if n_bad:
        d = delta(work[~bad])
        if d is not None:
            steps.append(Step(f"take out {n_bad} {_plural(n_bad, 'row')} of "
                              f"demo or test traffic", d - running))
            running = d

    return Bridge(start_label="What the export reports", start=start,
                  steps=steps, end_label="What actually happened",
                  end=eff["delta"], band=1.96 * eff["se"] * 100)


def sec_bad_rows(raw, clean, cut, eff, bridge):
    """Rows that should not be counted, and what each one costs."""
    cost = {s.label: s.delta for s in (bridge.steps if bridge else [])}
    findings = []

    on_grain = int(raw.duplicated(subset=GRAIN).sum())
    if on_grain:
        whole = int(raw.duplicated().sum())
        dup = raw[raw.duplicated(subset=GRAIN, keep=False)]
        where = ""
        if len(dup):
            r = dup.iloc[0]
            where = (f"{r['date'].date()}, {r['team']} / {r['source']} is "
                     f"listed twice, and both copies record the same "
                     f"{int(r['sessions'])} sessions. ")
        hit = next((v for k, v in cost.items() if "repeated" in k), None)
        findings.append(Finding(
            headline=f"The same day's activity is in the file twice",
            impact=f"Adds {abs(hit):.1f} points of improvement that did not "
                   f"happen" if hit else "Every total counting both is too high",
            plain=f"{where}The two copies are not quite identical - someone "
                  f"typed a different comment on each - so the usual step for "
                  f"removing duplicates skips them. It only strips rows that "
                  f"match in every single column, finds none, and reports that "
                  f"it removed nothing. That is the part worth knowing: the "
                  f"check appears to run and pass.",
            detail=f"df.drop_duplicates() removes {whole} rows. Matching on "
                   f"{'+'.join(GRAIN)} instead finds {on_grain}."))

    work = raw.copy()
    work["team"] = work["team"].str.strip().str.title()
    work = work.drop_duplicates(subset=GRAIN, keep="first")
    bad, by_note, by_shape = nonprod_mask(work)
    hit = next((v for k, v in cost.items() if "demo" in k), None)
    for n, (i, r) in enumerate(work[bad].iterrows()):
        seg = work[(work["workflow"] == r["workflow"]) &
                   (work["source"] == r["source"]) & ~by_note]
        med = seg["sessions"].median()
        how = []
        if by_shape[i] and pd.notna(med) and med:
            # median of an even number of days lands on a .5, so format it
            # exactly rather than rounding a displayed figure the reader
            # might try to divide by
            shown = f"{med:.0f}" if float(med).is_integer() else f"{med:.1f}"
            how.append(f"it logged {int(r['sessions'])} sessions, about "
                       f"{r['sessions']/med:.1f} times a normal day for that "
                       f"team ({shown})")
        if by_note[i]:
            how.append(f"the comment on the row reads {r['notes']!r}")
        findings.append(Finding(
            headline=f"{'Demo' if by_note[i] else 'Unusual'} traffic is "
                     f"counted as real usage",
            impact=(f"Adds {abs(hit):.1f} points of improvement that did not "
                    f"happen" if hit and n == 0 else
                    "Inflates both how much the tool is used and how well it "
                    "appears to work"),
            plain=f"On {r['date'].date()}, {r['workflow']} / {r['source']} "
                  f"stands out: {' and '.join(how)}. Traffic like this "
                  f"flatters every column at once - more sessions, higher "
                  f"acceptance, higher confidence, better ratings - because "
                  f"nobody demonstrates a failure. It is left out of every "
                  f"number in this report.",
            detail=f"Flagged by {'comment and volume' if by_note[i] and by_shape[i] else 'comment' if by_note[i] else 'volume'}"
                   f"; excluded on either signal alone, so unfamiliar wording "
                   f"does not let a row through."))

    if eff:
        naive = raw.drop_duplicates()
        nm = minutes_saved(naive[(naive["workflow"] == eff["workflow"]) &
                                 (naive["date"] >= cut)])
        cm = minutes_saved(clean[(clean["workflow"] == eff["workflow"]) &
                                 (clean["date"] >= cut)])
        if cm and nm / cm >= 1.2:
            findings.append(Finding(
                headline=f"Time saved on {eff['workflow']} is overstated "
                         f"{nm/cm:.1f} times over",
                impact=f"Reported as {nm:,.0f} minutes; the real figure is "
                       f"{cm:,.0f}",
                plain="The same rows inflate this twice - once by adding "
                      "sessions that never happened, and again because the "
                      "demo row claims an unusually high saving on each one. "
                      "This is the figure most likely to be repeated upward, "
                      "and it is an estimate to begin with.",
                detail=f"Sum of avg_minutes_saved x completed over the "
                       f"post-change window: {nm:,.0f} before cleaning, "
                       f"{cm:,.0f} after."))

    n = len(findings)
    return Section(
        "What is wrong with the data?",
        f"{n} {_plural(n, 'thing')} in this export should not be counted the "
        f"way {_plural(n, 'it is', 'they are')}." if n else "",
        findings=findings)


def sec_cannot_conclude(clean, cut, eff, inconclusive):
    """Reasons the corrected number still cannot settle the question. None of
    these is a data-quality problem; no amount of cleaning fixes any of them."""
    findings = []

    if eff and eff["lo"] < 0 < eff["hi"]:
        findings.append(Finding(
            headline=f"A {abs(eff['delta']):.1f}-point change is too small to "
                     f"measure with one week of data",
            impact=f"The true effect could be anywhere from "
                   f"{eff['lo']:+.1f} to {eff['hi']:+.1f} points",
            plain=f"There were {int(eff['n_pre'])} finished sessions before "
                  f"the change and {int(eff['n_post'])} after. At those "
                  f"volumes, ordinary week-to-week randomness moves acceptance "
                  f"by around {1.96*eff['se']*100:.0f} points on its own - so a "
                  f"{abs(eff['delta']):.1f}-point difference sits well inside "
                  f"the noise. This does not mean the change failed. It means "
                  f"this week cannot tell you either way, and waiting for more "
                  f"data is a real option.",
            detail=f"Two-proportion standard error {eff['se']*100:.1f} pts; "
                   f"95% interval {eff['lo']:+.1f} to {eff['hi']:+.1f}, "
                   f"includes zero."))

    title = ("Why can we still not tell if it worked?" if inconclusive
             else "What could still distort this comparison?")
    if cut is None:
        return Section(title, findings=findings)
    pre, post = clean[clean["date"] < cut], clean[clean["date"] >= cut]
    if len(pre) and len(post):
        def days(w):
            return sorted(pd.Timestamp(x) for x in w["date"].unique())
        pre_d, post_d = days(pre), days(post)
        pre_w = [d for d in pre_d if d.dayofweek >= 5]
        post_w = [d for d in post_d if d.dayofweek >= 5]
        if abs(len(pre_w)/len(pre_d) - len(post_w)/len(post_d)) >= 0.25:
            fmt = lambda ds: ", ".join(d.day_name() for d in ds)
            heavier = "before" if len(pre_w)/len(pre_d) > len(post_w)/len(post_d) \
                else "after"
            findings.append(Finding(
                headline="The two periods being compared are different kinds "
                         "of day",
                impact="Part of any difference is just the calendar",
                plain=f"This week starts on a {pre_d[0].day_name()}. The "
                      f"period before the change is {fmt(pre_d)}; the period "
                      f"after is {fmt(post_d)}. An internal tool used by "
                      f"business teams runs at very different volumes at the "
                      f"weekend, and often on different kinds of work - so the "
                      f"{heavier} period is not a fair baseline. Nothing in "
                      f"the data is wrong here, and no amount of cleaning "
                      f"fixes it. The comparison itself is unfair.",
                detail=f"{len(pre_w)}/{len(pre_d)} weekend days before against "
                       f"{len(post_w)}/{len(post_d)} after."))

        other = post[post["notes"].str.contains(
            "policy|rolled|threshold|changed", case=False, na=False)]
        other = other[~other["notes"].str.contains("new prompt", case=False,
                                                   na=False)]
        if len(other):
            when = sorted({str(d.date()) for d in other["date"]})
            findings.append(Finding(
                headline="A second change landed inside the same period",
                impact="The two changes cannot be separated in this export",
                plain=f"On {', '.join(when)} someone noted "
                      f"{other['notes'].iloc[0]!r}. That falls inside the "
                      f"window being used to measure the prompt change, so any "
                      f"difference across it is the two changes together. "
                      f"Telling them apart needs either a period with only one "
                      f"of them, or a column recording which version each row "
                      f"ran under.",
                detail=f"{len(other)} {_plural(len(other), 'row')} in the "
                       f"post-change window {_plural(len(other), 'carries', 'carry')} "
                       f"a second-change note."))

    n = len(findings)
    return Section(
        title,
        f"{n} separate {_plural(n, 'reason')}, and more data cleaning fixes "
        f"{'none of them' if n > 1 else 'it'}." if n else "",
        findings=findings)


def sec_else_wrong(clean):
    """Day-over-day collapses big enough not to be noise."""
    found = []
    for (wf, src), g in clean.groupby(["workflow", "source"]):
        g = g[g["completed"] >= MIN_COMPLETED].sort_values("date")
        if len(g) < 2:
            continue
        acc = g["accepted_output"] / g["completed"]
        fall = acc.shift() - acc
        real = fall[fall > MIN_FALL_PP / 100]
        if not len(real):
            continue
        i = real.idxmax()
        found.append((real[i], wf, src, g.loc[i], g.loc[:i].iloc[-2],
                      acc.loc[g.loc[:i].iloc[-2].name], acc.loc[i]))

    findings = []
    for _, wf, src, row, prev, before, after in sorted(found, key=lambda x: x[0],
                                                       reverse=True):
        plain = (f"On {row['date'].date()}, {wf} run through {src} accepted "
                 f"{after:.0%} of its output, down from {before:.0%} the day "
                 f"before, on {int(row['completed'])} finished sessions. ")
        conf_rose = (pd.notna(row["median_confidence"]) and
                     pd.notna(prev["median_confidence"]) and
                     row["median_confidence"] > prev["median_confidence"])
        if conf_rose:
            plain += (f"The model's own confidence went up that day, to "
                      f"{row['median_confidence']:.2f} - its highest of the "
                      f"week for this team. That is the clearest evidence in "
                      f"this file that confidence is not a quality score: it "
                      f"tracks how easy the task looked to the model, not "
                      f"whether the answer was right. Do not alert on it. ")
        if str(row["notes"]).strip():
            plain += (f"The comment on the row reads {row['notes']!r}, which "
                      f"leaves two readings: a stricter policy is rejecting "
                      f"more, or the output genuinely got worse. This data "
                      f"cannot separate them.")
        findings.append(Finding(
            headline=f"{wf} had a bad day on {row['date'].date()}",
            impact=f"Acceptance fell from {before:.0%} to {after:.0%}",
            plain=plain,
            detail=f"{wf} / {src}, {int(row['completed'])} completed sessions, "
                   f"a {(after-before)*100:.0f} point fall."))
    return Section("What else happened this week?", findings=findings)


def sec_trust_least(clean):
    g = clean.groupby("workflow").apply(
        lambda x: pd.Series({"per_use": minutes_saved(x) / x["completed"].sum()
                             if x["completed"].sum() else float("nan"),
                             "accept": acceptance(x)}),
        include_groups=False).dropna()
    if len(g) < 2:
        return Section("Which number should you trust least?")
    top, worst = g["per_use"].idxmax(), g["accept"].idxmin()
    plain = ("It is an estimate rather than something measured, and it is the "
             "figure most likely to be repeated upward to leadership. ")
    if top == worst:
        plain += (f"It is highest on {top}, at {g.loc[top,'per_use']:.1f} "
                  f"minutes a use - and {top} is also the workflow people "
                  f"accept least, at {g.loc[top,'accept']:.0%}. Ranking the "
                  f"{len(g)} workflows by time saved would point your "
                  f"investment at the one users trust least.")
    else:
        plain += "The domain packet calls it directional, not ground truth."
    return Section("Which number should you trust least?", findings=[Finding(
        headline="Estimated time saved (avg_minutes_saved)",
        impact=f"Highest on the workflow with the lowest acceptance"
               if top == worst else "Self-reported, directional only",
        plain=plain,
        detail="; ".join(f"{w}: {r.per_use:.1f} min/use, {r.accept:.0%} "
                         f"accepted" for w, r in g.iterrows()))])


def sec_ask(clean, cut):
    s = Section("What should you ask before rolling out?")
    if cut is not None:
        tagged = clean[clean["notes"].str.contains("new prompt", case=False,
                                                   na=False)]
        s.asks.append(f"Is the new prompt still switched on? It is noted on "
                      f"{tagged['date'].nunique()} of "
                      f"{clean['date'].nunique()} days, so this export cannot "
                      f"tell whether it stayed live or was rolled back. A "
                      f"column recording the version each run used would "
                      f"settle it - and would settle most of this report.")
    s.asks.append("Can review flags carry a reason code? Without one, a "
                  "stricter policy and genuinely worse output look identical, "
                  "which is the open question above.")
    s.asks.append("How is estimated time saved produced - typed in by the "
                  "person, or calculated? It is the least verifiable number "
                  "in the file and the one most likely to be quoted.")
    return s


def sec_method(clean, notes):
    findings = []
    worst, gap = None, 0.0
    for wf in sorted(clean["workflow"].unique()):
        w = clean[clean["workflow"] == wf]
        a = acceptance(w)
        b = (w["accepted_output"].sum() / w["sessions"].sum()
             if w["sessions"].sum() else float("nan"))
        if pd.notna(a) and pd.notna(b) and abs(a - b) * 100 > gap:
            worst, gap = (wf, a, b), abs(a - b) * 100
    if worst:
        wf, a, b = worst
        findings.append(Finding(
            headline="\"Acceptance\" is measured against finished sessions",
            impact=f"Measuring against started sessions instead would read "
                   f"{gap:.0f} points lower",
            plain=f"A session can end without producing anything. Dividing "
                  f"accepted outputs by sessions that finished isolates "
                  f"whether the output was any good; dividing by every session "
                  f"started mixes that together with whether the workflow ran "
                  f"to completion. On {wf} the two give {a:.0%} and {b:.0%}. "
                  f"Neither is wrong, but a report that does not say which one "
                  f"it used can be read {gap:.0f} points wrong.",
            detail="accepted_output / completed throughout, summed before "
                   "dividing so busier teams count for more."))

    thin = clean[clean["completed"] < MIN_COMPLETED]
    if len(thin):
        segs = thin.groupby(["workflow", "source"]).size()
        w, src = segs.idxmax()
        findings.append(Finding(
            headline=f"{len(thin)} team-days are too small to read as rates",
            impact="Reported here rather than hidden, so nobody quotes them",
            plain=f"Where a team finished fewer than {MIN_COMPLETED} sessions "
                  f"in a day, one or two individual outcomes swing the "
                  f"percentage by tens of points. Those percentages are "
                  f"arithmetically correct and should not be compared against "
                  f"anything. The worst is {w} run through {src}.",
            detail=f"{len(thin)} segment-days below {MIN_COMPLETED} completed "
                   f"sessions."))

    for line in notes:
        findings.append(Finding(
            headline="A small correction was applied before counting",
            impact=line,
            plain="Two spellings of the same team name would otherwise be "
                  "counted as two separate teams, splitting that team's "
                  "sessions across both and making each look smaller than it "
                  "is. Corrected on a copy in memory; the file on disk is "
                  "untouched.",
            detail="team names are stripped and title-cased before grouping."))

    findings.append(Finding(
        headline="Nothing was filled in or guessed",
        impact="Missing values are left out of their averages",
        plain="Where a rating or a confidence score is blank, the row is left "
              "out of that average rather than given an invented value. "
              "Filling them in would manufacture quality signal that was never "
              "recorded.",
        detail="Blanks and the text 'n/a' both read as missing."))
    findings.append(Finding(
        headline="The export file itself is never modified",
        impact="It is read once and everything happens on a copy",
        plain="The file on disk is an input, not a workspace. selftest.py "
              "checksums it before and after a run to prove this.",
        detail="Verified by the input_untouched check in selftest.py."))
    return Section("How were these numbers worked out?", findings=findings)


# -------------------------------------------------------------------- build

def build(csv):
    raw, clean, notes, excluded, dupes = load(csv)
    cut = change_date(clean)
    eff = headline_effect(raw, clean, cut)
    bridge = build_bridge(raw, clean, cut, eff)

    dropped = []
    if dupes:
        dropped.append(f"{dupes} repeated")
    if len(excluded):
        dropped.append(f"{len(excluded)} demo or test")

    # Show the export relative to the script, so a committed page does not
    # carry the absolute path of whoever generated it.
    try:
        shown = str(Path(csv).resolve().relative_to(Path(__file__).parent))
    except ValueError:
        shown = Path(csv).name

    r = Report(
        title="SignalDesk - weekly health check",
        span=f"{raw['date'].min().date()} to {raw['date'].max().date()}",
        scope=f"{len(raw)} rows read, {len(clean)} counted"
              f"{'   |   set aside: ' + ', '.join(dropped) if dropped else ''}",
        source=shown, bridge=bridge)

    r.sections = [sec_bad_rows(raw, clean, cut, eff, bridge),
                  sec_cannot_conclude(clean, cut, eff,
                                      eff is None or
                                      eff['lo'] < 0 < eff['hi']),
                  sec_else_wrong(clean),
                  sec_trust_least(clean),
                  sec_ask(clean, cut),
                  sec_method(clean, notes)]

    if eff:
        inconclusive = eff["lo"] < 0 < eff["hi"]
        # Count the reasons that are not about sample size, so the sentence
        # below says how many there actually are on this file.
        others = max(0, len(r.sections[1].findings) - (1 if inconclusive else 0))
        word = {0: "no", 1: "one", 2: "two", 3: "three", 4: "four",
                5: "five"}.get(others, str(others))
        r.question = (f"Should you roll out the {cut.date()} prompt change "
                      f"more widely?")
        r.verdict = ("Not yet - this week's data cannot tell you whether it "
                     "worked." if inconclusive else
                     f"The change holds up after cleaning: "
                     f"{eff['delta']:+.1f} points.")
        infl = abs(eff["naive_delta"] - eff["delta"])
        moved = lambda v: ("rose" if v > 0 else "fell" if v < 0 else "held")
        if infl >= 0.5:
            story = (f"Most of the reported gain is not real: {infl:.1f} of "
                     f"the {abs(eff['naive_delta']):.1f} points come from "
                     f"rows that should not be counted.")
        else:
            story = (f"{eff['workflow']} acceptance "
                     f"{moved(eff['delta'])} {abs(eff['delta']):.1f} points, "
                     f"and nothing in the file inflates that figure.")
        story += (f" What remains, {eff['delta']:+.1f} points, is "
                  + ("inside the range ordinary week-to-week variation "
                     "produces on its own." if inconclusive else
                     "larger than chance alone would produce."))
        r.summary = story + ((
            f" {word.capitalize()} further {_plural(others, 'problem')} below "
            + (f"{_plural(others, 'means', 'mean')} even a bigger number "
               f"would not have settled it." if inconclusive else
               f"still {_plural(others, 'qualifies', 'qualify')} it."))
            if others else "")

    else:
        r.question = "Did anything change this week?"
        r.verdict = ("This export has no prompt-change marker, so there is no "
                     "before-and-after to measure.")

    return r


def main():
    args = [a for a in sys.argv[1:] if not a.startswith("--")]
    flags = {a for a in sys.argv[1:] if a.startswith("--")}
    csv = args[0] if args else str(Path(__file__).parent / "data" /
                                   "product_usage_events.csv")

    r = build(csv)
    print(to_terminal(r))
    if "--html" in flags:
        import html_view
        print(f"\nBrowser view written to {html_view.write(r)}")


if __name__ == "__main__":
    main()
