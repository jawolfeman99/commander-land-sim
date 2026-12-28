"""What every results page shares: its look, its boxes and its tables.

Each page is one file with no scripts and nothing fetched from the web, so it
opens offline.

Typical use:

    page_shell.page("Deck check", ["<h1>Deck check</h1>", *parts])
    page_shell.table(["Lands", "Mana spent"], [["36", "26.1"]])
"""

import html
from collections.abc import Iterable, Sequence

from modules import advice, sim_tables

STYLE = """
/* Always dark (night mode), whatever the computer's setting. */
:root { color-scheme: dark; --bg: #191919; --text: #efefef;
  --text-2: #9c9c9c; --line: #383838; --soft: #232323;
  --series-1: #338ced; --series-2: #e76624; --muted: #4c5157;
  --good: #0aac23; --look: #fbb315; --try: #338ced; --close: #8a8a8a;
  --work: #ec5b5b; }
html { background: var(--bg); }
a { color: var(--series-1); }
body { background: var(--bg); color: var(--text);
  font: 16px/1.55 system-ui, sans-serif; margin: 0 auto;
  max-width: 60rem; padding: 1.5rem; }
h1 { font-size: 1.8rem; margin: 0.5rem 0 0.2rem; }
h2 { font-size: 1.35rem; margin: 2.6rem 0 0.4rem;
  border-bottom: 1px solid var(--line); padding-bottom: 0.3rem; }
h3 { font-size: 1.05rem; margin: 1.6rem 0 0.3rem; }
p { margin: 0.4rem 0 0.8rem; }
.sub, .note, .sure { color: var(--text-2); }
.sub { margin-top: 0; overflow-wrap: anywhere; }
.note, .sure { font-size: 0.9rem; }
.intro { background: var(--soft); border-radius: 8px; margin: 1rem 0;
  padding: 0.8rem 1rem; }
.intro ul { margin: 0.3rem 0 0.6rem; padding-left: 1.3rem; }
.intro li { margin: 0.3rem 0; }
.tiles { display: grid; gap: 0.8rem;
  grid-template-columns: repeat(auto-fit, minmax(12rem, 1fr)); }
.tile { border: 1px solid var(--line); border-radius: 8px;
  padding: 0.7rem 0.9rem; }
.tile .big { font-size: 1.9rem; font-weight: 650;
  font-variant-numeric: tabular-nums; }
.tile .what { font-weight: 600; }
.tile .vs { color: var(--text-2); font-size: 0.9rem; }
.finding { border-left: 4px solid var(--close); border-radius: 4px;
  background: var(--soft); margin: 0.6rem 0; padding: 0.55rem 0.9rem; }
.finding.try { border-color: var(--try); }
.finding.look { border-color: var(--look); }
.finding.good { border-color: var(--good); }
.finding.work { border-color: var(--work); }
.work .badge { color: var(--work); }
.answer { border: 2px solid var(--line); border-radius: 8px;
  font-size: 1.1rem; margin: 1rem 0; padding: 0.8rem 1rem; }
.answer p { margin: 0.6rem 0 0; }
.answer.good { border-color: var(--good); }
.answer.look { border-color: var(--look); }
.answer.work { border-color: var(--work); }
.problems ul { margin: 0.4rem 0 0; padding-left: 1.3rem; }
.problems li { margin: 0.35rem 0; }
.ways li { margin: 0.6rem 0; }
svg.chart .z-good { fill: var(--good); opacity: 0.35; }
svg.chart .z-look { fill: var(--look); opacity: 0.35; }
svg.chart .z-work { fill: var(--work); opacity: 0.35; }
ol.plan li { margin: 0.45rem 0; }
.finding p { margin: 0.2rem 0 0; }
.finding.item { margin: 0.4rem 0; padding: 0.4rem 0.9rem; }
.finding .more { margin-left: 0.6rem; white-space: nowrap; }
.finding[id] { scroll-margin-top: 1rem; }
.badge { font-size: 0.8rem; font-weight: 700; letter-spacing: 0.02em;
  margin-right: 0.5rem; text-transform: uppercase; }
.try .badge { color: var(--try); }
.look .badge { color: var(--look); }
.good .badge { color: var(--good); }
.close .badge { color: var(--close); }
.title { font-weight: 650; }
svg.chart { display: block; height: auto; margin: 0.6rem 0 0.2rem;
  max-width: 100%; width: 100%; }
svg.chart text { fill: var(--text-2); font: 12px system-ui, sans-serif; }
svg.chart .value { fill: var(--text); }
svg.chart .strong { font-weight: 700; }
svg.chart .legend { fill: var(--text); font-size: 13px; }
svg.chart .caption { font-size: 12.5px; }
svg.chart .grid { stroke: var(--line); stroke-width: 1; }
svg.chart .axis { stroke: var(--text-2); stroke-width: 1; }
svg.chart .s1 { fill: var(--series-1); }
svg.chart .s2 { fill: var(--series-2); }
svg.chart .muted { fill: var(--muted); }
svg.chart .mark { fill: var(--text-2); }
svg.chart .line { fill: none; stroke-width: 2; }
svg.chart .line.s1 { stroke: var(--series-1); }
svg.chart .line.s2 { stroke: var(--series-2); }
svg.chart .dot { stroke: var(--bg); stroke-width: 2; }
.charts2 { display: grid; gap: 1rem;
  grid-template-columns: repeat(auto-fit, minmax(min(22rem, 100%), 1fr)); }
.charts2 h3 { margin-top: 0.8rem; }
table { border-collapse: collapse; width: 100%; }
th, td { border-bottom: 1px solid var(--line); padding: 0.4rem 0.6rem;
  text-align: left; vertical-align: top; }
th { background: var(--soft); }
td.num { font-variant-numeric: tabular-nums; white-space: nowrap; }
.phone { display: none; }
/* On a phone, a wide table scrolls by itself, not the whole page. */
@media (max-width: 40rem) {
  body { padding: 1rem; }
  table { display: block; overflow-x: auto; }
  .phone { display: inline; }
  td.num { white-space: normal; }
}
details { margin: 0.8rem 0; }
.step { border-left: 4px solid var(--try); font-size: 1.1rem;
  font-weight: 650; padding: 0.2rem 0.9rem; }
.group { color: var(--text-2); font-weight: 600; margin: 1.6rem 0 0; }
details.topic { border-bottom: 1px solid var(--line); margin: 0;
  padding: 0.5rem 0; }
details.topic > div { scroll-margin-top: 4rem; }
details.topic > summary h2 { border: 0; display: inline; font-size: 1.05rem;
  margin: 0; padding: 0; }
details.topic[open] > summary { margin-bottom: 0.8rem; }
details.topic[open] > summary h2 { font-size: 1.35rem; }
details.numbers { font-size: 0.9rem; margin-top: 0; }
summary { cursor: pointer; font-weight: 600; }
details.numbers summary { color: var(--text-2); font-weight: 500; }
dl.glossary dt { font-weight: 650; margin-top: 0.6rem; }
dl.glossary dd { margin: 0 0 0 1.2rem; }
pre { background: var(--soft); border-radius: 6px; overflow-x: auto;
  padding: 1rem; white-space: pre-wrap; }
/* The decklist and sims pages. */
nav { margin: 0.6rem 0 1rem; }
nav a { margin-right: 1.1rem; }
.types { columns: 3 16rem; column-gap: 2rem; margin: 1rem 0; }
.types section { break-inside: avoid; margin-bottom: 1.2rem; }
.types h3 { margin: 0 0 0.3rem; }
.types ul { list-style: none; margin: 0; padding: 0; }
.types li { margin: 0.1rem 0; }
a.card { color: inherit; text-decoration-color: var(--muted);
  text-underline-offset: 0.2em; }
a.card:hover { color: var(--series-1); text-decoration-color: currentcolor; }
.types .n { color: var(--text-2); display: inline-block; min-width: 1.6rem; }
.kind { border: 1px solid var(--line); border-radius: 4px;
  display: inline-block; font-size: 0.85rem; padding: 0 0.45rem; }
.kind.land { border-color: var(--good); }
.kind.ramp { border-color: var(--look); }
.kind.draw { border-color: var(--series-1); }
.sim { border: 1px solid var(--line); border-radius: 8px; margin: 1rem 0;
  padding: 0.8rem 1rem; }
.sim h3 { margin-top: 0; }
.sim table { margin: 0.7rem 0; width: auto; }
.sim td.num, .sim th.num { text-align: right; }
.sim tr.yours td { font-weight: 650; }
@media (min-width: 40rem) { .sim td:first-child { white-space: nowrap; } }
"""


