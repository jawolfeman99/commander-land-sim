"""What the checks share: where the test data is, and counting what fails.

Typical use:

    results = support.Results("overrides")
    for spec, expected in CASES:
        if read(spec) != expected:
            results.fail(f"{spec!r}: got {read(spec)}")
    return results.finish(len(CASES))
"""

import datetime
import json
import os
from collections.abc import Iterable
from typing import Any, cast

from modules import classify, scryfall, sim_rows, typed_json

TESTS = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))


DECKS = os.path.join(TESTS, "decks")


EXPECTED = os.path.join(TESTS, "expected")


# What each test deck sorted as, a file for each topic (decks.TOPICS).
EXPECTED_DECKS = os.path.join(EXPECTED, "decks")


CARDS = os.path.join(TESTS, "cards.json")


# The banned and Game Changer lists as of the date inside, so results don't
# change when Wizards updates them. To test a newer list, copy
# cache/card_lists.json here and --update.
LISTS = os.path.join(TESTS, "card_lists.json")


# A few cards for each way the sorter files a card, and their sorting.
COVERAGE = os.path.join(TESTS, "coverage_cards.json")


COVERAGE_EXPECTED = os.path.join(EXPECTED, "coverage.tsv")


# The cards most decks play, checked by hand once: EDHREC's 1,500 most-played
# cards and 300 most-played lands of the past two years, and the lands and
# mana artifacts it lists (2026-12-20). A land's line names its flags:
# "land tapped fetch".
POPULAR = os.path.join(TESTS, "popular_cards.json")


POPULAR_EXPECTED = os.path.join(EXPECTED, "popular.tsv")


# Cards sorted a certain way on purpose, with the reason (judgments.tsv), and
# the data of those no other pinned file holds.
JUDGMENTS = os.path.join(TESTS, "judgments.tsv")


JUDGED = os.path.join(TESTS, "judged_cards.json")


# "Today" for the tests, so a previewed card stays unreleased in them after
# its real release day.
TEST_DAY = "2026-12-17"
# A damaged file's text: lists inside lists, deeper than Python can read.
TOO_DEEP = "[" * 100_000
# When a made-up check was made.
CHECKED = datetime.datetime(
    2026, 12, 17, 9, 5, tzinfo=datetime.timezone(datetime.timedelta(hours=-8))
)


class Results:
    """Counts what fails in one check, and prints it."""

    def __init__(self, label: str) -> None:
        """Starts a check.

        Args:
            label: The check's name, at the start of each line it prints.
        """
        self.label = label
        self.failed = 0

    def fail(self, what: str) -> None:
        """Counts and prints one thing that's wrong."""
        self.failed += 1
        print(f"FAIL {self.label}: {what}")

    def finish(self, total: int, said: str = "right") -> int:
        """Prints how many of the check's cases passed.

        Args:
            total: How many there were.
            said: What a case that passed is ("read right").

        Returns:
            How many failed.
        """
        print(f"{self.label}: {total - self.failed} of {total} {said}")
        return self.failed


def tally(label: str, checks: Iterable[tuple[str, bool]]) -> int:
    """Counts a list of (what must hold, whether it does) checks."""
    results = Results(label)
    total = 0
    for what, passed in checks:
        total += 1
        if not passed:
            results.fail(what)
    return results.finish(total)


def read_json(path: str) -> Any:
    """Reads one of the tests' data files."""
    with open(path, encoding="utf-8") as data_file:
        return json.load(data_file)


def read_judgments() -> list[list[str]]:
    """Reads judgments.tsv: [card, how it sorts, note, why] for each line."""
    with open(JUDGMENTS, encoding="utf-8") as judged:
        return [
            line.rstrip("\n").split("\t")
            for line in judged
            if line.strip() and not line.startswith("#")
        ]


def made_up_card(
    name: str, type_line: str, mana_value: int, text: str
) -> scryfall.Card:
    """Returns a made-up card as Scryfall would send it."""
    return {
        "name": name,
        "type_line": type_line,
        "cmc": mana_value,
        "mana_cost": "",
        "oracle_text": text,
        "faces": [],
        "layout": "normal",
    }


def deck_profile(**changes: Any) -> classify.Profile:
    """Returns a made-up deck's profile, with these changes to it.

    Its fetches enter untapped, unless the changes say how many do.
    """
    profile: classify.Profile = {
        "lands": 36, "tapped": 4, "fetches": 2, "cards": 99, "ramp": 8,
        "draw": 6, "sol": 1, "rocks": 4, "dorks": 1, "growth": 2, "cult": 0,
        "engine": 2, "draw2": 2, "draw3": 1, "cantrip": 1, "value": 0,
        "curve": {2: 15, 3: 20, 4: 10}, "avg": 3.0, "commander": 4,
        "pips": 1, "commander_ability": {},
        "untapped_fetches": changes.get("fetches", 2),
    }  # fmt: skip
    unknown = changes.keys() - classify.Profile.__annotations__.keys()
    if unknown:
        raise KeyError(f"not in a deck's profile: {sorted(unknown)}")
    return cast(classify.Profile, {**profile, **changes})


def game_stats(value: float) -> sim_rows.GameStats:
    """Returns a made-up deck's averages, every one this value."""
    return sim_rows.game_stats(dict.fromkeys(sim_rows.STAT_KEYS, value))


def save_problem(value: Any, shape: Any, where: str) -> str:
    """Says what's wrong if a value isn't what its type promises, or "".

    mypy checks the code that builds and reads the deck's profile and the
    sims' numbers; this checks the numbers themselves, all the way down, by
    saving them as JSON and reading them back by their type.

    Args:
        value: The value.
        shape: Its type: a TypedDict, list[float], int | str and so on.
        where: What the value is, for the answer.

    Returns:
        The problem, such as "ramp.yours: no 'cmdr_turn'".
    """
    try:
        saved = typed_json.restore(
            json.loads(typed_json.dumps(value)), shape, where
        )
    except typed_json.MisfitError as error:
        return str(error)
    # What isn't in the type is left out, and a list isn't a tuple.
    return "" if saved == value else f"{where}: {value!r} reads as {saved!r}"
