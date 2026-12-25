"""Tests for the deck simulator and the episode engines.

    check.py      the simulator (offline); the checks are in checks/
    engines.py    every episode sim still plays the same games
    fuzz.py       junk decklists never crash or hang the readers
    every_card.py every Commander-legal card, downloaded on request
    misreads.py   cards that look misread, by their text or Scryfall's tags
    new_keywords.py   keywords the sorter hasn't been taught
    made_up_decks.py  reports of made-up decks that contradict themselves
    sisko/        one real deck played card by card (its own sim)

card_rows.py holds the one-line-per-card sorting that check.py's coverage
check and every_card.py both compare.
"""