def page(title: str, parts: Iterable[str]) -> str:
    """Returns a whole page: its head, then these parts as its body."""
    return "\n".join(
        [
            "<!DOCTYPE html>",
            '<html lang="en">',
            "<head>",
            '<meta charset="utf-8">',
            '<meta name="viewport" content="width=device-width, '
            'initial-scale=1">',
            f"<title>{html.escape(title)}</title>",
            f"<style>{STYLE}</style>",
            "</head>",
            "<body>",
            *parts,
            "</body>",
            "</html>",
            "",
        ]
    )


def box(css: str, badge: str, title: str, body: str, anchor: str = "") -> str:
    """Returns a box with a colored badge: a finding, or a vital sign.

    Args:
        css: The class for its color ("good"), and "item" for a short one.
        badge: What the badge says, its icon first.
        title: What the box is about, in bold, or "".
        body: The rest of it, as HTML.
        anchor: The box's id, to link to it.
    """
    id_ = f' id="{anchor}"' if anchor else ""
    name = f'<span class="title">{html.escape(title)}</span>' if title else ""
    return (
        f'<div class="finding {css}"{id_}>'
        f'<span class="badge">{badge}</span>{name}{body}</div>'
    )


def topic(title: str, body: Iterable[str], anchor: str = "") -> str:
    """Returns a part of a page that's folded up under its heading.

    Args:
        title: The heading.
        body: What's under it, as HTML.
        anchor: Its id, to link to it, or "".
    """
    # A link opens a folded part only if it leads to something inside it.
    id_ = f' id="{anchor}"' if anchor else ""
    lines = "\n".join(body)
    return (
        f'<details class="topic"><summary><h2>{html.escape(title)}</h2>'
        f"</summary>\n<div{id_}>\n{lines}\n</div>\n</details>"
    )


