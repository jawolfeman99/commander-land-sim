#!/usr/bin/env python3
"""Feeds the decklist readers junk to check they never crash or hang.

A decklist is whatever a user pastes or saves, so the readers must survive
any text: random Unicode, null bytes, a test deck with characters dropped
or doubled, and lines built to make a regex backtrack (thousands of spaces,
digits, brackets and asterisks). Each input must be read without an error
and in under a second.

    python tests/fuzz.py              # 3,000 inputs (about a minute)
    python tests/fuzz.py --inputs 300 # quick look

What's read: modules/deckfile.py (parse, both text and .dek), the steps
analyze.py runs on what it reads (one copy each, the card names, the
commander guess), the paste reader (modules/paste.py), results folder names
(modules/staging.py), the deck link reader (modules/decklinks.py: the link,
and the text as an Archidekt deck's card names and categories), reading the
text as a file (deckfile.read) and as an overrides file, and an override's
kind and mana value (cardsort.apply_override). The same seed
always makes the same inputs, so a failure can be replayed.
"""

import argparse
import contextlib
import datetime
import glob
import os
import random
import re
import sys
import tempfile
import time
import traceback

HERE = os.path.dirname(os.path.abspath(__file__))
# The simulator's folder, so "from modules import ..." works.
sys.path.insert(0, os.path.dirname(HERE))
from modules import (  # noqa: E402
    cardsort,
    classify,
    commanders,
    console,
    deckfile,
    decklinks,
    paste,
    staging,
)
from tests.checks import support  # noqa: E402

# Longer than any line a real list has, so a slow regex shows.
LONG = 20_000
# Processor time, so a busy computer can't make an input look slow.
MAX_SECONDS = 1.0
# Pieces of real list syntax, so random lines hit the readers' branches.
PIECES = [
    "1 ",
    "2x ",
    "Sol Ring",
    " (C21) 263",
    " *F*",
    " *CMDR*",
    " [Ramp]",
    " ^Have,#37d67a^",
    "Commander",
    "Deck",
    "SIDEBOARD:",
    "// comment",
    "# note",
    "\n",
    "\n\n",
    "\t",
    "﻿",
    "• ",
    "Atraxa, Praetors’ Voice",
    "Fire // Ice",
    '"Command Tower"',
    '<Cards CatID="1" Quantity="1" Name="Sol Ring" />',
    "x",
    "(",
    ")",
    "*",
    "[",
    "]",
    "^",
    "=",
]
# Lines that make a badly written regex try every way to match.
ADVERSARIAL = [
    "1" + " " * LONG + "x",
    "a" + " " * LONG + "b",
    "1 Sol Ring" + " (" * LONG,
    "1 Sol Ring" + " *F" * LONG,
    "1 Sol Ring" + " [" * LONG,
    "1 Sol Ring" + " ^" * LONG,
    "9" * LONG,
    "9" * LONG + " Sol Ring",
    "1 " + "x" * LONG,
    "<Cards " + 'Name="' * LONG,
    "<Cards" + " a" * LONG,
    "\n" * LONG,
    "1 Sol Ring\n" * 5_000,
    "\x00" * 1_000,
    "",
    "﻿",
]


def random_text(rng: random.Random) -> str:
    """Makes one random input: pieces of list syntax, Unicode or a mutation."""
    style = rng.randrange(4)
    if style == 0:
        return "".join(rng.choice(PIECES) for _ in range(rng.randrange(200)))
    if style == 1:
        # Any character a file can hold (lone surrogates can't be saved).
        characters = (chr(rng.randrange(1, 0x2FFFF)) for _ in range(500))
        return "".join(c for c in characters if not 0xD800 <= ord(c) <= 0xDFFF)[
            : rng.randrange(500)
        ]
    if style == 2:
        decks = sorted(glob.glob(os.path.join(support.DECKS, "*.txt")))
        with open(rng.choice(decks), encoding="utf-8-sig") as deck:
            text = list(deck.read())
        for _ in range(rng.randrange(1, 40)):
            spot = rng.randrange(len(text) + 1)
            action = rng.randrange(3)
            if action == 0 and spot < len(text):
                del text[spot]
            elif action == 1:
                text.insert(spot, rng.choice(PIECES))
            elif spot < len(text):
                text.insert(spot, text[spot] * rng.randrange(2, 200))
        return "".join(text)
    return "".join(rng.choice(PIECES) * rng.randrange(1, 500) for _ in range(3))


def read_all(text: str) -> None:
    """Runs every reader on one input; raises whatever they raise."""
    parsed = deckfile.one_copy_each(deckfile.parse(text))
    names = deckfile.all_names(parsed)
    commanders.find_commander(parsed, {}, None)
    commanders.listed_first_or_last(parsed, {})
    deckfile.parse_dek(text)
    assert all(isinstance(name, str) and name for name in names)
    pasted = paste.read(text.splitlines(keepends=True))
    deckfile.parse(pasted)
    folder = staging.folder_name([text], datetime.datetime.now())
    assert re.fullmatch(r"[A-Za-z0-9_]+", folder)
    assert len(folder) <= staging.MAX_NAME
    decklinks.is_link(text)
    decklinks.archidekt_id(text)
    decklinks.cannot_read(text)
    lines = text.splitlines() or [text]
    listing = decklinks.archidekt_text(
        {
            "categories": [{"name": lines[0], "isPremier": True}],
            "cards": [
                {"card": {"oracleCard": {"name": line}}, "categories": [line]}
                for line in lines[:50]
            ],
        }
    )
    commander = deckfile.parse(listing)["commander"] or []
    assert len(commander) <= len(lines)
    with tempfile.NamedTemporaryFile(
        "w", suffix=".txt", encoding="utf-8", delete=False
    ) as list_file:
        list_file.write(text)
    try:
        deckfile.read(list_file.name)
        # Junk isn't an override, and it says so.
        with contextlib.suppress(SystemExit):
            cardsort.read_overrides(list_file.name)
    finally:
        os.remove(list_file.name)
    entry: classify.Sorted = {}
    # What isn't an override is refused, which is right.
    with contextlib.suppress(ValueError):
        cardsort.apply_override(entry, "spell " + text[:LONG])
    assert entry.get("mv") is None or 0 <= entry["mv"] < 100


def main() -> None:
    """Reads every input; exits with 1 if one fails or is too slow."""
    console.utf8_output()
    parser = argparse.ArgumentParser(
        description=__doc__,
        formatter_class=argparse.RawDescriptionHelpFormatter,
    )
    parser.add_argument("--inputs", type=int, default=3000)
    parser.add_argument("--seed", type=int, default=1)
    args = parser.parse_args()
    rng = random.Random(args.seed)
    inputs = ADVERSARIAL + [random_text(rng) for _ in range(args.inputs)]
    failures, slowest = 0, (0.0, "")
    for number, text in enumerate(inputs):
        start = time.process_time()
        try:
            read_all(text)
        except Exception:  # any error is a failure to report
            failures += 1
            print(
                f"FAIL input {number} ({len(text)} characters): {text[:80]!r}"
            )
            traceback.print_exc(limit=3)
            continue
        seconds = time.process_time() - start
        slowest = max(slowest, (seconds, text[:60]))
        if seconds > MAX_SECONDS:
            failures += 1
            print(
                f"SLOW input {number}: {seconds:.1f} s for {len(text)} "
                f"characters: {text[:80]!r}"
            )
    print(
        f"fuzz: {len(inputs) - failures} of {len(inputs)} inputs read safely; "
        f"slowest {slowest[0] * 1000:.0f} ms"
    )
    if failures:
        sys.exit(1)


if __name__ == "__main__":
    main()
