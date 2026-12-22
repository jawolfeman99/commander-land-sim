"""Your deck's colors, as the sims with real colored mana take them.

Two questions play with colors: the missing-color hand, and whether your
lands fix your colors. Both need what each of your lands makes, and the
colored mana your commanders' own costs ask for.

Typical use:

    lands = deck_colors.colored_lands(run.deck)
    cost = deck_colors.commander_cost(run.deck)
"""

from typing import TypedDict

from modules import classify

COLOR_NAMES = {
    "W": "white",
    "U": "blue",
    "B": "black",
    "R": "red",
    "G": "green",
}


class ColoredLands(TypedDict):
    """A deck's lands in the missing color sim's terms.

    Attributes:
        colors: The deck's colors, such as "GU".
        land_list: The colors each land makes, one string per land.
        main: The color the most lands make.
        main_lands: Lands that make only that color.
        duals: Lands that make every color.
        split: Each color's share of the spells, in the order of colors.
    """

    colors: str
    land_list: list[str]
    main: str
    main_lands: int
    duals: int
    split: list[float]


def colored_lands(deck: classify.Profile) -> ColoredLands:
    """Describes the deck's lands in the missing color sim's terms.

    One string per land of the colors it makes (land_cards.land_colors), scaled
    to the deck's land count (the sims play 99 cards). The main color is the
    one the most lands make; the spells' colors are split the same way.
    """
    colors, counts = deck["colors"], deck.get("land_colors") or {}
    listed = sum(counts.values()) or 1
    exact = {
        made: count * deck["lands"] / listed for made, count in counts.items()
    }
    scaled = {made: int(share) for made, share in exact.items()}
    # The largest remainders round up.
    by_remainder = sorted(exact, key=lambda made: scaled[made] - exact[made])
    for made in by_remainder[: deck["lands"] - sum(scaled.values())]:
        scaled[made] += 1
    land_list = [
        made for made, count in sorted(scaled.items()) for _ in range(count)
    ]
    weight = {
        color: sum(count for made, count in scaled.items() if color in made)
        for color in colors
    }
    main = max(colors, key=lambda color: weight[color])
    return {
        "colors": colors,
        "land_list": land_list,
        "main": main,
        "main_lands": scaled.get(main, 0),
        "duals": scaled.get(colors, 0),
        "split": [max(weight[color], 0.01) for color in colors],
    }


class CommanderCost(TypedDict):
    """Your commanders' colored costs, as the sims with real colors take them.

    Attributes:
        cmdr_colors: The colored mana your commander's cost asks for (the
            costlier one's, for two): "W" for Sisay, Weatherlight Captain.
        partner: The other commander's mana value and its colored mana, or
            None.
    """

    cmdr_colors: str
    partner: tuple[int, str] | None


def commander_cost(deck: classify.Profile) -> CommanderCost:
    """Returns the colored mana your commanders' own costs ask for.

    A profile without real costs pays one mana of each of the deck's colors,
    as in the videos, or as many of them as its mana value covers.
    """
    pips = deck.get("commander_pips") or [deck["colors"][: deck["commander"]]]
    partner = None
    if classify.is_pair(deck) and len(pips) > 1:
        partner = (min(deck["commander_costs"]), pips[1])
    return {"cmdr_colors": pips[0], "partner": partner}
