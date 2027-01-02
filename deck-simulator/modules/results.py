"""A deck's results folder: saves what a check found, and draws its pages.

The pages are drawn from a DeckResults, and everything in one is saved in the
folder's data/. So the pages can be drawn again from there, without Scryfall
or playing a game (analyze.py --redraw): the quick way to see a change to how
they look or read. It also means a results folder someone sends holds all
there is to know about its check:

    data/deck.json                the deck: every card, its counts, its rules
    data/classification.csv       how each card is sorted, for spreadsheets
    data/sims.json                every sim's answer, with all its numbers
    data/sims.csv                 the answers alone, for spreadsheets
    data/errors.txt               the full error of each sim that failed
    data/decklist-as-given.txt    a pasted or linked list, as it came

Typical use:

    results.save_deck(folder, found, cards)
    found.rows = run_sims.run_all(found.profile)
    results.save_sims(folder, found.rows)
    results.write_pages(folder, found)

    results.write_pages(folder, results.load(folder))    # draw them again
"""

import csv
import dataclasses
import os
import platform
from collections.abc import Mapping, Sequence
from typing import Any

from modules import (
    classify,
    deck_results,
    decklist,
    html_report,
    legality,
    questions,
    result_pages,
    rule_check,
    scryfall,
    sim_rows,
    typed_json,
    wording,
)

# The raw numbers go in this folder inside the results.
DATA = "data"
DECK, SIMS, ERRORS = "deck.json", "sims.json", "errors.txt"
CLASSIFICATION, SIMS_TABLE = "classification.csv", "sims.csv"
AS_GIVEN = "decklist-as-given.txt"
# What a check may leave out, so an earlier check's copy must go first.
SOMETIMES = (
    os.path.join(DATA, SIMS),
    os.path.join(DATA, SIMS_TABLE),
    os.path.join(DATA, ERRORS),
    result_pages.SIMS,
)
# Everything a check writes, or removes, in its results folder.
WRITTEN = (
    *SOMETIMES,
    os.path.join(DATA, DECK),
    os.path.join(DATA, CLASSIFICATION),
    os.path.join(DATA, AS_GIVEN),
    result_pages.REPORT,
    result_pages.DECKLIST,
    result_pages.LIST_FILE,
    result_pages.TEXT_FILE,
)
CLASSIFICATION_FIELDS = [
    "name",
    "listed_as",
    "qty",
    "mv",
    "kind",
    "tapped",
    "fetch",
    "why",
    "not_modeled",
    "waits_on",
]


class LoadError(ValueError):
    """A folder whose results can't be read back; it says why."""


def in_the_way(folder: str, source: str) -> list[str]:
    """Lists the files a check would replace that no check wrote.

    Args:
        folder: Where its results would go (--out).
        source: The decklist, which is left alone if it's in there.

    Returns:
        Their names, or [] if the folder is free or has an earlier check's
        results, which are replaced.
    """
    if os.path.isfile(os.path.join(folder, DATA, DECK)):
        return []
    return [
        name
        for name in WRITTEN
        if os.path.exists(os.path.join(folder, name))
        and not _is_list(os.path.join(folder, name), source)
    ]


def _is_list(path: str, list_file: str) -> bool:
    """Says whether a file is the decklist being checked."""
    return (
        os.path.isfile(path)
        and os.path.isfile(list_file)
        and os.path.samefile(path, list_file)
    )