def finding(verdict: advice.Finding, anchor: str = "") -> str:
    """Returns one verdict: its status (icon and word), title and text.

    Args:
        verdict: The verdict.
        anchor: The box's id, for the "Findings by topic" list to link to.
    """
    return box(
        verdict["status"],
        " ".join(advice.STATUS_LABELS[verdict["status"]]),
        verdict["title"],
        f"<p>{html.escape(verdict['text'])}</p>",
        anchor,
    )


class Html(str):
    """Text that's HTML already (a link, bold words): a table keeps it so."""

    __slots__ = ()


def table(
    head: Sequence[str],
    lines: Sequence[Sequence[str]],
    numbers: int = 1,
    yours: int | None = None,
) -> str:
    """Returns a table.

    Args:
        head: The column names.
        lines: The lines' cells: plain text, or Html.
        numbers: The first column that holds numbers.
        yours: Which line is your deck's, if one is.
    """
    rows = [_row("th", head, numbers)]
    for index, cells in enumerate(lines):
        rows.append(_row("td", cells, numbers, index == yours))
    return "\n".join(["<table>" + rows[0], *rows[1:], "</table>"])


def sim_table(numbers: sim_tables.Table) -> str:
    """Returns a table of a question's numbers, with its note under it."""
    first = len(numbers.head) if numbers.words else 1
    drawn = table(numbers.head, numbers.lines, first, numbers.yours)
    if numbers.note:
        drawn += f'\n<p class="note">{html.escape(numbers.note)}</p>'
    return drawn


def _row(
    tag: str, cells: Sequence[str], numbers: int, yours: bool = False
) -> str:
    """Returns one line of a table."""
    parts = ['<tr class="yours">' if yours else "<tr>"]
    for column, cell in enumerate(cells):
        css = ' class="num"' if column >= numbers else ""
        words = cell if isinstance(cell, Html) else html.escape(cell)
        parts.append(f"<{tag}{css}>{words}</{tag}>")
    return "".join([*parts, "</tr>"])
