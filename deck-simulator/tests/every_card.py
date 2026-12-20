#!/usr/bin/env python3
"""Sorts every Commander-legal card, to see what a sorter change moved.

The everyday tests (check.py) sort a few hundred coverage cards, chosen to
hit every way the sorter can file a card. A new rule can still match some
wording no coverage card has, so before committing a change to
modules/classify.py, run this on every card in the game:

    python tests/every_card.py --baseline   # before the change
    (change modules/classify.py)
    python tests/every_card.py              # what moved, card by card

The first run downloads every Commander-legal card from Scryfall (about 190
pages, a few minutes) into tests/every_card/, which git ignores;
--download fetches them again (new sets come out all the time). Cards
released after the baseline are listed apart, not as changes.

    python tests/every_card.py --crash-check

sorts every card and reads every commander's rules the way analyze.py does,
and fails only if one of them makes the code crash; it also lists pairing
and deck-building wordings it can't read yet. CI runs it every week on a
fresh download (.github/workflows/every-card.yml), so a new set that breaks
the sorter shows up before someone's deck does.

    python tests/every_card.py --pick-coverage

rewrites coverage_cards.json: a few cards for each way the sorter files a
card (its kind, note, command zone and land colors, the rule that decided,
and the card's layout), plain spells whose text looks like draw or mana,
and a card for every pattern in modules/classify.py: it breaks each pattern in
turn and keeps a card that moves (a minute, on every core). Run it when a
new set brings a new kind of card or the sorter gets a new rule, then
check.py --update to save their sorting.
"""

import argparse
import ast
import collections
import gzip
import json
import multiprocessing
import os
import re
import sys
import time
import traceback
import types

HERE = os.path.dirname(os.path.abspath(__file__))
# The simulator's folder, so "from modules import ..." works.
sys.path.insert(0, os.path.dirname(HERE))
from modules import classify, console, safe_write, scryfall  # noqa: E402
from tests import card_rows  # noqa: E402

# The download's format: 2 keeps all of scryfall.slim's fields (the crash
# check reads what analyze.py reads); an older download is fetched again.
FORMAT = 2
# Downloads and baselines (gitignored).
WORK = os.path.join(HERE, "every_card")
CARDS = os.path.join(WORK, "cards.json.gz")
BASELINE = os.path.join(WORK, "baseline.tsv")
# The coverage cards check.py sorts (committed).
COVERAGE = os.path.join(HERE, "coverage_cards.json")
# Plain spells kept as coverage because their text looks like what the
# sorter counts: each pattern keeps a few, so a rule that starts matching
# them shows up.
NEAR_MISSES = {
    "draw": r"\bdraws?\b",
    "add mana": r"\badd \{",
    "search for a land": r"search your library for .*land",
    "exile the top card": r"exile the top card",
    "Treasure": r"\btreasure\b",
    "untap": r"\buntap\b",
    "put into your hand": r"into your hand",
    "lands": r"\blands?\b",
}
NEAR_MISS_EACH = 4


def download() -> dict[str, scryfall.Card]:
    """Fetches every Commander-legal card from Scryfall and saves it.

    Returns:
        {name: card}, with only the fields the sorter reads.
    """
    print("downloading every Commander-legal card (a few minutes)...")
    found = {}
    for raw in scryfall.search("f:commander"):
        card = scryfall.slim(raw)
        found[card["name"]] = card
    data = json.dumps(
        {"date": time.strftime("%Y-%m-%d"), "format": FORMAT, "cards": found},
        ensure_ascii=False,
        sort_keys=True,
        separators=(",", ":"),
    ).encode("utf-8")
    os.makedirs(WORK, exist_ok=True)
    temporary = CARDS + ".tmp"
    with (
        open(temporary, "wb") as out,
        gzip.GzipFile(fileobj=out, mode="wb", mtime=0) as packed,
    ):
        packed.write(data)
    os.replace(temporary, CARDS)
    print(f"saved {len(found)} cards to {os.path.relpath(CARDS)}")
    return found


def read_saved() -> tuple[dict[str, scryfall.Card], str, int]:
    """Returns the saved cards, the day they were downloaded and the format."""
    with gzip.open(CARDS, "rt", encoding="utf-8") as packed:
        saved = json.load(packed)
    cards: dict[str, scryfall.Card] = saved["cards"]
    return cards, str(saved["date"]), int(saved.get("format", 1))


def load_cards(fetch: bool = False) -> dict[str, scryfall.Card]:
    """Returns every Commander-legal card, downloading them if needed.

    Args:
        fetch: Download them again even if a copy is saved.
    """
    if fetch or not os.path.exists(CARDS) or read_saved()[2] < FORMAT:
        return download()
    cards, day, _ = read_saved()
    print(f"{len(cards)} cards from Scryfall, {day}")
    return cards


