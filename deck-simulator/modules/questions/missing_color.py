"""missing-color: three lands of one color and none of your other, keep?

The missing color video's question. It plays real colored mana with your
lands' real colors: three lands that make only your main color, and four
random spells. Your ramp and draw are the typical mix (as slow-hand's are) and
the spells' colors are spread like the video's deck; your commander's ability
isn't in it. Your commander pays its own colored cost (Sisay's one white, not
one mana of each of your colors), and two are cast one at a time.
"""

from modules import (
    classify,
    deck_colors,
    hands,
    question,
    sim_run,
    sim_tables,
    wording,
)

# The hand: (lands of one color, other cards).
HAND = (3, 4)


class Details(hands.HandDetails):
    """A hand with all its lands in one color.

    Attributes:
        main: The color those lands make, such as "G".
        missing: Your other colors, such as "UR".
        colors_by_t4: Chance of making every color by turn 4 (keeping,
            after a mulligan).
    """

    main: str
    missing: str
    colors_by_t4: tuple[float, float]


def _ask(run: sim_run.SimRun) -> question.Answer[Details]:
    """Keeps three lands of your main color, or mulligans them."""
    deck = run.deck
    sim = run.load("missing-color", "missingcolor")
    lands = deck_colors.colored_lands(deck)
    colors, main = lands["colors"], lands["main"]
    missing = "".join(color for color in colors if color != main)
    cost = deck_colors.commander_cost(deck)
    settings = run.mix_settings()
    # The sims with real colors don't play what a commander does.
    del settings["cmdr_ability"]
    result = sim.hand_test(
        lands=(main,) * HAND[0],
        colors=colors,
        duals=0,
        **deck_colors.spell_colors(deck, len(colors)),
        land_list=lands["land_list"],
        colorless=deck.get("colorless"),
        **settings,
        **cost,
    )
    keep, mulligan = result["keep"], result["mulligan"]
    return question.Answer(
        f"keep: all colors by T4 {keep['colors_by_t4']:.0%}, "
        f"{'both commanders out' if cost['partner'] else 'commander'} turn "
        f"{keep['cmdr_turn']:.2f}, spent T1-8 {keep['spent_t1_t8']:.1f}; "
        f"mulligan: {mulligan['colors_by_t4']:.0%}, "
        f"{mulligan['cmdr_turn']:.2f}, {mulligan['spent_t1_t8']:.1f}",
        value=keep["spent_t1_t8"] - mulligan["spent_t1_t8"],
        value_label=hands.VALUE_LABEL,
        details=Details(
            keep=keep["spent_t1_t8"],
            mulligan=mulligan["spent_t1_t8"],
            main=main,
            missing=missing,
            colors_by_t4=(keep["colors_by_t4"], mulligan["colors_by_t4"]),
        ),
        question=f"Three {main} lands, no {missing} ({lands['duals']} of your "
        f"lands {wording.verb(lands['duals'], 'make')} every color): keep?",
    )


def _needs_missing_color(deck: classify.Profile) -> str:
    """Says why no color can be missing from a hand, or ""."""
    if len(deck.get("colors", "")) < 2:
        return (
            "your commander has fewer than two colors, so no color can "
            "be missing"
        )
    if deck_colors.colored_lands(deck)["main_lands"] < HAND[0]:
        return (
            f"your deck has fewer than {HAND[0]} lands that make only your "
            f"main color"
        )
    return ""


def _name(details: Details) -> str:
    """Names the hand by its colors: "3 green lands, no blue"."""
    names = deck_colors.COLOR_NAMES
    main = names.get(details["main"], "one color")
    missing = wording.join_words(
        [names.get(color, color) for color in details["missing"]], "or"
    )
    return f"3 {main} lands, no {missing}"


def _tables(details: Details) -> list[sim_tables.Table]:
    """The hand, with the chance of making every color."""
    return hands.hand_tables(
        details, ("All your colors by turn 4", details["colors_by_t4"])
    )


QUESTION = hands.hand_question(
    folder="missing-color",
    text="Three lands of one color, none of your other: keep?",
    hand=HAND,
    name=_name,
    shape=Details,
    ask=_ask,
    tables=_tables,
    needs=_needs_missing_color,
)