def save_deck(
    folder: str,
    found: deck_results.DeckResults,
    cards: Mapping[str, scryfall.Card],
    as_given: str = "",
    options: Sequence[str] = (),
    list_file: str = "",
) -> None:
    """Saves the deck, how it's sorted and the rules it breaks.

    An earlier check's numbers are removed: a check without the sims mustn't
    leave the last one's.

    Args:
        folder: The deck's results folder, made if it's missing.
        found: What the check has found so far.
        cards: {name as listed: card}.
        as_given: A pasted or linked list's text. It's kept for what the
            tidy decklist.txt leaves out: which printing each card is, and
            the sideboard.
        options: How the check was asked for, as typed.
        list_file: The list's own file, which is never written over.
    """
    os.makedirs(os.path.join(folder, DATA), exist_ok=True)
    _remove_old(folder)
    if as_given:
        write_text(os.path.join(folder, DATA, AS_GIVEN), as_given)
    _write_decklist(folder, found, list_file)
    _write_table(
        os.path.join(folder, DATA, CLASSIFICATION),
        CLASSIFICATION_FIELDS,
        found.entries,
    )
    checked = found.checked
    deck = {
        "decklist": found.source,
        "short_name": found.short_name,
        "name": found.listing.name,
        "url": found.listing.url,
        "options": [wording.without_home(word) for word in options],
        "checked": checked.when.isoformat(timespec="seconds"),
        "banned_list": checked.banned_list,
        "commander": found.commander,
        "profile": found.profile,
        "size": checked.size,
        "extra": checked.extra,
        "not_found": checked.not_found,
        "problems": checked.problems,
        "legality": found.legal,
        "cards": [
            dict(entry, card=cards.get(entry["listed_as"]))
            for entry in found.entries
        ],
        "commander_cards": [
            cards[name] for name in found.commander if name in cards
        ],
        "groups": [_group_data(group) for group in found.listing.groups],
    }
    write_text(os.path.join(folder, DATA, DECK), typed_json.dumps(deck) + "\n")


def _group_data(group: decklist.Group) -> dict[str, Any]:
    """Returns a group as deck.json has it: "cards" has its cards' sorting."""
    return {
        "title": group.title,
        "lines": [
            {key: part for key, part in vars(line).items() if key != "entry"}
            for line in group.lines
        ],
    }


def _write_decklist(
    folder: str, found: deck_results.DeckResults, list_file: str
) -> None:
    """Writes decklist.txt, the deck by card type."""
    path = os.path.join(folder, result_pages.LIST_FILE)
    # With --out, the results can go in the folder the list itself is in.
    if not _is_list(path, list_file):
        write_text(path, decklist.as_text(found.listing))


def _remove_old(folder: str) -> None:
    """Removes what an earlier check left that this one may not write."""
    for name in SOMETIMES:
        path = os.path.join(folder, name)
        if os.path.isfile(path):
            os.remove(path)


def save_sims(folder: str, rows: list[sim_rows.Row]) -> None:
    """Saves every sim's answer and numbers, and the errors of any that failed.

    Args:
        folder: The deck's results folder, after save_deck.
        rows: The sims' rows (run_sims.run_all).
    """
    data = os.path.join(folder, DATA)
    _write_table(os.path.join(data, SIMS_TABLE), sim_rows.CSV_FIELDS, rows)
    write_text(os.path.join(data, SIMS), typed_json.dumps(rows) + "\n")
    failed = [row for row in rows if row.get("error")]
    if failed:
        write_text(os.path.join(data, ERRORS), _errors_text(failed))


def _errors_text(failed: list[sim_rows.Row]) -> str:
    """Returns errors.txt: what a bug report needs, one sim after another."""
    parts = [
        "These sims couldn't play this deck. It's a bug in the simulator, not "
        "in your deck.\nTo report it, send this whole folder: it holds the "
        "deck and every number.\n\n"
        f"Python {platform.python_version()} on {platform.platform()}"
    ]
    parts += [
        f"{row['folder']}: {row['question']}\n{row['error']}" for row in failed
    ]
    return "\n\n".join(parts)


def save_text(
    folder: str, found: deck_results.DeckResults, lines: list[str]
) -> None:
    """Saves report.txt: the lines printed on screen, under the deck's name."""
    heading = f"DECK CHECK: {found.title}"
    write_text(
        os.path.join(folder, result_pages.TEXT_FILE),
        "\n".join([heading, "=" * len(heading), "", *lines, ""]),
    )


def write_pages(folder: str, found: deck_results.DeckResults) -> list[str]:
    """Draws report.html, decklist.html and, if they were run, sims.html.

    Returns:
        The names of the pages written.
    """
    pages = {
        result_pages.REPORT: html_report.build(found),
        result_pages.DECKLIST: result_pages.decklist_page(found),
    }
    if found.rows is not None:
        pages[result_pages.SIMS] = result_pages.sims_page(found)
    for name, page in pages.items():
        write_text(os.path.join(folder, name), page)
    return list(pages)