def spread(names: list[str], count: int) -> list[str]:
    """Returns count names spread evenly through a sorted list."""
    names = sorted(names)
    if len(names) <= count:
        return names
    step = len(names) / count
    return [names[int(index * step)] for index in range(count)]


def how_many(size: int) -> int:
    """Returns how many cards to keep from a group of this size."""
    if size < 3:
        return 1
    return 2 if size < 50 else 3


def pattern_sites() -> list[tuple[int, int]]:
    """Finds every pattern written into a re call in modules/classify.py.

    Returns:
        (line, column) of each pattern's text.
    """
    with open(classify.__file__, encoding="utf-8") as source:
        tree = ast.parse(source.read())
    return [
        (node.args[0].lineno, node.args[0].col_offset)
        for node in ast.walk(tree)
        if isinstance(node, ast.Call)
        and isinstance(node.func, ast.Attribute)
        and isinstance(node.func.value, ast.Name)
        and node.func.value.id == "re"
        and node.args
        and isinstance(node.args[0], ast.Constant)
        and isinstance(node.args[0].value, str)
    ]


def broken_sorter(site: tuple[int, int]) -> types.ModuleType:
    """Returns a copy of modules/classify.py whose one pattern never matches."""
    with open(classify.__file__, encoding="utf-8") as source:
        tree = ast.parse(source.read())
    for node in ast.walk(tree):
        if (
            isinstance(node, ast.Constant)
            and (node.lineno, node.col_offset) == site
        ):
            node.value = "(?!)"
    module = types.ModuleType(classify.__name__)
    module.__file__ = classify.__file__
    exec(compile(tree, classify.__file__, "exec"), module.__dict__)  # noqa: S102
    return module


# Each worker's copy of every card and its line, set by start_worker.
_CARDS: dict[str, scryfall.Card] = {}
_ROWS: dict[str, str] = {}


def start_worker() -> None:
    """Loads and sorts every card once in each worker process."""
    _CARDS.update(read_saved()[0])
    _ROWS.update(card_rows.sort_cards(_CARDS))


def moved_by(site: tuple[int, int]) -> list[str]:
    """Returns the cards sorted differently when one pattern never matches.

    A pattern whose replacement text uses its groups can't be broken this
    way; it moves nothing.
    """
    sorter = broken_sorter(site)
    try:
        return sorted(
            name
            for name, card in _CARDS.items()
            if card_rows.card_row(card, sorter) != _ROWS[name]
        )
    except re.error:
        return []


def pattern_cards(chosen: set[str]) -> set[str]:
    """Returns a card for each classifier pattern that no chosen card needs.

    Args:
        chosen: The cards picked so far.
    """
    sites = pattern_sites()
    with multiprocessing.Pool(initializer=start_worker) as pool:
        moved = pool.map(moved_by, sites)
    added = set()
    for names in moved:
        if names and not chosen.intersection(names):
            added.update(spread(names, 1))
    used = sum(1 for names in moved if names)
    print(
        f"{len(sites)} classifier patterns, {used} decide some card; "
        f"{len(added)} cards added for patterns no other card needed"
    )
    return added


def pick_coverage(cards: dict[str, scryfall.Card]) -> list[str]:
    """Chooses the coverage cards.

    Groups the cards by how they're sorted (their line), the rule that
    decided and their layout, and keeps one to three of each group; plain
    spells only from the plain groups with an unusual layout and the near
    misses. Then adds a card for each classifier pattern none of them needs.

    Returns:
        The chosen names, sorted.
    """
    groups = collections.defaultdict(list)
    plain_normal = []
    for name, card in cards.items():
        row = card_rows.card_row(card)
        why = classify.classify_card(card)["why"]
        layout = card.get("layout")
        if row == card_rows.PLAIN and layout == "normal":
            plain_normal.append(name)
        else:
            groups[(row, why, layout)].append(name)
    chosen = set()
    for names in groups.values():
        chosen.update(spread(names, how_many(len(names))))
    for pattern in NEAR_MISSES.values():
        matching = [
            name
            for name in plain_normal
            if re.search(
                pattern,
                classify.text_of(classify.playable_face(cards[name])),
                re.IGNORECASE,
            )
        ]
        chosen.update(spread(matching, NEAR_MISS_EACH))
    chosen |= pattern_cards(chosen)
    return sorted(chosen)


