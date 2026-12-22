"""Tests for the deck simulator and the episode engines.

    check.py      the simulator (offline); the checks are in checks/
    engines.py    every episode sim still plays the same games
    fuzz.py       junk decklists never crash or hang the readers
    every_card.py every Commander-legal card, downloaded on request
    tag_check.py  the sorter against Scryfall's community tags (online)
    sisko/        one real deck played card by card (its own sim)

card_rows.py holds the one-line-per-card sorting that check.py's coverage
check and every_card.py both compare.
"""
