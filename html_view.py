"""
Browser rendering of a Report.

Contains no analysis and no findings text - it receives the Report that
health_check.py built and only decides layout, so the page and the terminal
readout cannot disagree.

Each finding is a card showing only its headline and consequence; the
explanation and the technical note fold away behind one toggle, so the page
can be read end to end from the bold lines alone. The bridge chart is drawn
from the same numbers.

Plain HTML, CSS and <details> - no JavaScript, no server, nothing fetched from
anywhere. Open the file directly.
"""

import html
from pathlib import Path

# Both data colours are validated steps: status-critical and categorical
# slot 1. Every bar is also directly labelled, so nothing rests on colour.
CSS = """
:root{--bg:#fcfcfb;--fg:#0b0b0b;--dim:#52514e;--line:#e4e4e0;--card:#fff;
--soft:#f5f5f2;--wrong:#d03b3b;--right:#2a78d6;--band:#e9e9e4;--accent:#2a78d6}
@media(prefers-color-scheme:dark){:root{--bg:#1a1a19;--fg:#fff;--dim:#c3c2b7;
--line:#31312e;--card:#232320;--soft:#1f1f1d;--wrong:#e8897c;--right:#3987e5;
--band:#2c2c28;--accent:#7ba9ea}}
*{box-sizing:border-box}
body{margin:0;padding:2.5rem 1.25rem 4rem;background:var(--bg);color:var(--fg);
font:16px/1.65 -apple-system,BlinkMacSystemFont,"Segoe UI",Roboto,sans-serif}
main{max-width:44rem;margin:0 auto}
.top{font-size:.78rem;letter-spacing:.08em;text-transform:uppercase;
color:var(--dim);font-weight:700}
.sub{color:var(--dim);font-size:.83rem;margin:.3rem 0 2.2rem}

.hero{border:1px solid var(--line);border-radius:12px;background:var(--card);
padding:1.6rem 1.7rem;margin-bottom:2.6rem}
.hero h1{font-size:1.32rem;line-height:1.35;margin:0;letter-spacing:-.015em}
.hero .verdict{font-size:1.08rem;font-weight:650;color:var(--accent);
margin:.85rem 0 0}
.hero p.sum{margin:1rem 0 0;color:var(--dim);font-size:.97rem}

figure{margin:1.6rem 0 0;padding-top:1.3rem;border-top:1px solid var(--line)}
figcaption{font-size:.72rem;text-transform:uppercase;letter-spacing:.08em;
color:var(--dim);font-weight:700;margin-bottom:.9rem}
svg{width:100%;height:auto;display:block;overflow:visible}
.note{font-size:.87rem;color:var(--dim);margin:.9rem 0 0}

h2{font-size:1.06rem;margin:2.9rem 0 .2rem;letter-spacing:-.01em}
.lede{color:var(--dim);font-size:.88rem;margin:0 0 1rem}

.card{border:1px solid var(--line);border-radius:10px;background:var(--card);
padding:1.05rem 1.25rem;margin-bottom:.65rem}
.card h3{font-size:1rem;margin:0;line-height:1.4;letter-spacing:-.005em}
.card .imp{color:var(--wrong);font-size:.9rem;font-weight:600;margin:.3rem 0 0}
.card p.body{margin:.7rem 0 0;font-size:.94rem;color:var(--dim)}
.card details{margin-top:.8rem}
.card summary{cursor:pointer;font-size:.76rem;color:var(--dim);
text-transform:uppercase;letter-spacing:.07em;font-weight:700;list-style:none}
.card summary::-webkit-details-marker{display:none}
.card summary::before{content:"+ ";font-weight:700}
.card details[open] summary::before{content:"\\2212 "}
.card summary:hover{color:var(--accent)}
.card .tech{margin:.55rem 0 0;font-size:.87rem;color:var(--dim);
background:var(--soft);border-radius:6px;padding:.65rem .8rem;
font-family:ui-monospace,SFMono-Regular,Menlo,monospace;line-height:1.55}

ol.asks{padding:0;margin:0;list-style:none;counter-reset:a}
ol.asks li{counter-increment:a;border:1px solid var(--line);border-radius:10px;
background:var(--card);padding:1rem 1.25rem 1rem 3.1rem;margin-bottom:.65rem;
position:relative;font-size:.95rem}
ol.asks li::before{content:counter(a);position:absolute;left:1.15rem;top:1rem;
width:1.35rem;height:1.35rem;border-radius:50%;background:var(--accent);
color:#fff;font-size:.78rem;font-weight:700;display:grid;place-items:center}
hr{border:0;border-top:1px solid var(--line);margin:3rem 0 1rem}
footer{color:var(--dim);font-size:.79rem}
"""


def e(x):
    return html.escape(str(x))


