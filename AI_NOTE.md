# AI Collaboration Note

## Did you use AI?

Yes — Claude Code, for the whole build.

## How I used it

Profiling the file first: dtypes, duplicate keys under competing definitions,
missing-value spellings, and invariant checks. That last one mattered —
`accepted_output <= completed <= sessions` holds on every row, so the mess here
is in **row identity and comparability**, not impossible values. That ruled out
a class of checks I would otherwise have written.

It also scaffolded the two renderers — `weekly_read.html` (the actual
deliverable: a bridge chart plus one card per finding, headline visible,
explanation behind a toggle) and a plain-text terminal version from the same
data, so the two can never disagree. And it generated stress-test exports: a
renamed legal-ops domain, a clean week, one with more duplicates, one where the
change genuinely worked, unfamiliar note wording. Those found real bugs. Four
survive as `selftest.py`.

## One moment that helped

I asked it to compute the same headline four ways — raw, after
`df.drop_duplicates()`, after deduping on the business key, and after also
excluding demo traffic. That surfaced `drop_duplicates()` being a **no-op on
this file**: 41 rows in, 41 rows out, because the duplicate pair differs in the
free-text `notes` column. That comparison became the whole artifact and
reframed it from "summarise the week" to "the number you are about to quote is
wrong."

## One thing I decided myself

**A check that ran correctly and said nothing.** My first version compared the
last day against the day before. It computed the right answer — naive −7.7
points, corrected −7.1. The correction barely mattered, so the check did not
belong in a report about numbers that mislead. I cut it. The only way to see
that was to print the output and read it.

The same instinct, applied twice more: a lede read "Two rows in this export
should not be counted" — typed by me, not computed, so on a file with three bad
rows it still said "Two". I fixed three more like it. Then I built a week where
the change genuinely *did* work, and four more surfaced: the chart caption
still insisted a +24.7 point move "cannot be told apart from no change." Every
one assumed the shape of the file I developed on. The real lesson is that prose
over computed data breaks wherever you have no second test file — the fix is
another file, not more careful writing.

**No prose here is model-written.** This tool argues against trusting confident
text unchecked; generating its narrative would put unverifiable text exactly
where a reader can least check it.
