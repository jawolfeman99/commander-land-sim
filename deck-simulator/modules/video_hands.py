"""The videos' opening hands, kept or mulliganed with your deck.

One function per video: it deals your deck the video's hand (two lands and a
rock, one land and Sol Ring), plays it out both ways, and compares the mana
spent by turn 8. The videos about whole games are in video_decks.py.

Every sim here but two-land-hand plays the videos' typical mix of ramp and
draw, as many cards of each as your deck has (sim_run.SimRun.mix_settings).
"""

from typing import TypedDict

from modules import classify, sim_rows, sim_run

# The missing-color hand: (lands of one color, other cards).
MISSING_COLOR_HAND = (3, 4)


def _run_two_land_hand(run: sim_run.SimRun) -> None:
    """Video 2: two lands and a rock, keep or mulligan."""
    deck = run.deck
    sim = run.load("two-land-hand", "twoland")
    result = sim.hand_test(
        lands=2,
        rocks=1,
        deck_lands=deck["lands"],
        deck_rocks=deck["ramp"],
        deck_draw=deck["draw"],
        games=run.games,
    )
    keep, mulligan = result["keep"], result["mulligan"]
    run.add_row(
        "two-land-hand",
        "Two lands and a rock: keep or mulligan?",
        f"keep: mana spent T1-8 {keep['mana_spent_t1_t8']:.1f}, stuck on 2 "
        f"lands T4 {keep['p_stuck_on_2_t4']:.0%}; mulligan: "
        f"{mulligan['mana_spent_t1_t8']:.1f}, "
        f"{mulligan['p_stuck_on_2_t4']:.0%}",
        keep["mana_spent_t1_t8"] - mulligan["mana_spent_t1_t8"],
        value_label="mana spent T1-8, keep minus mulligan",
        details=sim_rows.StuckHandDetails(
            keep=keep["mana_spent_t1_t8"],
            mulligan=mulligan["mana_spent_t1_t8"],
            stuck_t4=(keep["p_stuck_on_2_t4"], mulligan["p_stuck_on_2_t4"]),
        ),
    )


def _needs_ramp(deck: classify.Profile) -> str:
    """Says why the two-land hand can't be dealt: it has a mana rock."""
    if deck["ramp"]:
        return ""
    return "the hand needs a mana rock and your deck has no ramp"


TWO_LAND_HAND = sim_run.Question(
    "two-land-hand",
    "Two lands and a rock: keep or mulligan?",
    _run_two_land_hand,
    hand=(2, 5),
    needs=_needs_ramp,
)


def _run_slow_hand(run: sim_run.SimRun) -> None:
    """Video 6: three lands and nothing to cast before turn 4."""
    sim = run.load("slow-hand", "slowhand")
    hand = [sim.parse_card(cost) for cost in ("4", "5", "6", "7")]
    result = sim.hand_test(
        lands=3, cards=hand, random_search=True, **run.mix_settings()
    )
    run.add_row(
        "slow-hand",
        "Three lands and nothing to cast before turn 4: keep?",
        f"keep: spent T1-8 {result['keep']['spent_t1_t8']:.1f}; mulligan: "
        f"{result['mulligan']['spent_t1_t8']:.1f}",
        result["keep"]["spent_t1_t8"] - result["mulligan"]["spent_t1_t8"],
        value_label="mana spent T1-8, keep minus mulligan",
        details=sim_rows.HandDetails(
            keep=result["keep"]["spent_t1_t8"],
            mulligan=result["mulligan"]["spent_t1_t8"],
        ),
    )


SLOW_HAND = sim_run.Question(
    "slow-hand",
    "Three lands and nothing to cast before turn 4: keep?",
    _run_slow_hand,
    hand=(3, 4),
)


def _run_solring(run: sim_run.SimRun) -> None:
    """Video 7: one land and Sol Ring."""
    sim = run.load("solring", "solring")
    result = sim.hand_test(
        lands=1,
        colors=True,
        pips=run.deck["pips"],
        random_search=True,
        **run.mix_settings(),
    )
    keep, mulligan = result["keep"], result["mulligan"]
    run.add_row(
        "solring",
        "One land and Sol Ring: keep?",
        f"keep: spent T1-8 {keep['spent_t1_t8']:.1f}, stuck T4 "
        f"{keep['stuck_t4']:.0%}; mulligan: {mulligan['spent_t1_t8']:.1f}, "
        f"{mulligan['stuck_t4']:.0%}",
        keep["spent_t1_t8"] - mulligan["spent_t1_t8"],
        value_label="mana spent T1-8, keep minus mulligan",
        details=sim_rows.StuckHandDetails(
            keep=keep["spent_t1_t8"],
            mulligan=mulligan["spent_t1_t8"],
            stuck_t4=(keep["stuck_t4"], mulligan["stuck_t4"]),
        ),
    )


