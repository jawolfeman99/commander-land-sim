"""Reads any Commander decklist and runs it through the episode sims.

analyze.py takes a deck through these modules one step at a time.
ARCHITECTURE.md follows it, from the list to the report, and says which module
to edit for each kind of change.
"""

import os
import sys

# The oldest Python the simulator runs on (pyproject.toml's requires-python).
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

# The simulator's folder (deck-simulator/): decks/, results/ and cache/.
SIM_ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
# The project folder above it, holding the episode folders whose sims it runs.
PROJECT_ROOT = os.path.dirname(SIM_ROOT)
# Drop decklists here; python analyze.py with no deck checks them all.
DECKS = os.path.join(SIM_ROOT, "decks")
# Where results go for staged, linked and pasted decks.
RESULTS = os.path.join(SIM_ROOT, "results")
# Card data and the banned list, saved between runs (git ignores it).
CACHE = os.path.join(SIM_ROOT, "cache")
# What the simulator tells the sites it reads (scryfall.py, decklinks.py).
WEB_HEADERS = {
    "Accept": "application/json",
    "User-Agent": "commander-land-sim/1.0",
}
