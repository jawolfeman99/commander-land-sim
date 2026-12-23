"""Lays out a sim's numbers as small tables with plain labels.

A row's answer packs every number into one line, for a spreadsheet. Each
question's own file lays the same numbers (its details) out as tables a person
can read, your deck beside what it's compared with. This is what those tables
share. The sims page (result_pages.sims_page) and report.txt both show them.

Typical use:

    table = sim_tables.compare(
        ["Your deck", "Only 4 ramp"], [yours, half], tuple(sim_tables.STATS)
    )
"""

import re
from typing import NamedTuple

from modules import health, sim_rows


class Table(NamedTuple):
    """A table.

    Attributes:
        head: Its column names.
        lines: Its lines, a cell for each column.
        words: Whether every column holds words; if not, the ones after the
            first hold numbers.
        yours: Which line is your deck's, among other versions of it.
    """

    head: list[str]
    lines: list[list[str]]
    words: bool = False
    yours: int | None = None


# What a game summary's numbers are called, and how they're written.
STATS: dict[sim_rows.StatKey, tuple[str, str]] = {
    "cmdr_turn": ("Commander cast on turn (average)", ".2f"),
    "no_spell_t1_t4": ("No spell cast by turn 4", ".0%"),
    "stuck_t4": ("Stuck on 2 lands on turn 4", ".0%"),
    "missed_t1_t6": ("Land drops missed, turns 1-6", ".2f"),
    "spent_t1_t6": ("Mana spent, turns 1-6", ".1f"),
    "spent_t1_t8": ("Mana spent, turns 1-8", ".1f"),
    "spent_t1_t10": ("Mana spent, turns 1-10", ".1f"),
    "spent_t1_t12": ("Mana spent, turns 1-12", ".1f"),
    "wasted_t1_t8": ("Mana left unused, turns 1-8", ".1f"),
    "empty_t8": ("Hand empty by turn 8", ".0%"),
    "mulls": ("Mulligans per game", ".2f"),
}


def plain(text: str) -> str:
    """Spells out a sim's shorthand: "T1-8" is "turns 1-8"."""
    text = (
        text.replace("videos' typical deck", "benchmark deck")
        .replace("typical deck", "benchmark deck")
        .replace("yours / typical", "yours / benchmark")
    )
    text = re.sub(r"\bT(\d+)-T?(\d+)\b", r"turns \1-\2", text)
    return re.sub(r"\bT(\d+)\b", r"turn \1", text)


def compare(
    names: list[str],
    decks: list[sim_rows.GameStats],
    keys: tuple[sim_rows.StatKey, ...] = tuple(STATS),
) -> Table:
    """Lays out decks side by side, one line for each number all have."""
    return Table(
        ["", *names],
        [
            [
                STATS[key][0],
                *(format(deck[key], STATS[key][1]) for deck in decks),
            ]
            for key in keys
            if all(key in deck for deck in decks)
        ],
    )


def by_lands(by_count: dict[int, sim_rows.GameStats], yours: int) -> Table:
    """Lays out how the deck plays with each land count."""
    keys: tuple[sim_rows.StatKey, ...] = (
        "spent_t1_t8",
        "spent_t1_t12",
        "stuck_t4",
        "missed_t1_t6",
    )
    keys = tuple(
        key for key in keys if all(key in deck for deck in by_count.values())
    )
    counts = sorted(by_count)
    return Table(
        ["Lands", *(STATS[key][0] for key in keys)],
        [
            [
                f"{lands} (yours)" if lands == yours else str(lands),
                *(format(by_count[lands][key], STATS[key][1]) for key in keys),
            ]
            for lands in counts
        ],
        yours=counts.index(yours),
    )


def signs(decks: list[tuple[str, sim_rows.GameStats]]) -> Table:
    """Lays out the vital signs of some decks side by side."""
    return Table(
        ["Vital sign (lower is better)", *(name for name, _ in decks)],
        [
            [
                sign.measure,
                *(health.show(sign, deck[sign.key]) for _, deck in decks),
            ]
            for sign in health.SIGNS
        ],
    )


def key_number(row: sim_rows.Row) -> str:
    """Says the number a sim's answer turns on, and how sure it is."""
    value, margin = row["value"], row["margin"]
    if isinstance(value, str) or not row["value_label"]:
        return ""
    text = f"{plain(row['value_label'])}: {value:.3g}"
    text = text[0].upper() + text[1:]
    if not isinstance(margin, str):
        text += f", give or take {margin:.2g}"
    games = row["games"]
    return text + (f" ({games:,} games)" if isinstance(games, int) else "")
