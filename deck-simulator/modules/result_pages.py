"""Writes the pages beside report.html: the decklist and every sim's numbers.

decklist.html shows the deck by card type, like a deck site, then how the
sims count each card and why. sims.html has each question the sims answered,
with its verdict and its numbers in a table. Both link to the rest of the
folder.

Typical use:

    page = result_pages.decklist_page(found)
    page = result_pages.sims_page(found)
"""

import html
from typing import Any

from modules import (
    classify,
    deck_results,
    decklist,
    page_shell,
    question,
    questions,
    rule_check,
    scryfall,
    sim_rows,
    sim_tables,
)

REPORT, DECKLIST, SIMS = "report.html", "decklist.html", "sims.html"
LIST_FILE, TEXT_FILE = "decklist.txt", "report.txt"
# The sims page's own order, where it isn't the order the sims run in. Each
# topic comes where its first question does; a new question goes at the end of
# its topic.
SHOWN_FIRST = [
    "your-deck",
    "plan",
    "trade-offs",
    "best-change",
    "land-sweep",
    "curve",
    "landsim",
    "tapped",
    "colors",
    "bonus-04",
    "ramp",
    "card-draw",
    "bonus-01",
]
# Each kind the sims know, in words: (its name, what a card of it does in the
# sims, the color of its tag).
KINDS = {
    "sol": ("Sol Ring", "Costs 1 and makes 2 mana a turn.", "ramp"),
    "rock": ("Mana rocks", "Cost 2 and make 1 mana right away.", "ramp"),
    "dork": (
        "Mana creatures",
        "Cost 1 and make 1 mana from the next turn.",
        "ramp",
    ),
    "growth": (
        "Land ramp",
        "Costs 2 and puts a land from your deck onto the battlefield tapped.",
        "ramp",
    ),
    "cultivate": (
        "Cultivate-style ramp",
        "Costs 3: one land onto the battlefield, one into your hand.",
        "ramp",
    ),
    "cantrip": ("Cantrips", "Cheap spells that draw a card.", "draw"),
    "draw2": ("Draw two", "Spells that draw 2 cards.", "draw"),
    "draw3": ("Draw three or more", "Spells that draw 3 cards.", "draw"),
    "engine": ("Draw engines", "Draw an extra card every turn.", "draw"),
    "value": (
        "Creatures that draw",
        "Draw a card when they come in.",
        "draw",
    ),
    "land": (
        "Lands",
        "One a turn. Tapped ones make no mana that turn.",
        "land",
    ),
    "spell": (
        "Other spells",
        "Cast for their mana value. The sims don't play what they do.",
        "",
    ),
}


def files_bar(here: str, url: str = "", sims: bool = True) -> str:
    """Returns the links to the folder's other files.

    Args:
        here: The page they're on, which isn't linked.
        url: The deck's page on a deck site, or "".
        sims: Whether the sims were played, so there's a page for them.
    """
    files = [
        (REPORT, "Report"),
        (DECKLIST, "Decklist"),
        (SIMS, "Every sim's numbers"),
        (LIST_FILE, "Decklist as text"),
        (TEXT_FILE, "Report as text"),
    ]
    links = [
        f'<a href="{file}">{html.escape(label)}</a>'
        for file, label in files
        if file != here and (sims or file != SIMS)
    ]
    # Only a web address: a list can say anything.
    if url.lower().startswith(("https://", "http://")):
        site = url.split("/")[2].removeprefix("www.")
        links.append(
            f'<a href="{html.escape(url)}">This deck on {html.escape(site)}</a>'
        )
    return f"<nav>{''.join(links)}</nav>"


def _checked(found: deck_results.DeckResults) -> str:
    """Returns the line that says when the deck was checked."""
    when = rule_check.time_words(found.checked.when)
    return f'<p class="sub">Checked {html.escape(when)}</p>'


def _cells(tag: str, line: list[str], numbers: int) -> str:
    """Returns one line's cells; from the one numbered numbers, numbers."""
    return "".join(
        (f'<{tag} class="num">' if i >= numbers else f"<{tag}>")
        + f"{cell}</{tag}>"
        for i, cell in enumerate(line)
    )


def _table(
    head: list[str],
    lines: list[list[str]],
    numbers: int,
    first: list[str] | None = None,
) -> list[str]:
    """Returns a table.

    Args:
        head: The column names.
        lines: The cells, as text.
        numbers: The first column that holds numbers.
        first: Each line's first cell as HTML, such as a link, in place of
            its text.
    """
    rows = []
    for number, line in enumerate(lines):
        cells = [html.escape(cell) for cell in line]
        if first:
            cells[0] = first[number]
        yours = ' class="yours"' if "(yours)" in line[0] else ""
        rows.append(f"<tr{yours}>{_cells('td', cells, numbers)}</tr>")
    names = [html.escape(name) for name in head]
    return [
        f"<table><tr>{_cells('th', names, numbers)}</tr>",
        *rows,
        "</table>",
    ]


def _card(line: decklist.Line) -> str:
    """Returns a card's name, linked to its page on Scryfall."""
    name = html.escape(line.name)
    if not line.found:
        return name
    page = html.escape(scryfall.card_page(line.name))
    return (
        f'<a class="card" href="{page}" target="_blank" '
        f'rel="noopener noreferrer">{name}</a>'
    )


