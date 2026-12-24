"""Describes the cards the sims play in place of yours.

The engine (curve/curve.py) has one card for each kind of ramp and card draw:
every mana rock is a 2-mana rock that adds 1. Whatever compares your card with
the sims' version, or names it, reads it here, so the report can't say one
price while the sims charge another.

Typical use:

    rock = sim_cards.CARDS["rock"]
    rock.cost, rock.adds     # 2, 1
    rock.played_as           # "a 2-mana rock that adds 1"
"""

from typing import NamedTuple

from modules import sim_loader, wording

_ENGINE = sim_loader.load("curve", "curve")

# How much each card adds. The engine has a table of what draw spells draw; the
# rest is inside the rules it plays by (try_ramp and try_engine in curve.py),
# where it can't be read, so the check "sim-cards" plays each card and fails if
# a number here is wrong.
_ADDS: dict[str, int] = {
    **_ENGINE.CARDS,
    "sol": 2,
    "rock": 1,
    "dork": 1,
    "growth": 1,
    "cultivate": 2,
    "engine": 1,
}

# What each card is, with its own {cost}, and what it {adds} (a {count} in
# words).
_PLAYED_AS = {
    "sol": "Sol Ring",
    "rock": "a {cost}-mana rock that adds {adds}",
    "dork": "a {cost}-mana creature that adds {adds}",
    "growth": "a {cost}-mana spell that finds a land",
    "cultivate": "a {cost}-mana spell that finds {count} lands",
    "cantrip": "a {cost}-mana spell that draws a card",
    "draw2": "a {cost}-mana spell that draws {count}",
    "draw3": "a {cost}-mana spell that draws {count}",
    "engine": "a {cost}-mana card that draws an extra card every turn",
    "value": "a {cost}-mana creature that draws a card",
}


class SimCard(NamedTuple):
    """The card the sims play for one kind of ramp or card draw.

    Attributes:
        cost: What it costs.
        adds: What it gets you: mana each turn, lands, or cards (each turn,
            for a draw engine).
        played_as: What it is, said of a card that's played as one.
    """

    cost: int
    adds: int
    played_as: str


def _read(kind: str, words: str) -> SimCard:
    """Reads one kind's card from the engine.

    Args:
        kind: The kind, the engine's own name for it.
        words: What it is, from _PLAYED_AS.
    """
    cost: int = _ENGINE.COST[kind]
    adds = _ADDS[kind]
    count = wording.count_word(adds)
    return SimCard(cost, adds, words.format(cost=cost, adds=adds, count=count))


CARDS = {kind: _read(kind, words) for kind, words in _PLAYED_AS.items()}
