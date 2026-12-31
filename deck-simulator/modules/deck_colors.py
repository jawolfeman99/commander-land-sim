"""Your deck's colors, as the sims with real colored mana take them.

The questions about colors need what each of your lands makes, and the
colored mana your commanders' own costs ask for. The ones about your own deck
all play it here, so it has the same numbers in each.

Typical use:

    lands = deck_colors.colored_lands(run.deck)
    cost = deck_colors.commander_cost(run.deck)
    yours = deck_colors.play(run)
    perfect = deck_colors.play(run, perfect=True)
"""

from typing import Any, TypedDict

from modules import classify, sim_run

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


def _land_list(deck: classify.Profile) -> list[str]:
    """Returns the colors each of a deck's lands makes, one string per land.

    Scaled to the deck's land count: the sims play 99 cards.
    """
    scaled = classify.share_out(deck.get("land_colors") or {}, deck["lands"])
    return [
        made for made, count in sorted(scaled.items()) for _ in range(count)
    ]


def colored_lands(deck: classify.Profile) -> ColoredLands:
    """Describes the deck's lands in the missing color sim's terms.

    One string per land of the colors it makes (land_cards.land_colors), scaled
    to the deck's land count (the sims play 99 cards). The main color is the
    one the most lands make; the spells' colors are split the same way.
    """
    colors = deck["colors"]
    land_list = _land_list(deck)
    weight = {
        color: sum(color in made for made in land_list) for color in colors
    }
    main = max(colors, key=lambda color: weight[color])
    return {
        "colors": colors,
        "land_list": land_list,
        "main": main,
        "main_lands": land_list.count(main),
        "duals": land_list.count(colors),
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


class SpellColors(TypedDict, total=False):
    """The colors your other spells need, as a sim with real colors takes them.

    Attributes:
        split: Each color's share of the spells that aren't gold, in the order
            of the deck's colors.
        gold: The share that are. Left out, it's the videos' 1 in 10.
        cap_pips: Whether a gold card that costs less mana than it has colors
            needs only as much colored mana as it costs. The videos' decks
            can hold a 1-mana card that needs two (colors/fixing.py).
    """

    split: list[float]
    gold: float
    cap_pips: bool


def spell_colors(deck: classify.Profile, gold_colors: int) -> SpellColors:
    """Counts your gold cards and the colors of the rest.

    Plargg, Dean of Chaos's 56 red spells had 1 gold card, and the videos' 1 in
    10 held them back for a color they don't need.

    Args:
        deck: The deck's profile. One with no spells counted by color has them
            split as its lands are.
        gold_colors: How many colors the sim gives a gold card. One of your
            cards that needs fewer counts for each color it needs.
    """
    lands = colored_lands(deck)
    needs = deck.get("spell_needs")
    if not needs:
        return {"split": lands["split"], "cap_pips": True}
    gold = sum(
        count for colors, count in needs.items() if len(colors) >= gold_colors
    )
    split: list[float] = [
        sum(
            count
            for colors, count in needs.items()
            if color in colors and len(colors) < gold_colors
        )
        for color in lands["colors"]
    ]
    return {
        "split": split if any(split) else lands["split"],
        "gold": gold / sum(needs.values()),
        "cap_pips": True,
    }


# How many colors the color fixing sim's gold cards need, a random pair of
# yours (../colors/fixing.py). The missing color sim's need all of them.
PAIR = 2


def _all_one_color(land_list: list[str]) -> list[str]:
    """Turns a deck's lands into ones that all make every color.

    When any land pays for anything, a deck plays like a one-color deck, so
    every land here makes "G" and the deck is all green. Land search
    (Rampant Growth) only takes lands that make one color, the basics: "GG"
    is a land that makes green too but that it can't find, so it finds a
    land exactly as often as in your deck. With every land making every
    color outright it would find none, and the perfect deck would lose. A
    colorless deck's search finds lands that make no color: Wastes.
    """
    basic = 1 if any(land_list) else 0
    return ["G" if len(made) == basic else "GG" for made in land_list]


def _main_color(needs: dict[str, int], otherwise: str) -> str:
    """Returns the color most cards need, or another if none need any."""
    if not any(needs.values()):
        return otherwise
    return max(needs, key=lambda color: needs[color])


def play(run: sim_run.SimRun, perfect: bool = False) -> dict[str, Any]:
    """Plays your deck with the colors your lands make.

    It's your own ramp, card draw and spell curve, on the color fixing
    video's sim. That pays for all your colored ramp in one color, and for
    all your card draw in one: the color most of those cards need. A fetch
    land makes any color it can find, every land counts as untapped, and your
    commander's ability isn't in it. Every call plays the same shuffles, so a
    gap comes from the lands' colors alone.

    Args:
        run: The deck, and how many games to play.
        perfect: Whether to play it as if every land made every color. A
            deck with no colors has nothing else to play.

    Returns:
        The averages the sim gives: the curve engine's, the chance your
        commander is out by each turn (cmdr_by_t4) or you can make all your
        colors (colors_by_t4), and cards stuck in hand (color_stuck_t5).
    """
    deck = run.deck
    sim = run.load("colors", "fixing")
    kinds = run.load("curve", "curve")
    cost = commander_cost(deck)
    settings = {
        "lands": deck["lands"],
        "ramp": run.ramp_counts(kinds),
        "draw": run.draw_counts(kinds),
        "curve": run.spell_curve,
        "no_color": deck.get("colorless"),
        "commander": deck["commander"],
        "games": run.games,
    }
    if perfect or not deck.get("colors"):
        partner = cost["partner"]
        return dict(
            sim.deck_test(
                colors="G",
                land_list=_all_one_color(_land_list(deck)),
                cmdr_colors="G" * len(cost["cmdr_colors"]),
                partner=(partner[0], "G" * len(partner[1]))
                if partner
                else None,
                **settings,
            )
        )
    lands = colored_lands(deck)
    colors = lands["colors"]
    main = _main_color(deck.get("spell_colors") or {}, lands["main"])
    return dict(
        sim.deck_test(
            colors=colors,
            land_list=lands["land_list"],
            **spell_colors(deck, PAIR),
            ramp_color=_main_color(deck.get("ramp_colors") or {}, main),
            draw_color=_main_color(deck.get("draw_colors") or {}, main),
            **cost,
            **settings,
        )
    )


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