def _by_type(deck: decklist.Decklist) -> list[str]:
    """Returns the deck in columns, a list for each card type."""
    sections = [
        f"<section><h3>{group.title} ({group.count})</h3><ul>"
        + "".join(
            f'<li><span class="n">{line.count}</span> {_card(line)}</li>'
            for line in group.lines
        )
        + "</ul></section>"
        for group in deck.groups
    ]
    return ['<div class="types">', *sections, "</div>"]


def _notes(entry: classify.Entry) -> str:
    """Says what a card's reason leaves out about how it's counted."""
    notes = []
    why = str(entry.get("why", ""))
    if entry.get("tapped") and "tapped" not in why:
        notes.append("enters tapped")
    if entry.get("fetch") and "fetch" not in why:
        notes.append("finds another land")
    if entry.get("not_modeled"):
        notes.append(entry["not_modeled"])
    return "; ".join(notes)


def _by_kind(deck: decklist.Decklist) -> list[str]:
    """Returns how the sims count each card: a table for each kind."""
    held: dict[str, list[decklist.Line]] = {}
    for group in deck.groups:
        for line in group.lines:
            if line.entry:
                held.setdefault(line.entry["kind"], []).append(line)
    parts = [
        '<h2 id="kinds">How the sims count each card</h2>',
        "<p>The sims don't read cards. They know the few kinds below, and "
        "every card in your deck is played as one of them. If a card is in "
        "the wrong place, check the deck again with "
        "<code>--as &quot;Card Name=rock&quot;</code> (or another kind, the "
        "word in the box).</p>",
    ]
    for kind, (title, does, css) in KINDS.items():
        lines = held.get(kind)
        if not lines:
            continue
        count = sum(line.count for line in lines)
        lines.sort(key=lambda line: (line.mana_value, line.name.lower()))
        copies = [f" x{line.count}" * (line.count > 1) for line in lines]
        rows = [
            [
                line.name,
                str(line.mana_value),
                str((line.entry or {}).get("why", "")),
                _notes(line.entry or {}),
            ]
            for line in lines
        ]
        head = ["Card", "Mana value", "Why it's here", "Worth knowing"]
        # Lands have no mana value, most kinds nothing more to say, and a
        # reason every card shares is only the heading again.
        same = len(rows) > 1 and len({row[2] for row in rows}) == 1
        keep = [
            i
            for i in range(len(head))
            if (i != 1 or kind != "land")
            and (i != 2 or not same)
            and any(row[i] for row in rows)
        ]
        parts += [
            f'<h3>{title} ({count}) <span class="kind {css}">{kind}</span>'
            "</h3>",
            f'<p class="note">{html.escape(does)}</p>',
            *_table(
                [head[i] for i in keep],
                [[row[i] for i in keep] for row in rows],
                len(head),
                [
                    _card(line) + extra
                    for line, extra in zip(lines, copies, strict=True)
                ],
            ),
        ]
    return parts


def decklist_page(found: deck_results.DeckResults) -> str:
    """Builds decklist.html, from what a check found."""
    deck = found.listing
    return "\n".join(
        [
            *page_shell.head(f"Decklist: {found.title}"),
            f"<h1>Decklist: {html.escape(found.title)}</h1>",
            f'<p class="sub">{deck.count} cards, by card type, cheapest '
            "first. Click a card to see it on Scryfall.</p>",
            _checked(found),
            files_bar(DECKLIST, deck.url, found.rows is not None),
            *_by_type(deck),
            *_by_kind(deck),
            "</body>",
            "</html>",
            "",
        ]
    )


def _sim(asked: question.Question[Any], rows: sim_rows.Rows) -> list[str]:
    """Returns one question's box: what it asks, its verdict, its numbers."""
    row = rows[asked.folder]
    parts = [
        f'<div class="sim"><h3>{html.escape(sim_tables.plain(row["question"]))}'
        "</h3>"
    ]
    finding = asked.verdict_in(rows)
    if finding:
        parts.append(page_shell.finding(finding))
    tables = asked.tables_in(rows)
    if not tables:
        answer = sim_tables.plain(row["answer"])
        parts.append(f"<p>{html.escape(answer[:1].upper() + answer[1:])}</p>")
    for table in tables:
        numbers = len(table.head) if table.words else 1
        parts += _table(table.head, table.lines, numbers)
    key = asked.key_number_in(rows)
    if key:
        parts.append(f'<p class="note">{html.escape(key)}</p>')
    return [*parts, "</div>"]


def sims_page(found: deck_results.DeckResults) -> str:
    """Builds sims.html, from what a check found."""
    rows = found.by_folder
    parts = [
        *page_shell.head(f"Every sim's numbers: {found.title}"),
        f"<h1>Every sim's numbers: {html.escape(found.title)}</h1>",
        _checked(found),
        files_bar(SIMS, found.listing.url),
        "<p>Each box is one question the sims played your deck to answer: "
        "the short answer, then the numbers behind it. Your deck is always "
        "next to something: the benchmark deck (the videos' standard "
        "build), or your own deck with one thing changed.</p>",
        '<p class="note">&quot;Give or take&quot; is the margin of error: '
        "the games are random, so the real number is very likely within "
        "that much of the one shown.</p>",
    ]
    topics: dict[str, list[question.Question[Any]]] = {}
    for asked in questions.in_order(SHOWN_FIRST, questions.QUESTIONS.values()):
        if asked.folder in rows:
            topics.setdefault(asked.topic, []).append(asked)
    for topic, answered in topics.items():
        parts.append(f"<h2>{html.escape(topic)}</h2>")
        for asked in answered:
            parts += _sim(asked, rows)
    return "\n".join([*parts, "</body>", "</html>", ""])
