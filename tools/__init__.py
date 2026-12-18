"""Reads any Commander decklist and runs it through the episode sims.

Modules, in the order a deck passes through them:

    deckfile   reads a decklist file (Moxfield, Archidekt, Arena, MTGO, ...)
    scryfall   fetches each card's data from Scryfall, with a local cache
    classify   sorts the cards into the sims' kinds and checks deck rules
    legality   flags banned cards and Game Changers, and the bracket
    run_sims   runs the deck through every episode folder's sim

analyze.py at the project root ties them together. Alongside them:
safe_write writes files that later runs depend on, and console makes every
script's output UTF-8 so card names print on any console.
"""

import os
import sys

# The oldest Python the tools run on (pyproject.toml's requires-python).
# Checked here, the first thing analyze.py imports, so an older Python (the
# 3.9 that macOS's command line tools bring) gets this message instead of a
# confusing error. Built with + and join: an f-string would be a syntax
# error on a very old Python.
MIN_PYTHON = (3, 10)
if sys.version_info < MIN_PYTHON:
    sys.exit(
        "This needs Python "
        + ".".join(map(str, MIN_PYTHON))
        + " or newer, and this is Python "
        + ".".join(map(str, sys.version_info[:2]))
        + " ("
        + sys.executable
        + ").\nGet the newest from https://www.python.org/downloads/ (or "
        "double-click check-decks, which finds or installs it)."
    )

# The project folder: the episode folders, decks/ and results/ are in it.
ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
