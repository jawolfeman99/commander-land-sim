#!/usr/bin/env python3
"""Sorts every Commander card, to see what a sorter change moved.

The everyday tests (check.py) sort a few hundred coverage cards, chosen to
hit every way the sorter can file a card. A new rule can still match some
wording no coverage card has, so before committing a change to the
sorter (classify.SORTER), run this on every card in the game:

    python tests/every_card.py --baseline   # before the change
    (change the sorter)
    python tests/every_card.py              # what moved, card by card
    python tests/every_card.py --all        # not only the first 40

The first run downloads every card that's legal in Commander or banned there
(a banned card can come back, and it should be ready) from Scryfall (about 190
pages, a few minutes) into tests/every_card/, which git ignores;
--download fetches them again (new sets come out all the time). Cards
released after the baseline are listed apart, not as changes.

    python tests/every_card.py --crash-check

sorts every card and reads every commander's rules the way analyze.py does,
and fails only if one of them makes the code crash; it also lists pairing
and deck-building wordings it can't read yet. CI runs it every week on a
fresh download (.github/workflows/every-card.yml), so a new set that breaks
the sorter shows up before someone's deck does.

    python tests/every_card.py --pinned-check

compares the cards the tests pin (coverage_cards.json, popular_cards.json,
judged_cards.json) with the download: when Scryfall rewords a card (Wizards
changed "enters the battlefield" to "enters" in 2024), the tests still
pass on the old copy while real decks get the new wording. It fails if a
reworded card sorts differently, or a pinned card is gone (renamed); CI runs
it every week after the crash check. Then

    python tests/every_card.py --refresh-pinned

copies the new wording into the pinned files, and check.py shows what it
moved (read it; check.py --update keeps it).

    python tests/every_card.py --save-judged

saves the card data for every card in judgments.tsv that no other pinned
file holds, so check.py can check it offline.

    python tests/every_card.py --pick-coverage

rewrites coverage_cards.json: a few cards for each way the sorter files a
card (its kind, note, command zone and land colors, the rule that decided,
and the card's layout), plain spells whose text looks like draw or mana,
and a card for every pattern in the sorter's modules: it breaks each pattern in
turn and keeps a card that moves (a minute, on every core). Run it when a
new set brings a new kind of card or the sorter gets a new rule, then
check.py --update to save their sorting.
"""

import argparse
import ast
import collections
import contextlib
import gzip
import json
import multiprocessing
import os
import re
import sys
import time
import traceback
import types
from collections.abc import Callable, Iterator
from typing import TypeVar

HERE = os.path.dirname(os.path.abspath(__file__))
# The simulator's folder, so "from modules import ..." works.
sys.path.insert(0, os.path.dirname(HERE))
from modules import (  # noqa: E402
    abilities,
    cardsort,
    cardtext,
    classify,
    commanders,
    console,
    deckbuilding,
    safe_write,
    scryfall,
)
from tests import card_rows  # noqa: E402
from tests.checks import support  # noqa: E402

# The download's format: 2 keeps all of scryfall.slim's fields (the crash
# check reads what analyze.py reads), and 3 has the banned cards too; an older
# download is fetched again.
FORMAT = 3
# The cards the download has, as a Scryfall search.
EVERY_CARD = "(f:commander or banned:commander)"
# Downloads and baselines (gitignored).
WORK = os.path.join(HERE, "every_card")
CARDS = os.path.join(WORK, "cards.json.gz")
BASELINE = os.path.join(WORK, "baseline.tsv")
# The cards check.py sorts, with their text (committed).
PINNED: tuple[str, ...] = (support.COVERAGE, support.POPULAR, support.JUDGED)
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

# What on_every_core reads from a card.
Read = TypeVar("Read")


def download() -> dict[str, scryfall.Card]:
    """Fetches every Commander card, banned ones too, and saves them.

    Returns:
        {name: card}, with only the fields the sorter reads.
    """
    print("downloading every Commander card (a few minutes)...")
    found = {}
    for raw in scryfall.search(EVERY_CARD):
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
    """Returns every Commander card, downloading them if needed.

    Args:
        fetch: Download them again even if a copy is saved.
    """
    if fetch or not os.path.exists(CARDS) or read_saved()[2] < FORMAT:
        return download()
    cards, day, _ = read_saved()
    print(f"{len(cards)} cards from Scryfall, {day}")
    return cards


def on_every_core(
    work: Callable[[scryfall.Card], Read], cards: dict[str, scryfall.Card]
) -> dict[str, Read]:
    """Reads every card, on every core: 40 seconds' work in about five.

    Args:
        work: Reads one card. It's sent to the other processes, so it has to be
            a function at the top of a module.
        cards: The cards.

    Returns:
        {name: what it read}, in the order of the cards.
    """
    with multiprocessing.Pool() as pool:
        read = pool.map(work, cards.values())
    return dict(zip(cards, read, strict=True))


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


# Where a pattern is written: (the sorter module's name, line, column).
Site = tuple[str, int, int]


