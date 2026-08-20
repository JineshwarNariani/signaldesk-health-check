"""
The shape of a health-check report.

A finding is written twice, deliberately:

    plain   - what happened, for the person making the decision. No column
              names, no function names, no statistics notation.
    detail  - the same thing for whoever wants to check the work. Behind a
              toggle in the web view, indented in the terminal.

Splitting them is the point. The PM reading this on a Monday should not have
to parse `df.drop_duplicates()` to learn that a row is in the file twice, and
the analyst checking it should not have to take the plain version on trust.

Analysis lives in health_check.py and fills these in. Rendering only decides
layout, so the terminal readout and the web page cannot disagree.
"""

import textwrap
from dataclasses import dataclass, field
from typing import List, Optional

W = 78


@dataclass
class Finding:
    headline: str                 # plain English, no jargon
    impact: str = ""              # the so-what, one line
    plain: str = ""               # plain-language explanation
    detail: str = ""              # the technical version


@dataclass
class Step:
    """One deduction in the bridge: what was removed, and what it cost."""
    label: str
    delta: float


@dataclass
class Bridge:
    """How a headline number shrinks once bad rows come out.

    `band` is the half-width of the range that random week-to-week variation
    alone could produce. If the final value lands inside it, the chart shows
    that directly.
    """
    start_label: str
    start: float
    steps: List[Step]
    end_label: str
    end: float
    band: float = 0.0
    unit: str = "pts"


@dataclass
class Section:
    question: str
    answer: str = ""
    findings: List[Finding] = field(default_factory=list)
    asks: List[str] = field(default_factory=list)

    def live(self):
        return bool(self.findings or self.asks)


@dataclass
class Report:
    title: str
    span: str
    scope: str
    source: str
    question: str = ""            # the decision this report serves
    verdict: str = ""             # the short answer
    summary: str = ""             # the whole story in a few plain sentences
    bridge: Optional[Bridge] = None
    sections: List[Section] = field(default_factory=list)

    def live(self):
        return [s for s in self.sections if s.live()]


# ------------------------------------------------------------------ terminal

def _w(text, indent, width=W):
    return textwrap.fill(text, width=width, initial_indent=indent,
                         subsequent_indent=" " * len(indent))


def to_terminal(r):
    out = ["=" * W, r.title, f"  {r.span}   |   {r.scope}", "=" * W, "",
           _w(r.question, "  "), "", _w(r.verdict, "  ")]
    if r.summary:
        out += ["", _w(r.summary, "  ")]

    if r.bridge:
        b = r.bridge
        out += ["", "  " + "-" * (W - 4)]
        out.append(f"  {b.start_label:<34}{b.start:+7.1f} {b.unit}")
        for s in b.steps:
            out.append(f"    {s.label:<32}{s.delta:+7.1f}")
        out.append(f"  {b.end_label:<34}{b.end:+7.1f} {b.unit}")
        if b.band and abs(b.end) < b.band:
            out.append(_w(f"Ordinary week-to-week variation alone moves this "
                          f"by about {b.band:.1f} {b.unit}, so a change of "
                          f"{b.end:+.1f} cannot be told apart from no change "
                          f"at all.", "  "))
        elif b.band:
            out.append(_w(f"Ordinary week-to-week variation moves this by "
                          f"about {b.band:.1f} {b.unit}, so a change of "
                          f"{b.end:+.1f} is larger than chance alone would "
                          f"produce.", "  "))
        out.append("  " + "-" * (W - 4))

    for s in r.live():
        out += ["", "=" * W, s.question]
        if s.answer:
            out.append(_w(s.answer, "  "))
        out.append("=" * W)
        for i, f in enumerate(s.findings, 1):
            out.append("")
            out.append(_w(f.headline, f"  {i}. "))
            if f.impact:
                out.append(_w(f.impact, "     -> "))
            if f.plain:
                out += ["", _w(f.plain, "     ")]
            if f.detail:
                out.append(_w(f.detail, "     detail: "))
        for i, ask in enumerate(s.asks, 1):
            out.append("")
            out.append(_w(ask, f"  {i}. "))
    out += ["", "=" * W]
    return "\n".join(out)
