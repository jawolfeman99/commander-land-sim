"""Reads any Commander decklist and runs it through the episode sims.

Modules, in the order a deck passes through them:

    deckfile   reads a decklist file (Moxfield, Archidekt, Arena, MTGO, ...)
    scryfall   fetches each card's data from Scryfall, with a local cache
    classify   sorts the cards into the sims' kinds and checks deck rules
               (its rules: cardtext, land_cards, ramp_cards, draw_cards,
               cardsort, notes, commanders, abilities, deckbuilding)
    legality   flags banned cards and Game Changers, and the bracket
    run_sims   runs the deck through every episode folder's sim (the
               questions: whole_deck, plans, video_decks, video_hands;
               what they share: sim_run, sim_rows, batch_math)
    advice     turns the answers into verdicts; health judges the vital
               signs
    html_report  writes report.html, with charts' drawings

analyze.py in the simulator's folder ties them together. Alongside them:
safe_write writes files that later runs depend on, and console makes every
script's output UTF-8 so card names print on any console.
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
# Card data and the banned list, saved between runs (git ignores it).
CACHE = os.path.join(SIM_ROOT, "cache")
