"""What's printed on the screen, and kept for report.txt.

Typical use:

    log = text_report.Tee()
    log.section("Rules and bracket")
    text_report.log_answers(rows, log)
    log.lines                                   # report.txt's lines
"""

import textwrap
from typing import Any

from modules import (
    advice,
    cardtext,
    classify,
    console,
    deckfile,
    draw_needs,
    legality,
    partners,
    question,
    questions,
    result_pages,
    rule_check,
    scryfall,
    sim_rows,
    sim_tables,
    wording,
)

# The text report's width.
WIDTH = 88
# A column of words is this wide.
TEXT_COLUMN = 60
# The least room its first column gets, even if a line then runs too long.
NAME_COLUMN = 12


class Tee:
    """Prints each line and keeps it for report.txt."""

    def __init__(self) -> None:
        """Starts with no lines."""
        self.lines: list[str] = []

    def __call__(self, line: str = "") -> None:
        """Prints text and keeps it, clearing any progress line first.

        A line too long to read is wrapped, set in under its start.
        """
        console.clear_progress()
        for part in line.split("\n"):
            indent = " " * (len(part) - len(part.lstrip()))
            wrapped = [part]
            if len(part) > WIDTH:
                wrapped = textwrap.wrap(
                    part.strip(),
                    WIDTH,
                    initial_indent=indent,
                    subsequent_indent=indent + "  ",
                    break_long_words=False,
                    break_on_hyphens=False,
                )
            for piece in wrapped:
                print(piece, flush=True)
                self.lines.append(piece)

    def section(self, title: str) -> None:
        """Starts a part of the report with an underlined heading."""
        self(f"\n{title.upper()}\n{'-' * len(title)}")


def log_rules(
    checked: rule_check.RuleCheck,
    said: list[str],
    companion: list[str],
    legal: legality.Result | None,
    fetched: str,
    log: Tee,
) -> None:
    """Reports every way the deck breaks the rules, then its bracket.

    Args:
        checked: What rule_check.check found.
        said: What the commander changes about deck building, in words.
        companion: The deck's companion, if it has one.
        legal: legality.check's result, or None without the lists.
        fetched: When the lists were fetched.
        log: The report.
    """
    log(
        f"Checked {rule_check.time_words(checked.when)}: "
        f"{rule_check.verdict(checked)} {rule_check.basis(checked)}\n"
    )
    _log_problems(checked, log)
    for line in said:
        log(f"Deck-building rule from your commander: {line}.")
    if companion:
        log(
            f"Companion (outside the deck, not played by the sims): "
            f"{', '.join(companion)}"
        )
    if legal:
        for line in legality.describe(legal, fetched, checked.when.date()):
            log(line)
    else:
        log(
            "Note: no banned or Game Changer lists saved yet, and --offline: "
            "skipped."
        )


def _log_problems(checked: rule_check.RuleCheck, log: Tee) -> None:
    """Reports what's wrong with the deck and how to fix it.

    Args:
        checked: What rule_check.check found.
        log: The report.
    """
    if checked.illegal:
        log("THIS DECK ISN'T LEGAL IN COMMANDER:")
        for problem in checked.illegal:
            log(f"  - {problem.text} {problem.fix}")
    if checked.unsure:
        log("CHECK YOUR LIST:")
        for problem in checked.unsure:
            log(f"  - {problem.text} {problem.fix}")
    if checked.problems:
        log()
    elif checked.banned_list:
        log(rule_check.PASSES.format(size=checked.size))


def log_size(
    deck_profile: classify.Profile,
    fitted: classify.Profile,
    one_off: bool,
    sims_wanted: bool,
    log: Tee,
) -> None:
    """Says what the sims do about a deck that isn't 99 cards.

    Args:
        deck_profile: The deck as listed.
        fitted: The deck as the sims play it (classify.fit_to).
        one_off: The deck isn't the size its commander asks for.
        sims_wanted: The sims are to be played, not only the cards sorted.
        log: The report.
    """
    cards = deck_profile["cards"]
    if one_off and fitted is deck_profile and cards >= classify.MIN_CARDS:
        log(
            "Note: the sims always play a 99-card library, so being one card "
            "off barely changes the numbers below."
        )
    if cards < classify.MIN_CARDS and sims_wanted:
        log(
            f"Note: only {cards} cards, too few to play as a Commander deck "
            f"(the sims need at least {classify.MIN_CARDS}). The cards are "
            f"sorted below; the sims are skipped."
        )
    if fitted is deck_profile:
        return
    direction = "down" if fitted["fitted_from"] > deckfile.SIM_LIBRARY else "up"
    log(
        f"Note: the sims play a 99-card library, so your "
        f"{fitted['fitted_from']} cards are scaled {direction} to 99 with "
        f"the same share of lands, ramp, draw and spells. Chances per draw "
        f"stay the same."
    )


