r"""Lays out each sim's numbers as small tables with plain labels.

A row's answer packs every number into one line, for a spreadsheet. Here the
same numbers (its details) become a table a person can read: a line for each
thing measured, your deck beside what it's compared with. The sims page
(result_pages.sims_page) and report.txt both show these.

Typical use:

    for table in sim_tables.tables(row):
        print("\\n".join(sim_tables.table_text(table)))
"""

import re
import textwrap
from collections.abc import Callable
from typing import NamedTuple

from modules import advice, health, mana_budget, sim_rows

# The text report's width.
WIDTH = 88
# A column of words is this wide.
TEXT_COLUMN = 60
# The most swaps listed.
SHOWN_SWAPS = 8


class Table(NamedTuple):
    """A table: its column names, and its lines of cells."""

    head: list[str]
    lines: list[list[str]]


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
# The sims by topic, in the order they're shown.
TOPICS = {
    "Your whole deck": ("your-deck", "plan", "trade-offs", "best-change"),
    "Lands and colors": (
        "land-sweep",
        "curve",
        "landsim",
        "tapped",
        "colors",
        "bonus-04",
    ),
    "Ramp and card draw": ("ramp", "card-draw"),
    "Your commander": ("bonus-01",),
    "Opening hands: keep or mulligan?": (
        "two-land-hand",
        "slow-hand",
        "solring",
        "five-lands",
        "missing-color",
    ),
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


def _compare(
    names: list[str],
    decks: list[sim_rows.GameStats],
    keys: tuple[sim_rows.StatKey, ...],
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


def _gain(value: float) -> str:
    """Writes mana gained or lost: +0.3, -0.1 or 0.0."""
    text = f"{value:+.1f}"
    return "0.0" if text in ("+0.0", "-0.0") else text


def _by_lands(by_lands: dict[int, sim_rows.GameStats], yours: int) -> Table:
    """Lays out how the deck plays with each land count."""
    keys: tuple[sim_rows.StatKey, ...] = (
        "spent_t1_t8",
        "spent_t1_t12",
        "stuck_t4",
        "missed_t1_t6",
    )
    keys = tuple(
        key for key in keys if all(key in deck for deck in by_lands.values())
    )
    return Table(
        ["Lands", *(STATS[key][0] for key in keys)],
        [
            [
                f"{lands} (yours)" if lands == yours else str(lands),
                *(format(deck[key], STATS[key][1]) for key in keys),
            ]
            for lands, deck in sorted(by_lands.items())
        ],
    )


def _your_deck(every: sim_rows.AllDetails) -> list[Table]:
    """Your deck next to the benchmark deck."""
    whole = every["your-deck"]
    return [
        _compare(
            ["Your deck", "Benchmark deck"],
            [whole["yours"], whole["typical"]],
            tuple(STATS),
        ),
        Table(*mana_budget.table(whole["yours"], whole["typical"])),
    ]


def _land_sweep(every: sim_rows.AllDetails) -> list[Table]:
    """Your deck by land count."""
    return [
        _by_lands(every["land-sweep"]["by_lands"], every["land-sweep"]["lands"])
    ]


def _best_change(every: sim_rows.AllDetails) -> list[Table]:
    """The best one-card swaps."""
    return [
        Table(
            ["Swap", "Extra mana by turn 8", "By turn 12"],
            [
                [
                    swap["swap"][:1].upper() + swap["swap"][1:],
                    _gain(swap["t8"]),
                    _gain(swap["t12"]),
                ]
                for swap in every["best-change"]["swaps"][:SHOWN_SWAPS]
            ],
        )
    ]


def _plan(every: sim_rows.AllDetails) -> list[Table]:
    """The best plans, and the vital signs each one leaves."""
    plan = every["plan"]
    changes = []
    for number, best in enumerate(plan["plans"], start=1):
        words = ", and ".join(health.short_step(s) for s in best["steps"])
        changes.append([f"Plan {number}", f"Swap {words}"])
    decks = [
        ("Your deck now", plan["yours"]),
        *(
            (name, best["result"])
            for (name, _), best in zip(changes, plan["plans"], strict=True)
        ),
        ("Benchmark deck", plan["standard"]),
    ]
    return [
        Table(["Plan", "What it changes"], changes),
        _signs(decks),
    ]


def _signs(decks: list[tuple[str, sim_rows.GameStats]]) -> Table:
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


def _trade_offs(every: sim_rows.AllDetails) -> list[Table]:
    """Your deck changed each way: its vital signs, and its mana."""
    trades = every["trade-offs"]
    decks = [
        ("Your deck now", trades["yours"]),
        *(
            (health.WAY_NAMES[trade["way"]], trade["result"])
            for trade in trades["ways"]
        ),
    ]
    spent = [
        [name, *(f"{deck[key]:.1f}" for _, deck in decks)]
        for key, name, _ in health.SPENT
    ]
    return [
        Table(
            ["Version", "What it changes"],
            [
                [
                    health.WAY_NAMES[trade["way"]],
                    "Swap " + health.short_swaps(trade["steps"]),
                ]
                for trade in trades["ways"]
            ],
        ),
        _signs(decks),
        Table(["Higher is better", *(name for name, _ in decks)], spent),
    ]


def _landsim(every: sim_rows.AllDetails) -> list[Table]:
    """Chances of having mana and lands on time, by turn."""
    chances = every["landsim"]
    return [
        Table(
            ["Turn", "At least that much mana", "Every land drop so far"],
            [
                [str(turn), f"{mana:.0%}", f"{drops:.0%}"]
                for turn, (mana, drops) in enumerate(
                    zip(
                        chances["on_curve"], chances["all_drops"], strict=False
                    ),
                    start=1,
                )
            ],
        )
    ]


def _hand(folder: sim_rows.HandFolder) -> Callable[..., list[Table]]:
    """Returns the function that lays out one opening hand's numbers."""

    def table(every: sim_rows.AllDetails) -> list[Table]:
        hand = every[folder]
        lines = [
            [
                STATS["spent_t1_t8"][0],
                f"{hand['keep']:.1f}",
                f"{hand['mulligan']:.1f}",
            ]
        ]
        for key, label in (
            ("stuck_t4", STATS["stuck_t4"][0]),
            ("colors_by_t4", "All your colors by turn 4"),
        ):
            if key in hand:
                keep, mulligan = hand[key]  # type: ignore[literal-required]
                lines.append([label, f"{keep:.0%}", f"{mulligan:.0%}"])
        return [Table(["", "If you keep", "If you mulligan"], lines)]

    return table


def _ramp(every: sim_rows.AllDetails) -> list[Table]:
    """Your ramp next to half of it."""
    ramp = every["ramp"]
    return [
        _compare(
            [f"Your {ramp['ramp']} ramp", f"Only {ramp['half']}"],
            [ramp["yours"], ramp["with_half"]],
            tuple(STATS),
        )
    ]


def _card_draw(every: sim_rows.AllDetails) -> list[Table]:
    """Your card draw next to none."""
    draw = every["card-draw"]
    return [
        _compare(
            [f"Your {draw['draw']} draw cards", "None"],
            [draw["with_draw"], draw["no_draw"]],
            tuple(STATS),
        )
    ]


def _curve(every: sim_rows.AllDetails) -> list[Table]:
    """One land more or fewer."""
    return [_by_lands(every["curve"]["by_lands"], every["curve"]["lands"])]


def _tapped(every: sim_rows.AllDetails) -> list[Table]:
    """Your tapped lands next to none."""
    lands = every["tapped"]
    return [
        _compare(
            [f"Your {lands['tapped']} tapped lands", "All untapped"],
            [lands["with_tapped"], lands["all_untapped"]],
            tuple(STATS),
        )
    ]


def _fixing(every: sim_rows.AllDetails) -> list[Table]:
    """Your colors: the cost of missing one, and what makes each."""
    fixing = every["colors"]
    games = _compare(
        ["Your lands", "If every land made every color"],
        [fixing["yours"], fixing["perfect"]],
        ("cmdr_turn", "spent_t1_t8", "spent_t1_t12"),
    )
    stuck = [f"{cards:.1f}" for cards in fixing["stuck_t5"]]
    games.lines.append(["Cards in hand with no color for, turn 5", *stuck])
    return [
        games,
        Table(
            ["Color", "Lands that make it", "Cards that need it"],
            [
                [
                    advice.COLOR_NAMES.get(color, color).capitalize(),
                    str(fixing["lands_by_color"].get(color, 0)),
                    str(fixing["cards_by_color"].get(color, 0)),
                ]
                for color in fixing["colors"]
            ],
        ),
        Table(
            ["By turn", "All your colors"],
            [
                [str(turn), f"{chance:.0%}"]
                for turn, chance in sorted(fixing["colors_by_turn"].items())
            ],
        ),
    ]


def _commander(every: sim_rows.AllDetails) -> list[Table]:
    """The chance your commander is out, by turn."""
    return [
        Table(
            ["By turn", "Commander cast"],
            [
                [str(turn), f"{chance:.0%}"]
                for turn, chance in sorted(every["bonus-01"]["by_turn"].items())
            ],
        )
    ]


def _thinning(every: sim_rows.AllDetails) -> list[Table]:
    """Spells drawn with your fetch lands and without."""
    thin = every["bonus-04"]
    return [
        Table(
            ["", f"With your {thin['fetches']}", "Without them"],
            [
                [
                    "Spells drawn, turns 1-8",
                    f"{thin['with_fetches']:.2f}",
                    f"{thin['no_fetches']:.2f}",
                ]
            ],
        )
    ]


TABLES: dict[str, Callable[[sim_rows.AllDetails], list[Table]]] = {
    "your-deck": _your_deck,
    "land-sweep": _land_sweep,
    "best-change": _best_change,
    "plan": _plan,
    "trade-offs": _trade_offs,
    "landsim": _landsim,
    "two-land-hand": _hand("two-land-hand"),
    "ramp": _ramp,
    "card-draw": _card_draw,
    "curve": _curve,
    "slow-hand": _hand("slow-hand"),
    "solring": _hand("solring"),
    "tapped": _tapped,
    "five-lands": _hand("five-lands"),
    "bonus-01": _commander,
    "bonus-04": _thinning,
    "missing-color": _hand("missing-color"),
    "colors": _fixing,
}


def tables(row: sim_rows.Row) -> list[Table]:
    """Returns one sim's numbers as tables, or [] if it has none."""
    if not row["details"] or row["folder"] not in TABLES:
        return []
    found = TABLES[row["folder"]](sim_rows.details_of({row["folder"]: row}))
    return [table for table in found if table.lines]


def key_number(row: sim_rows.Row) -> str:
    """Says the number a sim's answer turns on, and how sure it is."""
    value, margin = row["value"], row["margin"]
    # A plan's number (how far past healthy the signs are, added up) means
    # nothing to a reader: its table says it.
    if isinstance(value, str) or not row["value_label"]:
        return ""
    if row["folder"] == "plan":
        return ""
    text = f"{plain(row['value_label'])}: {value:.3g}"
    text = text[0].upper() + text[1:]
    if not isinstance(margin, str):
        text += f", give or take {margin:.2g}"
    games = row["games"]
    return text + (f" ({games:,} games)" if isinstance(games, int) else "")


def table_text(table: Table) -> list[str]:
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


def row_text(row: sim_rows.Row, rows: sim_rows.Rows) -> str:
    """Writes one sim's answer for the text report.

    Args:
        row: The sim's row.
        rows: Every row so far, which its verdict may read.
    """
    lines = [
        *textwrap.wrap(f"{plain(row['question'])}  [{row['folder']}]", WIDTH)
    ]
    found = tables(row)
    if not found:
        answer = plain(row["answer"])
        lines += textwrap.wrap(
            answer[:1].upper() + answer[1:],
            WIDTH,
            initial_indent="  ",
            subsequent_indent="  ",
        )
    finding = advice.verdict(row["folder"], rows)
    if finding:
        icon, word = advice.STATUS_LABELS[finding["status"]]
        lines += textwrap.wrap(
            f"{icon} {word}: {finding['title']}. {finding['text']}",
            WIDTH,
            initial_indent="  ",
            subsequent_indent="    ",
        )
    for table in found:
        lines += ["", *table_text(table)]
    key = key_number(row)
    if key:
        lines += [
            "",
            *textwrap.wrap(
                key, WIDTH, initial_indent="  ", subsequent_indent="  "
            ),
        ]
    return "\n".join(lines) + "\n"
