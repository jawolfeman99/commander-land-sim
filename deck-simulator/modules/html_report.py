"""Writes analyze.py's report as one web page, to open in any browser.

The page holds what report.txt does, laid out for reading: a table of each
sim's question and answer (with the margin of error when the games were
played in batches), the whole text report, and every card's kind in a
list that folds out. It's a single file with no scripts and nothing fetched
from the web, so it opens offline and can be sent to a friend.

Typical use:

    page = html_report.build("mydeck", "mydeck.txt", log.lines, rows, entries)
"""

import html
from collections.abc import Iterable
from typing import Any

from modules import classify

STYLE = """
:root { color-scheme: light dark; --line: #8884; --soft: #8881; }
body { font: 16px/1.5 system-ui, sans-serif; margin: 0 auto;
       max-width: 72rem; padding: 1.5rem; }
h1 { font-size: 1.6rem; margin-bottom: 0.2rem; }
h2 { font-size: 1.2rem; margin-top: 2rem; }
.source { color: GrayText; margin-top: 0; overflow-wrap: anywhere; }
table { border-collapse: collapse; width: 100%; }
th, td { border-bottom: 1px solid var(--line); padding: 0.45rem 0.6rem;
         text-align: left; vertical-align: top; }
th { background: var(--soft); }
td.number { font-variant-numeric: tabular-nums; min-width: 9rem; }
.value, td.sim { white-space: nowrap; }
.label { color: GrayText; font-size: 0.85rem; }
.skipped { color: GrayText; }
pre { background: var(--soft); border-radius: 6px; overflow-x: auto;
      padding: 1rem; white-space: pre-wrap; }
details { margin-top: 1rem; }
summary { cursor: pointer; font-weight: 600; }
"""


def build(
    name: str,
    source: str,
    lines: Iterable[str],
    rows: list[dict[str, Any]] | None,
    entries: list[classify.Entry],
) -> str:
    """Builds the report page.

    Args:
        name: The deck's short name (its output folder), for the title.
        source: The decklist file or link, for the heading.
        lines: The text report, line by line (what report.txt holds).
        rows: The sims' rows from run_sims.run_all, or None if the sims
            were skipped.
        entries: Every card's sorting (classify.build).

    Returns:
        The whole page as HTML.
    """
    parts = [
        "<!DOCTYPE html>",
        '<html lang="en">',
        "<head>",
        '<meta charset="utf-8">',
        '<meta name="viewport" content="width=device-width, initial-scale=1">',
        f"<title>Deck check: {html.escape(name)}</title>",
        f"<style>{STYLE}</style>",
        "</head>",
        "<body>",
        "<h1>Deck check</h1>",
        f'<p class="source">{html.escape(source)}</p>',
    ]
    if rows:
        parts += _sims_table(rows)
    parts += [
        "<h2>Full report</h2>",
        f"<pre>{html.escape(chr(10).join(lines))}</pre>",
        *_cards_table(entries),
        "</body>",
        "</html>",
        "",
    ]
    return "\n".join(parts)


def _sims_table(rows: list[dict[str, Any]]) -> list[str]:
    """Returns the table of each sim's question and answer."""
    parts = [
        "<h2>What the sims found</h2>",
        "<table>",
        "<tr><th>Sim</th><th>Question</th><th>Answer</th>"
        "<th>Key number</th></tr>",
    ]
    for row in rows:
        answer = str(row["answer"])
        skipped = answer.startswith(("skipped", "couldn't run"))
        parts.append(
            f"<tr{' class=skipped' if skipped else ''}>"
            f'<td class="sim">{html.escape(str(row["folder"]))}</td>'
            f"<td>{html.escape(str(row['question']))}</td>"
            f"<td>{html.escape(answer)}</td>"
            f'<td class="number">{_key_number(row)}</td></tr>'
        )
    parts.append("</table>")
    return parts


def _key_number(row: dict[str, Any]) -> str:
    """Returns a row's value, its margin of error and what it measures."""
    value = row.get("value")
    if not isinstance(value, (int, float)) or isinstance(value, bool):
        return ""
    text = f"{value:.3g}"
    margin = row.get("margin")
    if isinstance(margin, (int, float)) and not isinstance(margin, bool):
        text += f" ± {margin:.2g}"
    text = f'<span class="value">{text}</span>'
    label = html.escape(str(row.get("value_label") or ""))
    return f'{text}<br><span class="label">{label}</span>' if label else text


def _cards_table(entries: list[classify.Entry]) -> list[str]:
    """Returns every card's kind and why, in a list that folds out."""
    parts = [
        "<details>",
        f"<summary>Every card's kind ({len(entries)} cards)</summary>",
        "<table>",
        "<tr><th>Card</th><th>Copies</th><th>Mana value</th><th>Kind</th>"
        "<th>Why</th></tr>",
    ]
    for entry in entries:
        cells = [
            entry.get("name", ""),
            entry.get("qty", ""),
            entry.get("mv", ""),
            entry.get("kind", ""),
            entry.get("why", ""),
        ]
        parts.append(
            "<tr>"
            + "".join(f"<td>{html.escape(str(cell))}</td>" for cell in cells)
            + "</tr>"
        )
    parts += ["</table>", "</details>"]
    return parts