def load(folder: str) -> deck_results.DeckResults:
    """Reads back what a check saved.

    Raises:
        LoadError: There's no saved check in the folder, it's damaged, or
            another version of the simulator saved it.
    """
    if not os.path.isfile(os.path.join(folder, DATA, DECK)):
        raise LoadError(
            f"There's no saved check in {folder} (it has no "
            f"{os.path.join(DATA, DECK)}). Give a deck's results folder, such "
            "as results/mydeck__2026_12_21_2204."
        )
    try:
        return _restored(_read(folder, DECK), _read(folder, SIMS))
    # What a part that's missing, or isn't what it should be, gives.
    except (AttributeError, KeyError, TypeError, ValueError) as error:
        reason = f"no {error}" if isinstance(error, KeyError) else str(error)
        raise LoadError(
            f"The results in {folder} are damaged or from another version of "
            f"the simulator ({reason}). Check the deck again to redraw its "
            "pages."
        ) from error


def _read(folder: str, name: str) -> Any:
    """Reads one of the data folder's JSON files, or None without it."""
    path = os.path.join(folder, DATA, name)
    if not os.path.isfile(path):
        return None
    with open(path, encoding="utf-8") as data:
        return typed_json.loads(data.read())


def _restored(deck: dict[str, Any], rows: Any) -> deck_results.DeckResults:
    """Turns deck.json and sims.json back into what was saved."""
    if any("too_cheap" not in card for card in deck["cards"]):
        # An older version's: the report would list some cards wrong.
        raise KeyError("too_cheap")
    entries = [
        {key: value for key, value in card.items() if key != "card"}
        for card in deck["cards"]
    ]
    groups = typed_json.restore(deck["groups"], list[decklist.Group], "groups")
    sorting = {entry["listed_as"]: entry for entry in entries}
    return deck_results.DeckResults(
        source=deck["decklist"],
        short_name=deck["short_name"],
        commander=deck["commander"],
        listing=decklist.Decklist(
            [
                dataclasses.replace(
                    group,
                    lines=[
                        dataclasses.replace(
                            line, entry=sorting.get(line.listed_as)
                        )
                        for line in group.lines
                    ],
                )
                for group in groups
            ],
            deck["name"],
            deck["url"],
        ),
        entries=entries,
        profile=typed_json.restore(
            deck["profile"], classify.Profile, "profile"
        ),
        checked=typed_json.restore(
            deck | {"when": deck["checked"]}, rule_check.RuleCheck, "deck"
        ),
        legal=typed_json.restore(
            deck["legality"], legality.Result | None, "legality"
        ),
        rows=None
        if rows is None
        else [
            _restored_row(row)
            for row in rows
            # An older version may have asked something this one doesn't.
            if row["folder"] in questions.QUESTIONS
        ],
    )


def _restored_row(data: dict[str, Any]) -> sim_rows.Row:
    """Reads a sim's row back, its details by its own question's class."""
    folder = data["folder"]
    row: sim_rows.Row = typed_json.restore(
        data | {"details": None}, sim_rows.Row, folder
    )
    if data["details"] is not None:
        shape = questions.QUESTIONS[folder].shape
        row["details"] = typed_json.restore(data["details"], shape, folder)
    return row


def _write_table(
    path: str, fields: list[str], lines: Sequence[Mapping[str, Any]]
) -> None:
    """Writes a CSV of these columns; what else a line holds is left out."""
    with open(path, "w", newline="", encoding="utf-8") as csv_file:
        writer = csv.DictWriter(
            csv_file, fieldnames=fields, extrasaction="ignore"
        )
        writer.writeheader()
        writer.writerows(lines)


def write_text(path: str, text: str) -> None:
    """Writes one of the results folder's files."""
    with open(path, "w", encoding="utf-8") as text_file:
        text_file.write(text)
