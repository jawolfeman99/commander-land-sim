"""Checks what the simulator says of the sims' cards, against the sims.

modules/sim_cards.py reads each card's cost from the engine. What the engine
keeps inside its play rules has to be typed in, so this plays the cards to see
that it's right. It also fails when a price is typed into the report's words
again, in place of being read from there.
"""

import ast
import glob
import os
import random
import re
from collections.abc import Iterator
from typing import Any

import modules
from modules import cardsort, sim_cards, sim_loader
from modules.questions import landsim
from tests.checks import support

# A price typed into a text: "a 2-mana rock", "costs 3", "about 6 mana". (Not a
# list of them: "how many of your spells cost 1, 2, 3 and more".)
TYPED_PRICE = re.compile(
    r"\b\d+-mana\b|\bcosts? \d+\b(?!,)|\babout \d+ mana\b", re.IGNORECASE
)
# Turns of the games played here: enough to cast one card and see it work.
TURNS = 8


def check_sim_cards() -> int:
    """Checks the sims' cards: what they add, and that no price is typed in."""
    checks = [
        (
            "every kind of ramp and card draw has its card",
            sorted(sim_cards.CARDS) == sorted([*cardsort.RAMP, *cardsort.DRAW]),
        ),
        (
            f"landsim.py's rock costs {landsim.ROCK_COST}",
            _early_rock_cost() == landsim.ROCK_COST,
        ),
    ]
    for kind, card in sim_cards.CARDS.items():
        added = _added(kind, card.cost)
        checks.append(
            (f"{kind} adds {added}, not {card.adds}", added == card.adds)
        )
    checks += [
        (f"{where} has a price typed in: {text}", False)
        for where, text in _typed_prices()
    ]
    checks += _readme_prices()
    return support.tally("sim cards", checks)


def _added(kind: str, cost: int) -> int:
    """Plays a hand with one of the sims' cards, and says what it added.

    That's next to the same game with a card you never cast in its place:
    mana a turn, lands found, or cards drawn (each turn, for an engine).
    """
    engine = sim_loader.load("curve", "curve")
    land, never = (engine.LAND, 0), (engine.SPELL, 99)

    def game(card: tuple[str, int]) -> dict[str, Any]:
        """Plays seven turns' lands and the card, and a deck of lands."""
        played: dict[str, Any] = engine.play(
            [card] + [land] * 6, [land] * 90, commander=99, turns=TURNS
        )
        return played

    with_card, without = game((kind, cost)), game(never)
    if kind in cardsort.LAND_RAMP:
        return int(with_card["thinned"] - without["thinned"])
    counted = "mana" if kind in cardsort.MANA_RAMP else "drawn"
    more = [
        mine - other
        for mine, other in zip(
            with_card[counted], without[counted], strict=True
        )
    ]
    return int(more[-1] - more[-2] if kind == "engine" else more[-1])


def _early_rock_cost() -> int:
    """Plays the first video's sim, and says what its mana rock costs.

    That's the lands you had on the turn you cast the first one, the turn
    before you have more mana than lands.
    """
    sim = sim_loader.load(".", "landsim")
    deck = sim.build_deck(50, rocks=49)
    mana, lands, *_ = sim.play_game(deck, random.Random(1))
    first = next(turn for turn, had in enumerate(mana) if had > lands[turn])
    return int(lands[first - 1])


def _typed_prices() -> Iterator[tuple[str, str]]:
    """Yields each text of the simulator with a price in it, and where it is.

    Docstrings may give examples; nobody reads those in a report.
    """
    folder = os.path.join(modules.SIM_ROOT, "modules")
    for path in glob.glob(os.path.join(folder, "**", "*.py"), recursive=True):
        with open(path, encoding="utf-8") as code_file:
            tree = ast.parse(code_file.read())
        docstrings = {
            id(node.value)
            for node in ast.walk(tree)
            if isinstance(node, ast.Expr)
        }
        for node in ast.walk(tree):
            if (
                isinstance(node, ast.Constant)
                and isinstance(node.value, str)
                and id(node) not in docstrings
                and TYPED_PRICE.search(node.value)
            ):
                where = os.path.relpath(path, modules.SIM_ROOT)
                yield f"{where}:{node.lineno}", node.value


def _readme_prices() -> list[tuple[str, bool]]:
    """Checks the prices in the README's table of kinds."""
    path = os.path.join(modules.SIM_ROOT, "README.md")
    with open(path, encoding="utf-8") as readme:
        rows = [line.split("|") for line in readme if line.startswith("| `")]
    said = {
        row[1].strip(" `"): re.search(r"costs (\d)|a (\d)-mana", row[2])
        for row in rows
    }
    checks = []
    for kind, card in sim_cards.CARDS.items():
        price = said.get(kind)
        if price:
            cost = int(price[1] or price[2])
            checks.append((f"README: {kind} costs {cost}", cost == card.cost))
    checks.append(("the README's table of kinds is read", len(checks) > 5))
    return checks