def pattern_sites() -> list[Site]:
    """Finds every pattern written into a re call in the sorter's modules.

    Returns:
        Each pattern's module, line and column (classify.SORTER's order).
    """
    sites = []
    for module in classify.SORTER:
        with open(str(module.__file__), encoding="utf-8") as source:
            tree = ast.parse(source.read())
        sites += [
            (module.__name__, node.args[0].lineno, node.args[0].col_offset)
            for node in ast.walk(tree)
            if isinstance(node, ast.Call)
            and isinstance(node.func, ast.Attribute)
            and isinstance(node.func.value, ast.Name)
            and node.func.value.id == "re"
            and node.args
            and isinstance(node.args[0], ast.Constant)
            and isinstance(node.args[0].value, str)
        ]
    return sites


@contextlib.contextmanager
def broken_sorter(site: Site) -> Iterator[None]:
    """Makes one pattern never match while the block runs.

    The pattern's module is run again from its source with that pattern
    replaced, and every sorter module (and card_rows) that names the module
    uses the copy until the block ends.

    Args:
        site: Where the pattern is written, as pattern_sites gives it.
    """
    name, line, column = site
    original = sys.modules[name]
    path = str(original.__file__)
    with open(path, encoding="utf-8") as source:
        tree = ast.parse(source.read())
    for node in ast.walk(tree):
        if isinstance(node, ast.Constant) and (
            node.lineno,
            node.col_offset,
        ) == (line, column):
            node.value = "(?!)"
    copy = types.ModuleType(name)
    copy.__file__ = path
    exec(compile(tree, path, "exec"), copy.__dict__)  # noqa: S102
    users = [
        (module, attribute)
        for module in (*classify.SORTER, classify, card_rows)
        for attribute, value in vars(module).items()
        if value is original
    ]
    for module, attribute in users:
        setattr(module, attribute, copy)
    try:
        yield
    finally:
        for module, attribute in users:
            setattr(module, attribute, original)


# Each worker's copy of every card and its line, set by start_worker.
_CARDS: dict[str, scryfall.Card] = {}
_ROWS: dict[str, str] = {}


def start_worker() -> None:
    """Loads and sorts every card once in each worker process."""
    _CARDS.update(read_saved()[0])
    _ROWS.update(card_rows.sort_cards(_CARDS))


