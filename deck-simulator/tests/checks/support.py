"""What the checks share: where the test data is, and counting what fails.

Typical use:

    results = support.Results("overrides")
    for spec, expected in CASES:
        if read(spec) != expected:
            results.fail(f"{spec!r}: got {read(spec)}")
    return results.finish(len(CASES))
"""

import json
import os
import types
import typing
from collections.abc import Iterable
from typing import Any, cast

from modules import classify, scryfall, sim_rows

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
    """Returns a made-up deck's profile, with these changes to it."""
    profile: classify.Profile = {
        "lands": 36, "tapped": 4, "fetches": 2, "cards": 99, "ramp": 8,
        "draw": 6, "sol": 1, "rocks": 4, "dorks": 1, "growth": 2, "cult": 0,
        "engine": 2, "draw2": 2, "draw3": 1, "cantrip": 1, "value": 0,
        "curve": {2: 15, 3: 20, 4: 10}, "avg": 3.0, "commander": 4,
        "pips": 1, "commander_ability": {},
    }  # fmt: skip
    unknown = changes.keys() - classify.Profile.__annotations__.keys()
    if unknown:
        raise KeyError(f"not in a deck's profile: {sorted(unknown)}")
    return cast(classify.Profile, {**profile, **changes})


def game_stats(value: float) -> sim_rows.GameStats:
    """Returns a made-up deck's averages, every one this value."""
    return sim_rows.game_stats(dict.fromkeys(sim_rows.STAT_KEYS, value))


def shape_problems(value: Any, shape: Any, where: str) -> list[str]:
    """Says where a value isn't what its type promises.

    mypy checks the code that builds and reads the deck's profile and the
    sims' numbers; this checks the numbers themselves, all the way down.

    Args:
        value: The value.
        shape: Its type: a TypedDict, list[float], int | str and so on.
        where: What the value is, for the answer.

    Returns:
        Each problem, such as "ramp.yours: no 'cmdr_turn'".
    """
    parts = typing.get_args(shape)
    kind = typing.get_origin(shape)
    if typing.is_typeddict(shape):
        hints = typing.get_type_hints(shape)
        return [
            f"{where}: no {key!r}"
            for key in sorted(shape.__required_keys__ - value.keys())
        ] + [
            problem
            for key, part in value.items()
            for problem in (
                shape_problems(part, hints[key], f"{where}.{key}")
                if key in hints
                else [f"{where}: {key!r} isn't in its type"]
            )
        ]
    if kind in (typing.Union, types.UnionType):
        tries = [shape_problems(value, part, where) for part in parts]
        return [] if [] in tries else tries[0]
    if kind is typing.Literal:
        fits = value in parts
    elif kind is dict and isinstance(value, dict):
        return [
            problem
            for key, part in value.items()
            for problem in shape_problems(key, parts[0], f"{where} key")
            + shape_problems(part, parts[1], f"{where}[{key}]")
        ]
    elif kind is list and isinstance(value, list):
        return [
            problem
            for number, part in enumerate(value)
            for problem in shape_problems(part, parts[0], f"{where}[{number}]")
        ]
    elif kind is tuple and isinstance(value, tuple):
        fits = len(value) == len(parts) and not any(
            shape_problems(part, kind_of, where)
            for part, kind_of in zip(value, parts, strict=False)
        )
    elif shape is float:
        fits = isinstance(value, (int, float)) and not isinstance(value, bool)
    else:
        fits = shape is Any or isinstance(value, kind or shape)
    return [] if fits else [f"{where}: {value!r} isn't {shape}"]