def log_sorting(
    deck_profile: classify.Profile,
    entries: list[classify.Entry],
    no_commander_ability: bool,
    log: Tee,
) -> None:
    """Reports the deck as the sims see it, and the cards behind each kind."""
    log.section("How the sims count your deck")
    for line in _counts(deck_profile):
        log(line)
    if pairs := partners.words(len(deck_profile.get("partners", []))):
        log(f"  {pairs}")
    if no_commander_ability:
        log(
            "  Your commander does nothing once it's cast "
            "(--no-commander-ability)."
        )
    elif deck_profile.get("commander_ability_notes"):
        log(
            (
                "  Your commanders' abilities: "
                if classify.is_pair(deck_profile)
                else "  Your commander's own ability: "
            )
            + "; ".join(deck_profile["commander_ability_notes"])
            + "."
        )
        if deck_profile.get("commander_missed"):
            log(
                "  So a plan the sims suggest may be off: weigh it against how "
                "your games really go."
            )
    for heading, cards in (
        (
            "  The sims have no card for these, so your deck is faster than "
            "they show:",
            classify.not_modeled(entries, too_cheap=False),
        ),
        (
            "  These cost more than the sims charge, or need something first, "
            "so your deck is a bit slower than they show:",
            classify.not_modeled(entries, too_cheap=True),
        ),
        (f"  {draw_needs.GUESS}:", draw_needs.guesses(entries)),
    ):
        if cards:
            log(heading)
        for why, names in cards.items():
            log(f"    {wording.join_names(names)}: {why}")
    log()
    for kind, (label, _, _) in result_pages.KINDS.items():
        title = label
        if kind == "spell":
            continue
        group = [entry for entry in entries if entry["kind"] == kind]
        if kind == "land":
            title = "Lands that enter tapped or find another land"
            group = [
                entry for entry in group if entry["tapped"] or entry["fetch"]
            ]
        if group:
            count = sum(entry["qty"] for entry in group)
            log(
                f"  {title} ({count}): "
                + wording.join_names([_listing(entry) for entry in group])
            )


def _counts(deck: classify.Profile) -> list[str]:
    """Returns the deck's makeup, a line for each part of it."""
    parts = [
        (
            "Lands",
            deck["lands"],
            f"{deck['tapped']} enter tapped, {deck['fetches']} find another "
            "land",
        ),
        ("Ramp", deck["ramp"], "mana rocks, mana creatures and land ramp"),
        ("Card draw", deck["draw"], "draw spells and draw engines"),
        (
            "Other spells",
            classify.other_spells(deck),
            f"all nonland cards cost {deck['avg']:.2f} mana on average",
        ),
    ]
    names = " and ".join(deck.get("commander_names") or []) or "none found"
    return [
        f"  {part:<13}{count:>3}   {what}" for part, count, what in parts
    ] + [f"  {'Commander':<13}      {names} ({classify.cost_words(deck)})"]


def _listing(entry: classify.Entry) -> str:
    """Returns one card as the report lists it: "Evolving Wilds (fetch)"."""
    text = cardtext.called(entry)
    text += f" x{entry['qty']}" if entry["qty"] > 1 else ""
    if entry["kind"] == "land" and entry["fetch"]:
        text += " (tapped, fetch)" if entry["tapped"] else " (fetch)"
    return text


def table_text(table: sim_tables.Table) -> list[str]:
    """Lines a table up in plain text, wrapping long names and headings."""
    count = len(table.head)
    rows = [table.head, *table.lines]
    # The numbers' columns are as wide as they need, with headings wrapped at
    # about 16 letters, or 11; the first column gets what's left.
    most = 16 if count <= 4 else 11
    widths = [
        TEXT_COLUMN
        if table.words
        else max(
            *(len(row[i]) for row in table.lines),
            *map(len, table.head[i].split()),
            min(most, len(table.head[i])),
        )
        for i in range(1, count)
    ]
    first = min(
        max(len(row[0]) for row in rows),
        max(NAME_COLUMN, WIDTH - 4 - sum(widths) - 3 * len(widths)),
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
                        + (
                            text.ljust(width)
                            if table.words
                            else text.rjust(width)
                        )
                        for text, width in zip(part[1:], widths, strict=True)
                    )
                ).rstrip()
            )
        if number == 0:
            lines.append("    " + "-" * (first + sum(widths) + 3 * len(widths)))
    if table.note:
        inset = " " * 4
        lines += [
            "",
            *textwrap.wrap(
                table.note,
                WIDTH,
                initial_indent=inset,
                subsequent_indent=inset,
            ),
        ]
    return lines


def log_answers(rows: list[sim_rows.Row], log: scryfall.Log) -> None:
    """Reports every question's answer, once all of them are in.

    One can say how the plan goes against it, or a question after it.
    """
    by_folder = {row["folder"]: row for row in rows}
    for folder in by_folder:
        log(sim_text(questions.QUESTIONS[folder], by_folder))


def sim_text(asked: question.Question[Any], rows: sim_rows.Rows) -> str:
    """Writes one question's answer: what it asked, its verdict, its numbers.

    Args:
        asked: The question.
        rows: Every row, its own among them.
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
    for note in (asked.counts_in(rows), asked.note_in(rows)):
        if note:
            lines += [
                "",
                *textwrap.wrap(
                    note, WIDTH, initial_indent="  ", subsequent_indent="  "
                ),
            ]
    return "\n".join(lines) + "\n"