def chart(b):
    """Horizontal bridge: the reported figure, each deduction, the real one.

    The grey band is the range random variation alone could produce. A final
    bar that ends inside it is one the week cannot distinguish from zero.
    """
    rows = [(b.start_label, 0.0, b.start, "wrong")]
    run = b.start
    for s in b.steps:
        rows.append((s.label, run + s.delta, run, "step"))
        run += s.delta
    rows.append((b.end_label, 0.0, b.end, "right"))

    lo = min([0.0, b.end - 0.0, -b.band] + [min(r[1], r[2]) for r in rows])
    hi = max([b.band] + [max(r[1], r[2]) for r in rows])
    pad = (hi - lo) * 0.06 or 1
    lo, hi = lo - pad, hi + pad

    Wd, RH, TOP, LBL = 660, 30, 16, 232
    H = TOP + len(rows) * RH + 26
    x = lambda v: LBL + (v - lo) / (hi - lo) * (Wd - LBL)

    p = []
    last_y = TOP + (len(rows) - 1) * RH
    if b.band:
        p.append(f'<rect x="{x(-b.band):.1f}" y="{last_y}" '
                 f'width="{x(b.band)-x(-b.band):.1f}" height="{RH-4}" '
                 f'fill="var(--band)" rx="3"/>')
        p.append(f'<text x="{x(b.band):.1f}" y="{last_y+RH+11}" '
                 f'font-size="10.5" fill="var(--dim)" text-anchor="end">'
                 f'&#8592; a change anywhere in here is indistinguishable '
                 f'from no change &#177;{b.band:.1f}</text>')
    p.append(f'<line x1="{x(0):.1f}" y1="{TOP-4}" x2="{x(0):.1f}" '
             f'y2="{TOP+len(rows)*RH}" stroke="var(--line)" stroke-width="1.5"/>')
    p.append(f'<text x="{x(0):.1f}" y="{TOP-8}" font-size="10.5" '
             f'fill="var(--dim)" text-anchor="middle">0</text>')

    fill = {"wrong": "var(--wrong)", "right": "var(--right)",
            "step": "var(--dim)"}
    for i, (label, a, c, kind) in enumerate(rows):
        y = TOP + i * RH
        x0, x1 = min(x(a), x(c)), max(x(a), x(c))
        w = max(x1 - x0, 2)
        op = ' opacity=".42"' if kind == "step" else ""
        p.append(f'<rect x="{x0:.1f}" y="{y+5}" width="{w:.1f}" height="15" '
                 f'rx="3" fill="{fill[kind]}"{op}/>')
        weight = "700" if kind != "step" else "400"
        p.append(f'<text x="{LBL-12}" y="{y+16.5}" font-size="12" '
                 f'fill="var(--{"dim" if kind == "step" else "fg"})" '
                 f'text-anchor="end" font-weight="{weight}">{e(label)}</text>')
        val = (a - c) if kind == "step" else c
        p.append(f'<text x="{x1+7:.1f}" y="{y+16.5}" font-size="12" '
                 f'font-weight="{weight}" fill="var(--'
                 f'{"wrong" if kind == "wrong" else "right" if kind == "right" else "dim"})">'
                 f'{val:+.1f}</text>')

    note = ""
    if b.band and abs(b.end) < b.band:
        note = (f'<p class="note">The final bar ends inside the grey band, '
                f'which is why this week cannot tell a {b.end:+.1f} '
                f'{e(b.unit)} change apart from no change at all.</p>')
    return (f'<figure><figcaption>Where the reported improvement goes'
            f'</figcaption><svg viewBox="0 0 {Wd} {H}" role="img" '
            f'aria-label="Bridge from {b.start:+.1f} to {b.end:+.1f} '
            f'{e(b.unit)}">{"".join(p)}</svg>{note}</figure>')


def card(f):
    """Headline and consequence are always visible; everything else folds
    away. A reader scanning the page should be able to take the whole report
    from the bold lines alone."""
    out = [f"<h3>{e(f.headline)}</h3>"]
    if f.impact:
        out.append(f'<p class="imp">{e(f.impact)}</p>')
    inner = []
    if f.plain:
        inner.append(f'<p class="body">{e(f.plain)}</p>')
    if f.detail:
        inner.append(f'<p class="tech">{e(f.detail)}</p>')
    if inner:
        out.append(f"<details><summary>Explain</summary>"
                   f'{"".join(inner)}</details>')
    return f'<div class="card">{"".join(out)}</div>'


def write(report, out=None):
    body = []
    for s in report.live():
        body.append(f"<h2>{e(s.question)}</h2>")
        if s.answer:
            body.append(f'<p class="lede">{e(s.answer)}</p>')
        body += [card(f) for f in s.findings]
        if s.asks:
            body.append('<ol class="asks">'
                        + "".join(f"<li>{e(a)}</li>" for a in s.asks)
                        + "</ol>")

    doc = (f"<!doctype html><html lang=en><head><meta charset=utf-8>"
           f'<meta name=viewport content="width=device-width,initial-scale=1">'
           f"<title>{e(report.title)}</title><style>{CSS}</style></head>"
           f'<body><main><p class="top">{e(report.title)}</p>'
           f'<p class="sub">{e(report.span)} &nbsp;&middot;&nbsp; '
           f"{e(report.scope)}</p>"
           f'<div class="hero"><h1>{e(report.question)}</h1>'
           f'<p class="verdict">{e(report.verdict)}</p>'
           + (f'<p class="sum">{e(report.summary)}</p>' if report.summary else "")
           + (chart(report.bridge) if report.bridge else "")
           + f"</div>{''.join(body)}<hr><footer>Generated by health_check.py "
             f"from <code>{e(report.source)}</code>. Every figure here is the "
             f"same value the terminal printed; this page computes nothing."
             f"</footer></main></body></html>")
    path = Path(out) if out else Path(__file__).parent / "weekly_read.html"
    path.write_text(doc, encoding="utf-8")
    return path