def save_coverage(cards: dict[str, scryfall.Card]) -> None:
    """Writes the chosen coverage cards to coverage_cards.json."""
    chosen = pick_coverage(cards)
    safe_write.json_file(
        COVERAGE,
        {
            name: {field: cards[name].get(field) for field in card_rows.FIELDS}
            for name in chosen
        },
        indent=1,
        ensure_ascii=False,
        sort_keys=True,
    )
    print(
        f"wrote {len(chosen)} coverage cards to {os.path.relpath(COVERAGE)};"
        " now run check.py --update and read what changed"
    )


def read_card(card: scryfall.Card) -> list[str]:
    """Reads one card the ways analyze.py does.

    Its sorting and pairings and, for a card that can be a commander, the
    command zone check, its deck-building rules and its own ability.

    Returns:
        Its unknown wordings: a pairing or deck-building rule this code
        can't read yet.
    """
    card_rows.card_row(card)
    unknown = [
        f"pairing: {ability[1]}"
        for ability in classify.pairings(card)
        if ability[0] == classify.UNKNOWN_PAIRING
    ]
    if classify.can_command(card):
        classify.commander_problem([card])
        classify.commander_ability([card])
        unknown += [
            f"deck rule: {line}"
            for line in classify.deck_rules([card])["unknown"]
        ]
    return unknown


def crash_check(cards: dict[str, scryfall.Card]) -> int:
    """Reads every card; reports crashes and wordings it can't read.

    Returns:
        1 if any card made the code crash, else 0. Unknown wordings are
        listed but don't fail: the code reports them to the user already.
    """
    crashes = {}
    unknown = {}
    for name, card in cards.items():
        try:
            found = read_card(card)
        except Exception as error:
            crashes[name] = "".join(
                traceback.format_exception_only(type(error), error)
            ).strip()
            continue
        if found:
            unknown[name] = found
    for name in sorted(unknown)[: card_rows.SHOWN]:
        print(f"can't read yet: {name}: {'; '.join(unknown[name])}")
    if len(unknown) > card_rows.SHOWN:
        print(f"    ... and {len(unknown) - card_rows.SHOWN} more")
    for name in sorted(crashes)[: card_rows.SHOWN]:
        print(f"CRASH  {name}: {crashes[name]}")
    print(
        f"crash check: {len(cards)} cards read, {len(crashes)} crashed, "
        f"{len(unknown)} with wording the code can't read yet"
    )
    return 1 if crashes else 0


def compare_with_baseline(rows: dict[str, str]) -> int:
    """Prints what moved since the baseline.

    Args:
        rows: {name: line} for every card, plain spells included.

    Returns:
        1 if any card that was in the baseline is sorted differently, else 0.
    """
    baseline = card_rows.read_rows(BASELINE)
    new = sorted(set(rows) - set(baseline))
    gone = sorted(set(baseline) - set(rows))
    known = {name: rows[name] for name in rows if name in baseline}
    lines = card_rows.compare(baseline, known, "every card", len(known))
    for line in lines:
        print(line)
    if not lines:
        print(f"every card: {len(known)} sorted as in the baseline")
    if new:
        print(f"{len(new)} cards are newer than the baseline (not compared):")
        for name in new[: card_rows.SHOWN]:
            print(f"    {name}: {card_rows.show(rows[name])}")
        if len(new) > card_rows.SHOWN:
            print(f"    ... and {len(new) - card_rows.SHOWN} more")
    if gone:
        print(f"{len(gone)} baseline cards are gone (renamed or not legal)")
    return 1 if lines else 0


def main() -> None:
    """Sorts every card; saves a baseline or compares with it."""
    console.utf8_output()
    parser = argparse.ArgumentParser(
        description=__doc__,
        formatter_class=argparse.RawDescriptionHelpFormatter,
    )
    parser.add_argument(
        "--download",
        action="store_true",
        help="fetch every card from Scryfall again",
    )
    parser.add_argument(
        "--baseline",
        action="store_true",
        help="save the current sorting to compare later runs with",
    )
    parser.add_argument(
        "--crash-check",
        action="store_true",
        help="read every card; fail only on a crash (CI runs this weekly)",
    )
    parser.add_argument(
        "--pick-coverage",
        action="store_true",
        help="rewrite coverage_cards.json from every card",
    )
    args = parser.parse_args()
    cards = load_cards(args.download)
    if args.pick_coverage:
        save_coverage(cards)
        return
    if args.crash_check:
        sys.exit(crash_check(cards))
    rows = card_rows.sort_cards(cards)
    if args.baseline or not os.path.exists(BASELINE):
        card_rows.write_rows(BASELINE, rows, plain=True)
        print(
            f"saved the baseline: {len(rows)} cards. Change the sorter, "
            "then run this again to see what moved."
        )
        return
    sys.exit(compare_with_baseline(rows))


if __name__ == "__main__":
    main()
