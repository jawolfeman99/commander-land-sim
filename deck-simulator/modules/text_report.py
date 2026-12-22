"""Lays a sim's answer out as plain text, for the screen and report.txt.

Typical use:

    print(text_report.sim_text(question, rows))
"""

import textwrap
from typing import Any

from modules import advice, question, sim_rows, sim_tables

# The text report's width.
WIDTH = 88
# A column of words is this wide.
TEXT_COLUMN = 60


def table_text(table: sim_tables.Table) -> list[str]:
    """Lines a table up in plain text, wrapping long names and headings."""
    count = len(table.head)
    rows = [table.head, *table.lines]
    # The numbers' columns are as wide as they need, up to 16; the first
    # column gets what's left.
    most = 16 if count <= 4 else 11
    words = [
        any(" " in row[i] and len(row[i]) > most for row in table.lines)
        for i in range(1, count)
    ]
    widths = [
        TEXT_COLUMN
        if words[i - 1]
        else max(
            *(len(row[i]) for row in table.lines),
            *map(len, table.head[i].split()),
            min(most, len(table.head[i])),
        )
        for i in range(1, count)
    ]
    first = min(
        max(len(row[0]) for row in rows),
        WIDTH - 4 - sum(widths) - 3 * len(widths),
    )
    lines = []
    for number, row in enumerate(rows):
        cells = [
            textwrap.wrap(cell, width) or [""]
            for cell, width in zip(row, [first, *widths], strict=True)
        ]
        for depth in range(max(map(len, cells))):
            part = [cell[depth] if depth < len(cell) else "" for cell in cells]
            lines.append(
                (
                    "    "
                    + part[0].ljust(first)
                    + "".join(
                        "   "
                        + (text.ljust(width) if left else text.rjust(width))
                        for text, width, left in zip(
                            part[1:], widths, words, strict=True
                        )
                    )
                ).rstrip()
            )
        if number == 0:
            lines.append("    " + "-" * (first + sum(widths) + 3 * len(widths)))
    return lines


def sim_text(asked: question.Question[Any], rows: sim_rows.Rows) -> str:
    """Writes one question's answer: what it asked, its verdict, its numbers.

    Args:
        asked: The question.
        rows: Every row so far, its own among them.
    """
    row = rows[asked.folder]
    lines = [
        *textwrap.wrap(
            f"{sim_tables.plain(row['question'])}  [{row['folder']}]", WIDTH
        )
    ]
    tables = asked.tables_in(rows)
    if not tables:
        answer = sim_tables.plain(row["answer"])
        lines += textwrap.wrap(
            answer[:1].upper() + answer[1:],
            WIDTH,
            initial_indent="  ",
            subsequent_indent="  ",
        )
    finding = asked.verdict_in(rows)
    if finding:
        icon, word = advice.STATUS_LABELS[finding["status"]]
        lines += textwrap.wrap(
            f"{icon} {word}: {finding['title']}. {finding['text']}",
            WIDTH,
            initial_indent="  ",
            subsequent_indent="    ",
        )
    for table in tables:
        lines += ["", *table_text(table)]
    key = asked.key_number_in(rows)
    if key:
        lines += [
            "",
            *textwrap.wrap(
                key, WIDTH, initial_indent="  ", subsequent_indent="  "
            ),
        ]
    return "\n".join(lines) + "\n"