SOL_RING = sim_run.Question(
    "solring",
    "One land and Sol Ring: keep?",
    _run_solring,
    hand=(1, 6),
)


def _run_five_lands(run: sim_run.SimRun) -> None:
    """Video 9: five lands and two spells."""
    sim = run.load("five-lands", "fivelands")
    result = sim.hand_test(lands=5, **run.mix_settings())
    run.add_row(
        "five-lands",
        "Five lands and two spells: keep?",
        f"keep: spent T1-8 {result['keep']['spent_t1_t8']:.1f}; mulligan: "
        f"{result['mulligan']['spent_t1_t8']:.1f}",
        result["keep"]["spent_t1_t8"] - result["mulligan"]["spent_t1_t8"],
        value_label="mana spent T1-8, keep minus mulligan",
        details=sim_rows.HandDetails(
            keep=result["keep"]["spent_t1_t8"],
            mulligan=result["mulligan"]["spent_t1_t8"],
        ),
    )


FIVE_LANDS = sim_run.Question(
    "five-lands",
    "Five lands and two spells: keep?",
    _run_five_lands,
    hand=(5, 2),
)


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


def _run_missing_color(run: sim_run.SimRun) -> None:
    """Video 10: three lands of one color and none of your other.

    Real colored mana, with your lands' real colors: three lands that make
    only your main color and four random spells. It plays the typical ramp
    and draw mix (as slow-hand does) and colored pips spread like the video's
    deck; your commander's ability isn't in it. Your commander pays its own
    colored cost (Sisay's one white, not one mana of each of your colors),
    and two are cast one at a time.
    """
    deck = run.deck
    sim = run.load("missing-color", "missingcolor")
    setup = colored_lands(deck)
    colors, main = setup["colors"], setup["main"]
    missing = "".join(color for color in colors if color != main)
    cost = commander_cost(deck)
    result = sim.hand_test(
        lands=(main,) * MISSING_COLOR_HAND[0],
        deck_lands=deck["lands"],
        ramp=run.mix_ramp,
        draw=run.mix_draw,
        avg=deck["avg"],
        commander=deck["commander"],
        colors=colors,
        duals=0,
        split=setup["split"],
        land_list=setup["land_list"],
        games=run.games,
        **cost,
    )
    keep, mulligan = result["keep"], result["mulligan"]
    run.add_row(
        "missing-color",
        f"Three {main} lands, no {missing} ({setup['duals']} of your lands "
        f"make every color): keep?",
        f"keep: all colors by T4 {keep['colors_by_t4']:.0%}, "
        f"{'both commanders out' if cost['partner'] else 'commander'} turn "
        f"{keep['cmdr_turn']:.2f}, spent T1-8 {keep['spent_t1_t8']:.1f}; "
        f"mulligan: {mulligan['colors_by_t4']:.0%}, "
        f"{mulligan['cmdr_turn']:.2f}, {mulligan['spent_t1_t8']:.1f}",
        keep["spent_t1_t8"] - mulligan["spent_t1_t8"],
        value_label="mana spent T1-8, keep minus mulligan",
        details=sim_rows.MissingColorDetails(
            keep=keep["spent_t1_t8"],
            mulligan=mulligan["spent_t1_t8"],
            main=main,
            missing=missing,
            colors_by_t4=(keep["colors_by_t4"], mulligan["colors_by_t4"]),
        ),
    )


def _needs_missing_color(deck: classify.Profile) -> str:
    """Says why no color can be missing from a hand, or ""."""
    if len(deck.get("colors", "")) < 2:
        return (
            "your commander has fewer than two colors, so no color can "
            "be missing"
        )
    needed = MISSING_COLOR_HAND[0]
    if colored_lands(deck)["main_lands"] < needed:
        return (
            f"your deck has fewer than {needed} lands that make only your "
            f"main color"
        )
    return ""


MISSING_COLOR = sim_run.Question(
    "missing-color",
    "Three lands of one color, none of your other: keep?",
    _run_missing_color,
    hand=MISSING_COLOR_HAND,
    needs=_needs_missing_color,
)
