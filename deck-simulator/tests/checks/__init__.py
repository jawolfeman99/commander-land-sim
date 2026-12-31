"""The checks tests/check.py runs, one module for each part of the simulator.

    lists.py         reading decklists, pastes, the decks folder and links
    cards.py         sorting single cards: made-up, renamed, overridden
    card_notes.py    what the notes say the sims don't play of a card
    deck_needs.py    cards that depend on the rest of the deck
    sorter_facts.py  what --explain says, keywords, cards sorted on purpose
    command_zone.py  commanders: pairs, abilities, deck-building rules
    card_data.py     the card cache, release dates, bans and brackets
    sims.py          the sims and their rows
    program.py       failing cleanly, and the same on every machine
    report.py        report.html and its charts
    results_folder.py  what a results folder keeps, and drawing it again
    decks.py         the test decks and pinned cards next to expected/

A check is a function that prints one line, plus one for each thing that's
wrong, and returns how many failed (support.Results counts them). Its first
docstring line is what check.py --list says about it. A new one goes in
check.py's CHECKS too.
"""
