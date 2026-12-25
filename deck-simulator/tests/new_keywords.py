#!/usr/bin/env python3
"""Finds keywords and tokens the sorter hasn't been taught.

Run it when a set comes out:

    python tests/new_keywords.py --download

The sorter drops the reminder text in parentheses, so a keyword it doesn't
know is a keyword it ignores: every card with it would be sorted as if the
line weren't there. This reads that text. When most of the cards with a
keyword explain it with something the sims count ("draw a card", "without
paying its mana cost"), and the keyword isn't in modules/keywords.py, it's
listed here with a card that explains it. Tokens are looked for the same way:
"Create a Shard token. (It's an enchantment with ...)".

Each one listed takes one line in KEYWORDS, whose file says how to write it.
Then every_card.py shows which cards that moved.

check.py keywords does the same with the test cards, without internet. CI runs
this every week on every card, and lists what it finds on the run's page.
"""

import argparse
import collections
import os
import re
import sys
from collections.abc import Iterable, Iterator

HERE = os.path.dirname(os.path.abspath(__file__))
# The simulator's folder, so "from modules import ..." works.
sys.path.insert(0, os.path.dirname(HERE))
from modules import console, explain, keywords, scryfall  # noqa: E402
from tests import every_card  # noqa: E402

# What a reminder can say that matters to the sims: what a card's own text can,
# and the ways to cast a card that only keywords have.
MATTERS = explain.LOOKS_LIKE | {
    "another price": r"\bcast (?:this|it)\b[^.]* for (?:its [\w -]+ cost\b|\{)",
    "coming back from the graveyard": r"\b(?:cast|return) this (?:card|spell) "
    r"from your graveyard\b",
    "paying without mana": r"\bpays? for \{",
}
REMINDER = re.compile(r"\(([^)]*)\)")
# "Create a Black Lotus token" and "create X Shard tokens", but not "a Human
# Soldier creature token", which has no name of its own to look for.
TOKEN = re.compile(r"\b((?:[A-Z][\w'-]+ )+)tokens?\b")
# On one card, it's as likely another keyword's reminder on the same line.
FEWEST_CARDS = 2


def reminders(card: scryfall.Card) -> Iterator[tuple[str, str]]:
    """Finds what each reminder on a card explains.

    That's the last keyword or token named before it on its line: "Landfall
    \u2014 Whenever a land you control enters, investigate. (Create a Clue
    token. ...)" explains investigate.

    Args:
        card: The card.

    Yields:
        The keyword's or token's name as keywords.py has it, and the reminder.
    """
    names = [name.lower() for name in card.get("keywords") or []]
    for line in re.split(r"\n| // ", card["oracle_text"] or ""):
        for reminder in REMINDER.finditer(line):
            before = REMINDER.sub("", line[: reminder.start()])
            named = [
                (found.end(), name)
                for name in names
                for found in re.finditer(re.escape(name), before.lower())
            ]
            named += [
                (found.end(), f"{found[1].lower()}token")
                for found in TOKEN.finditer(before)
            ]
            if named:
                yield max(named)[1], reminder[1]


def untaught(cards: Iterable[scryfall.Card]) -> dict[str, str]:
    """Finds the keywords and tokens that matter and aren't in keywords.py.

    Args:
        cards: The cards to look through.

    Returns:
        {name: what its reminder mentions, and one of its cards}.
    """
    known = {keyword.name for keyword in keywords.KEYWORDS}
    explained: collections.Counter[str] = collections.Counter()
    matter: dict[str, dict[str, list[str]]] = collections.defaultdict(dict)
    for card in cards:
        for name, text in set(reminders(card)):
            explained[name] += 1
            mentions = [
                label
                for label, pattern in MATTERS.items()
                if re.search(pattern, text.lower())
            ]
            if mentions and name not in known:
                matter[name][card["name"]] = mentions
    found = {}
    for name, by_card in sorted(matter.items()):
        if len(by_card) >= max(FEWEST_CARDS, explained[name] / 2):
            example, mentions = min(by_card.items())
            found[name] = (
                f"on {len(by_card)} cards, mentions {', '.join(mentions)} "
                f"(as on {example})"
            )
    return found


def main() -> None:
    """Lists the keywords and tokens to add to keywords.py."""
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
    args = parser.parse_args()
    found = untaught(every_card.load_cards(args.download).values())
    every_card.show_report(
        [
            *(f"    {name}: {what}" for name, what in found.items()),
            f"new keywords: {len(found)} to add to modules/keywords.py",
        ]
    )


if __name__ == "__main__":
    main()