def moved_by(site: Site) -> list[str]:
    """Returns the cards sorted differently when one pattern never matches.

    A pattern whose replacement text uses its groups can't be broken this
    way; it moves nothing.
    """
    try:
        with broken_sorter(site):
            return sorted(
                name
                for name, card in _CARDS.items()
                if card_rows.card_row(card) != _ROWS[name]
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
        why = cardsort.classify_card(card)["why"]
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
                cardtext.text_of(cards[name]),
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
        support.COVERAGE,
        {
            name: {field: cards[name].get(field) for field in card_rows.FIELDS}
            for name in chosen
        },
        indent=1,
        ensure_ascii=False,
        sort_keys=True,
    )
    print(
        f"wrote {len(chosen)} coverage cards to "
        f"{os.path.relpath(support.COVERAGE)}; now run check.py --update and "
        "read what changed"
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
        for ability in commanders.pairings(card)
        if ability[0] == commanders.UNKNOWN_PAIRING
    ]
    if commanders.can_command(card):
        commanders.commander_problem([card])
        abilities.commander_ability([card])
        unknown += [
            f"deck rule: {line}"
            for line in deckbuilding.deck_rules([card])["unknown"]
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


def read_pinned(path: str) -> dict[str, scryfall.Card]:
    """Returns a pinned card file's cards ({} if it doesn't exist)."""
    if not os.path.exists(path):
        return {}
    with open(path, encoding="utf-8") as saved:
        cards: dict[str, scryfall.Card] = json.load(saved)
    return cards


def pinned_copy(card: scryfall.Card) -> scryfall.Card:
    """Returns a card with only the fields the pinned files keep."""
    return {field: card.get(field) for field in card_rows.FIELDS}


def text_changes(old: scryfall.Card, new: scryfall.Card) -> list[str]:
    """Describes how a card's fields changed, a line each."""
    lines = []
    for field in card_rows.FIELDS:
        if old.get(field) == new.get(field):
            continue
        if field == "oracle_text":
            was = (old.get(field) or "").split("\n")
            now = (new.get(field) or "").split("\n")
            lines += [f"        - {line}" for line in was if line not in now]
            lines += [f"        + {line}" for line in now if line not in was]
        else:
            lines.append(
                f"        {field}: {json.dumps(old.get(field))[:120]} -> "
                f"{json.dumps(new.get(field))[:120]}"
            )
    return lines


def show_report(lines: list[str]) -> None:
    """Prints a check's report, and shows it on the run's page in CI."""
    for line in lines:
        print(line)
    summary = os.environ.get("GITHUB_STEP_SUMMARY")
    if summary:
        with open(summary, "a", encoding="utf-8") as out:
            out.write("```\n" + "\n".join(lines) + "\n```\n")


def pinned_check(cards: dict[str, scryfall.Card]) -> int:
    """Compares the pinned test cards with the download.

    Returns:
        1 if a reworded card sorts differently or a pinned card is gone,
        else 0. A rewording that sorts the same is listed but passes.
    """
    moved: list[str] = []
    moved_cards = 0
    same: list[str] = []
    gone: list[str] = []
    total = 0
    for path in PINNED:
        label = os.path.basename(path)
        for name, old in read_pinned(path).items():
            total += 1
            if name not in cards:
                gone.append(f"    {name} ({label})")
                continue
            new = pinned_copy(cards[name])
            if new == old:
                continue
            was, now = card_rows.card_row(old), card_rows.card_row(new)
            if was != now:
                moved_cards += 1
                moved.append(
                    f"    {name} ({label}): {card_rows.show(was)} -> "
                    f"{card_rows.show(now)}"
                )
                moved += text_changes(old, new)
            else:
                same.append(f"    {name} ({label})")
    report = []
    if moved:
        report.append("Reworded on Scryfall, and now sorted differently:")
        report += moved
    if gone:
        report.append("Not in the download (renamed):")
        report += gone
    if same:
        report.append(f"Reworded on Scryfall, sorted the same ({len(same)}):")
        report += same[: card_rows.SHOWN]
        if len(same) > card_rows.SHOWN:
            report.append(f"    ... and {len(same) - card_rows.SHOWN} more")
    if moved or same:
        report.append(
            "To test the new wording: python tests/every_card.py "
            "--refresh-pinned, then python tests/check.py"
        )
    report.append(
        f"pinned check: {total} pinned cards, {moved_cards} sorted "
        f"differently, {len(same)} reworded the same way, "
        f"{len(gone)} gone"
    )
    show_report(report)
    return 1 if moved or gone else 0


def refresh_pinned(cards: dict[str, scryfall.Card]) -> None:
    """Copies the download's wording into the pinned card files."""
    for path in PINNED:
        pinned = read_pinned(path)
        if not pinned:
            continue
        fresh = {
            name: pinned_copy(cards[name]) if name in cards else card
            for name, card in pinned.items()
        }
        changed = sum(1 for name in pinned if fresh[name] != pinned[name])
        safe_write.json_file(
            path, fresh, indent=1, ensure_ascii=False, sort_keys=True
        )
        print(f"{os.path.relpath(path)}: {changed} cards refreshed")
    print("now run check.py and read what moved (check.py --update keeps it)")


def save_judged(cards: dict[str, scryfall.Card]) -> None:
    """Writes judged_cards.json: judged cards no other pinned file holds."""
    elsewhere = {
        name
        for path in (support.COVERAGE, support.POPULAR)
        for name in read_pinned(path)
    }
    judged = [fields[0] for fields in support.read_judgments()]
    names = [name for name in judged if name not in elsewhere]
    missing = [name for name in names if name not in cards]
    safe_write.json_file(
        support.JUDGED,
        {name: pinned_copy(cards[name]) for name in names if name in cards},
        indent=1,
        ensure_ascii=False,
        sort_keys=True,
    )
    print(
        f"wrote {len(names) - len(missing)} judged cards to "
        f"{os.path.relpath(support.JUDGED)}"
        + (f"; not found: {', '.join(missing)}" if missing else "")
    )


def compare_with_baseline(rows: dict[str, str], most: int | None) -> int:
    """Prints what moved since the baseline.

    Args:
        rows: {name: line} for every card, plain spells included.
        most: How many moved cards to list, or None for every one.

    Returns:
        1 if any card that was in the baseline is sorted differently, else 0.
    """
    baseline = card_rows.read_rows(BASELINE)
    new = sorted(set(rows) - set(baseline))
    gone = sorted(set(baseline) - set(rows))
    known = {name: rows[name] for name in rows if name in baseline}
    lines = card_rows.compare(baseline, known, "every card", len(known), most)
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
        print(f"{len(gone)} baseline cards are gone (renamed)")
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
        "--all",
        action="store_true",
        help="list every card that moved, not only the first ones",
    )
    parser.add_argument(
        "--crash-check",
        action="store_true",
        help="read every card; fail only on a crash (CI runs this weekly)",
    )
    parser.add_argument(
        "--pinned-check",
        action="store_true",
        help="did Scryfall reword a pinned test card? (CI runs this weekly)",
    )
    parser.add_argument(
        "--refresh-pinned",
        action="store_true",
        help="copy the download's wording into the pinned card files",
    )
    parser.add_argument(
        "--save-judged",
        action="store_true",
        help="save the judged cards' data to judged_cards.json",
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
    if args.pinned_check:
        sys.exit(pinned_check(cards))
    if args.refresh_pinned:
        refresh_pinned(cards)
        return
    if args.save_judged:
        save_judged(cards)
        return
    rows = on_every_core(card_rows.card_row, cards)
    if args.baseline or not os.path.exists(BASELINE):
        card_rows.write_rows(BASELINE, rows, plain=True)
        print(
            f"saved the baseline: {len(rows)} cards. Change the sorter, "
            "then run this again to see what moved."
        )
        return
    most = None if args.all else card_rows.SHOWN
    sys.exit(compare_with_baseline(rows, most))


if __name__ == "__main__":
    main()
