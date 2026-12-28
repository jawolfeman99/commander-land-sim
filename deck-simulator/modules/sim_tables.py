"""Lays out a sim's numbers as small tables with plain labels.

A row's answer packs every number into one line, for a spreadsheet. Each
question's own file lays the same numbers (its details) out as tables a person
can read, your deck beside what it's compared with. This is what those tables
share. The report, the sims page and report.txt all show the same ones, so a
number has one name and one number of decimals wherever it's read.

Typical use:

    table = sim_tables.compare(
        ["Your deck", "Only 4 ramp"], [yours, half], tuple(sim_tables.STATS)
    )
"""

import math
import re
from collections.abc import Sequence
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
        note: What to know to read it, shown under it.
    """

    head: list[str]
    lines: list[list[str]]
    words: bool = False
    yours: int | None = None
    note: str = ""


# What a game summary's numbers are called, and how they're written. Decks a
# land apart are stuck on 2 lands about as often: 2.4% of games, or 1.7%.
STATS: dict[sim_rows.StatKey, tuple[str, str]] = {
    "cmdr_turn": ("Commander cast on turn (average)", ".2f"),
    # The health check's Fast start, by the same name.
    "idle_t2_t4": (health.sign_for("idle_t2_t4").measure, ".1%"),
    "stuck_t4": ("Stuck on 2 lands on turn 4", ".1%"),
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
    """Lays out decks side by side, one line for each number all have.

    The same games on every side compare nothing (a deck with no ramp next to
    itself without any), so that table has no lines, and isn't shown.
    """
    if len(decks) > 1 and all(deck == decks[0] for deck in decks):
        return Table(["", *names], [])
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


def signs(
    decks: Sequence[tuple[str, sim_rows.GameStats]],
    benchmark: sim_rows.GameStats,
) -> Table:
    """Lays out how healthy some decks are, and the mana each one spends.

    A number that only luck keeps in its color gets a star, and the note says
    why.

    Args:
        decks: Each deck's name, and how it plays.
        benchmark: How the benchmark deck plays, which they're judged by.
    """
    played = [deck for _, deck in decks]
    compared = health.compare(played, benchmark)
    lines = [
        [
            f"{seen.sign.name}: "
            f"{seen.sign.measure[0].lower()}{seen.sign.measure[1:]}",
            *(
                f"{reading.label.icon} {reading.number}"
                + "*" * (reading.luck != "")
                for reading in seen.readings
            ),
        ]
        for seen in compared
    ]
    if all("spare" in deck for deck in played):
        mana = played[0]["spare"]["mana"]
        lines.append(
            [
                f"{mana} mana to spare on some turn by turn "
                f"{health.SPARE_TURN} (higher is better)",
                *(f"{health.spare_chance(deck):.0%}" for deck in played),
            ]
        )
    spent = compare([], played, ("spent_t1_t8", "spent_t1_t12"))
    lines += [
        [f"{name} (higher is better)", *numbers]
        for name, *numbers in spent.lines
    ]
    used = {reading.status for seen in compared for reading in seen.readings}
    marks = (
        f"{label.icon} {label.word.lower()}"
        for status, label in health.LABELS.items()
        # Only a few commanders have mana to spare on purpose.
        if status != health.ON_PURPOSE or status in used
    )
    stars = {
        reading.luck: f" * {reading.luck[0].upper()}{reading.luck[1:]}."
        for seen in compared
        for reading in seen.readings
        if reading.luck
    }
    return Table(
        ["Vital sign (lower is better)", *(name for name, _ in decks)],
        lines,
        note=", ".join(marks) + "." + "".join(stars.values()),
    )


class KeyNumber(NamedTuple):
    """The number a sim's answer turns on, as every page writes it.

    Attributes:
        label: What it is: "chance of an empty hand by turn 8".
        value: The number: "9.1%".
        margin: Its margin of error, "0.4%", or "" with none.
        low: The least it's very likely to be, "8.7%".
        high: The most.
        games: How many games it's from: "40,000 games", or "".
    """

    label: str
    value: str
    margin: str
    low: str
    high: str
    games: str

    def note(self) -> str:
        """Says it in short, for under a sim's tables."""
        return (
            f"{self.label[0].upper()}{self.label[1:]}: {self.value}"
            + (f", give or take {self.margin}" if self.margin else "")
            + (f" ({self.games})" if self.games else "")
        )

    def how_sure(self) -> str:
        """Says how sure it is, in a sentence."""
        came_out = f"How sure: {self.label} came out {self.value}"
        if not self.margin:
            return (
                f"{came_out} in a single run, with no margin of error (play "
                "in batches to get one)."
            )
        return (
            came_out
            + (f" over {self.games}" if self.games else "")
            + f", give or take {self.margin}, so the real number is very "
            f"likely between {self.low} and {self.high}."
        )


# A smaller margin than these can show is as good as none.
MOST_DECIMALS = 4


def key_number(row: sim_rows.Row, percent: bool) -> KeyNumber | None:
    """Writes out the number a sim's answer turns on, and how sure it is.

    It has as many decimals as its margin needs. An empty hand in 0.09 of
    games, "between 0.09 and 0.09", said nothing.

    Args:
        row: The sim's answer.
        percent: Whether it's a chance, written as a percentage.

    Returns:
        The number, or None if the answer has none.
    """
    value, margin, games = row["value"], row["margin"], row["games"]
    if isinstance(value, str) or not row["value_label"]:
        return None
    spread = 0.0 if isinstance(margin, str) else margin
    low, high = value - spread, value + spread
    scale, decimals, sign = 1, 2, ""
    if percent:
        scale, decimals, sign = 100, 1, "%"
        low, high = max(low, 0.0), min(high, 1.0)
    if spread:
        needed = -math.floor(math.log10(spread * scale))
        decimals = max(decimals, min(needed, MOST_DECIMALS))

    def written(number: float) -> str:
        # Adding 0 makes a rounded "-0.00" plain "0.00".
        rounded = round(number * scale, decimals) + 0.0
        return f"{rounded:.{decimals}f}{sign}"

    return KeyNumber(
        label=plain(row["value_label"]),
        value=written(value),
        margin="" if isinstance(margin, str) else written(spread),
        low=written(low),
        high=written(high),
        games=f"{games:,} games" if isinstance(games, int) else "",
    )
