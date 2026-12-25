"""Describes how the sorter sees each card, one line per card, and compares.

A card's line is its kind, the note on what the sims can't play, its place in
the command zone, a land's colors and what a draw engine waits for: everything
about one card that a change to the sorter's modules can move. check.py
compares the coverage cards' lines with expected/coverage.tsv, and
every_card.py compares every Commander-legal card's lines with a baseline
saved before a change.

Typical use:

    rows = card_rows.sort_cards(cards)
    for line in card_rows.compare(expected, rows, total=len(cards)):
        print(line)
"""

import collections
import os

from modules import (
    cardsort,
    commanders,
    draw_needs,
    land_cards,
    notes,
    scryfall,
)

# The Scryfall fields the sorter reads; a card file keeps only these.
FIELDS = (
    "name",
    "mana_cost",
    "cmc",
    "type_line",
    "oracle_text",
    "faces",
    "layout",
    "power",
    "produced_mana",
    "keywords",
)
# The line of a plain spell that can't be a commander (left out of files).
PLAIN = "spell\t\t\t"
# How many changed cards compare() lists before "... and N more".
SHOWN = 40


def command_zone(card: scryfall.Card) -> str:
    """Describes a card's place in the command zone: "commander partner".

    Args:
        card: The card's Scryfall data.

    Returns:
        "commander", "background" or nothing, then every way it pairs.
    """
    role = ""
    if commanders.can_command(card):
        role = "commander"
    elif commanders.is_background(card):
        role = "background"
    return " ".join(
        [role] + [" ".join(how) for how in commanders.pairings(card)]
    ).strip()


def card_row(card: scryfall.Card) -> str:
    """Returns a card's line: "kind<TAB>note<TAB>command zone<TAB>colors".

    A land's kind says whether it enters tapped and whether it fetches:
    "land tapped fetch" (Evolving Wilds). Card draw that waits for
    something has one more: "<TAB>you gain life; combat". every_card.py
    breaks one rule at a time (broken_sorter) to find the cards that rule
    decides.

    Args:
        card: The card's Scryfall data.
    """
    result = cardsort.classify_card(card)
    kind = result["kind"]
    note = notes.not_modeled(card, kind).text
    zone = command_zone(card)
    colors = (land_cards.land_colors(card) or "C") if kind == "land" else ""
    shown = kind + "".join(
        f" {flag}" for flag in ("tapped", "fetch") if result.get(flag)
    )
    waits = []
    if kind == "engine":
        waits = [need.words for need in draw_needs.needs(card)[0]]
    waits += filter(None, [draw_needs.depends_on(card, kind)])
    row = f"{shown}\t{note}\t{zone}\t{colors}"
    return row + ("\t" + "; ".join(waits) if waits else "")


def sort_cards(cards: dict[str, scryfall.Card]) -> dict[str, str]:
    """Returns {name: line} for every card, plain spells included."""
    return {name: card_row(card) for name, card in cards.items()}


def read_rows(path: str) -> dict[str, str]:
    """Reads a file of "name<TAB>line" rows; a missing card is a plain spell."""
    rows = {}
    with open(path, encoding="utf-8") as saved:
        for line in saved:
            name, _, rest = line.rstrip("\n").partition("\t")
            rows[name] = rest
    return rows


def write_rows(path: str, rows: dict[str, str], plain: bool = False) -> None:
    """Writes rows sorted by name.

    Args:
        path: The file to write.
        rows: {name: line}.
        plain: Also write plain spells (a baseline does, to tell new cards
            from plain ones); expected files leave them out.
    """
    os.makedirs(os.path.dirname(path), exist_ok=True)
    with open(path, "w", encoding="utf-8", newline="\n") as out:
        out.write(
            "".join(
                f"{name}\t{line}\n"
                for name, line in sorted(rows.items())
                if plain or line != PLAIN
            )
        )


def show(line: str) -> str:
    """Shows a line for people: "land WU (note) [commander]"."""
    kind, note, zone, colors, waits = [*line.split("\t"), "", "", "", ""][:5]
    return (
        kind
        + (f" {colors}" if colors else "")
        + (f" ({note})" if note else "")
        + (f" [{zone}]" if zone else "")
        + (f", draws from: {waits}" if waits else "")
    )


def short(line: str) -> str:
    """Shows how a card sorts, without its note: "land tapped WU"."""
    kind, _, _, colors = [*line.split("\t"), "", "", ""][:4]
    return kind + (f" {colors}" if colors else "")


def what_moved(before: str, after: str) -> str:
    """Names what changed between two lines: "rock -> spell", "note", ..."""
    was, now = before.split("\t"), after.split("\t")
    if was[0] != now[0]:
        return f"{was[0]} -> {now[0]}"
    if was[2:3] != now[2:3]:
        return "command zone"
    if was[3:4] != now[3:4]:
        return "land colors"
    return "what it draws from" if was[4:] != now[4:] else "note"


def changed(expected: dict[str, str], actual: dict[str, str]) -> list[str]:
    """Returns the names, sorted, whose line differs (missing = plain)."""
    return sorted(
        name
        for name in set(expected) | set(actual)
        if expected.get(name, PLAIN) != actual.get(name, PLAIN)
    )


def compare(
    expected: dict[str, str],
    actual: dict[str, str],
    label: str,
    total: int,
    most: int | None = SHOWN,
) -> list[str]:
    """Describes every card sorted differently from expected.

    Args:
        expected: {name: line} saved earlier.
        actual: {name: line} now.
        label: What was sorted, for the first line ("coverage").
        total: How many cards were sorted.
        most: How many changed cards to list, or None for every one.

    Returns:
        No lines if nothing moved; else a summary line, then one line per
        changed card.
    """
    names = changed(expected, actual)
    if not names:
        return []
    moves = collections.Counter(
        what_moved(expected.get(name, PLAIN), actual.get(name, PLAIN))
        for name in names
    )
    lines = [
        f"{label}: {len(names)} of {total} cards sorted differently: "
        + ", ".join(f"{move} {count}" for move, count in moves.most_common())
    ]
    listed = names[:most]
    for name in listed:
        was, now = expected.get(name, PLAIN), actual.get(name, PLAIN)
        lines.append(f"    {name}: {show(was)} -> {show(now)}")
    if len(names) > len(listed):
        lines.append(f"    ... and {len(names) - len(listed)} more")
    return lines
