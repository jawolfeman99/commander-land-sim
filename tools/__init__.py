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

# The project folder: the episode folders, decks/ and results/ are in it.
ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
