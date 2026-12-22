"""colors: does your mana base fix your colors well enough?

The color fixing video's question: your lands' colors next to lands that all
make every color. Both decks play the same shuffles with your spells' colors
(how many cards need each) and your commander's own cost. Every land counts as
untapped in both, so the gap is what the colors alone cost: the tapped
question has the rest. As in the missing-color sim, a fetch land makes any
color it can find, your commander's ability isn't in it, and draw and a green
deck's ramp are the typical mix. A deck without green has no Rampant Growth to
find its colors: its ramp is all mana rocks. The value is the mana your colors
cost you by turn 8.
"""

from typing import TypedDict

from modules import (
    advice,
    charts,
    classify,
    deck_colors,
    deck_results,
    question,
    sim_rows,
    sim_run,
    sim_tables,
    wording,
)

# Colors that cost this much mana over 8 turns need more lands that fix them
# (try); less, but more than advice.SMALL_MANA, is worth a look.
FIX_LANDS = 1.0
# Less than this shows as no mana at all.
SMALLEST_SHOWN = 0.05


class Details(TypedDict):
    """Your lands next to lands that all make every color.

    Attributes:
        colors: Your deck's colors, such as "GU".
        lands: How many lands it plays.
        every: How many of them make every one of your colors.
        lands_by_color: {color: the lands that make it}.
        cards_by_color: {color: the nonland cards that need it}.
        pair: Whether it has two commanders; the commander's turn is then
            the turn both are out.
        yours: How your deck plays.
        perfect: How it plays if every land makes every color.
        stuck_t5: Cards in hand on turn 5 that you can't make the colors
            for (your lands, perfect ones).
        colors_by_turn: {turn: the chance you can make all your colors}.
    """

    colors: str
    lands: int
    every: int
    lands_by_color: dict[str, int]
    cards_by_color: dict[str, int]
    pair: bool
    yours: sim_rows.GameStats
    perfect: sim_rows.GameStats
    stuck_t5: tuple[float, float]
    colors_by_turn: dict[int, float]


def _all_one_color(land_list: list[str]) -> list[str]:
    """Turns a deck's lands into ones that all make every color.

    When any land pays for anything, a deck plays like a one-color deck, so
    every land here makes "G" and the deck is all green. Land search
    (Rampant Growth) only takes lands that make one color, the basics: "GG"
    is a land that makes green too but that it can't find, so it finds a
    land exactly as often as in your deck. With every land making every
    color outright it would find none, and the perfect deck would lose.
    """
    return ["G" if len(made) == 1 else "GG" for made in land_list]


def _every_color(count: int) -> str:
    """Says a deck's colors all together: "both", or "all 3"."""
    return "both" if count == 2 else f"all {count}"


def _ask(run: sim_run.SimRun) -> question.Answer[Details]:
    """Plays your deck with its lands' colors, and with perfect ones."""
    deck = run.deck
    sim = run.load("colors", "fixing")
    colors = deck["colors"]
    lands = deck_colors.colored_lands(deck)
    land_list = lands["land_list"]
    needs = deck.get("spell_colors") or {}
    split: list[float] = [needs.get(color, 0) for color in colors]
    if not any(split):
        split = lands["split"]
    main = colors[split.index(max(split))]
    cost = deck_colors.commander_cost(deck)
    partner = cost["partner"]
    sol = min(1, deck["sol"], run.mix_ramp)
    # The video's rocks_for_lands takes them out of the lands it's given.
    rocks = 0 if "G" in colors else run.mix_ramp - sol
    settings = {
        "lands": deck["lands"] + rocks,
        "rocks_for_lands": rocks,
        "ramp": run.mix_ramp if "G" in colors else sol,
        "draw": run.mix_draw,
        "avg": deck["avg"],
        "commander": deck["commander"],
        "games": run.games,
    }
    yours = sim.deck_test(
        colors=colors,
        land_list=land_list,
        split=split,
        # The video's draw is blue; a deck without blue draws in its main
        # color.
        draw_color="U" if "U" in colors else main,
        **cost,
        **settings,
    )
    perfect = sim.deck_test(
        colors="G",
        land_list=_all_one_color(land_list),
        cmdr_colors="G" * len(cost["cmdr_colors"]),
        partner=(partner[0], "G" * len(partner[1])) if partner else None,
        **settings,
    )
    lands_by_color = {
        color: sum(color in made for made in land_list) for color in colors
    }
    return question.Answer(
        f"mana spent T1-8 {yours['spent_t1_t8']:.1f} vs "
        f"{perfect['spent_t1_t8']:.1f} if every land made every color; "
        f"{'both commanders out' if partner else 'commander'} turn "
        f"{yours['cmdr_turn']:.2f} vs {perfect['cmdr_turn']:.2f}; "
        f"{_every_color(len(colors))} colors by T4 "
        f"{yours['colors_by_t4']:.0%}; lands that make each color: "
        + ", ".join(
            f"{color} {count}" for color, count in lands_by_color.items()
        ),
        value=yours["spent_t1_t8"] - perfect["spent_t1_t8"],
        value_label="mana spent T1-8, your lands minus lands that make "
        "every color",
        details=Details(
            colors=colors,
            lands=deck["lands"],
            every=lands["duals"],
            lands_by_color=lands_by_color,
            cards_by_color={color: needs.get(color, 0) for color in colors},
            pair=partner is not None,
            yours=sim_rows.game_stats(yours),
            perfect=sim_rows.game_stats(perfect),
            stuck_t5=(yours["color_stuck_t5"], perfect["color_stuck_t5"]),
            colors_by_turn={
                turn: yours[f"colors_by_t{turn}"] for turn in (2, 3, 4, 5, 6)
            },
        ),
    )


def _needs_two_colors(deck: classify.Profile) -> str:
    """Says why there are no colors to fix, or ""."""
    if len(deck.get("colors", "")) < 2:
        return (
            "your commander has fewer than two colors, so there are no "
            "colors to fix"
        )
    return ""


def _verdict(
    details: Details, margin: advice.Margin, rows: sim_rows.Rows
) -> advice.Finding:
    """What your lands' colors cost, next to lands that make every color."""
    del rows
    yours, perfect = details["yours"], details["perfect"]
    cost = perfect["spent_t1_t8"] - yours["spent_t1_t8"]
    later = yours["cmdr_turn"] - perfect["cmdr_turn"]
    text = (
        "Next to the same deck with lands that all make every color, yours "
        + (
            f"spends {advice.mana(cost)} less mana on spells by turn 8"
            if cost >= SMALLEST_SHOWN
            else "spends as much mana on spells by turn 8"
        )
        + (
            ", and both your commanders are out "
            if details["pair"]
            else ", and your commander comes down "
        )
        + (
            f"{later:.1f} turns later"
            if later >= advice.SOONER
            else "just as soon"
        )
        + f". You can make {_every_color(len(details['colors']))} of "
        f"your colors by turn 4 in {details['colors_by_turn'][4]:.0%} of games."
    )
    if not advice.is_clear(cost, margin, advice.SMALL_MANA):
        return advice.finding(
            advice.GOOD, "Your lands make your colors well enough", text
        )
    if cost < FIX_LANDS:
        return advice.finding(
            advice.LOOK,
            "Your lands hold your colors back a little",
            text + " A few more lands that make two or more of your colors, "
            "in place of ones that make only one, would help a little.",
        )
    return advice.finding(
        advice.TRY,
        "Play more lands that make two or more of your colors",
        text + " Lands like Command Tower or Breeding Pool, in place of ones "
        "that make only one color, close the gap. Start with the color the "
        "chart below shows short of lands.",
    )


def _tables(details: Details) -> list[sim_tables.Table]:
    """Your colors: the cost of missing one, and what makes each."""
    games = sim_tables.compare(
        ["Your lands", "If every land made every color"],
        [details["yours"], details["perfect"]],
        ("cmdr_turn", "spent_t1_t8", "spent_t1_t12"),
    )
    stuck = [f"{cards:.1f}" for cards in details["stuck_t5"]]
    games.lines.append(["Cards in hand with no color for, turn 5", *stuck])
    return [
        games,
        sim_tables.Table(
            ["Color", "Lands that make it", "Cards that need it"],
            [
                [
                    deck_colors.COLOR_NAMES.get(color, color).capitalize(),
                    str(details["lands_by_color"].get(color, 0)),
                    str(details["cards_by_color"].get(color, 0)),
                ]
                for color in details["colors"]
            ],
        ),
        sim_tables.Table(
            ["By turn", "All your colors"],
            [
                [str(turn), f"{chance:.0%}"]
                for turn, chance in sorted(details["colors_by_turn"].items())
            ],
        ),
    ]


def _section(details: Details, found: deck_results.DeckResults) -> list[str]:
    """Which color is short of lands, and when you can make them all."""
    del found
    colors = details["colors"]
    names = [deck_colors.COLOR_NAMES[color].capitalize() for color in colors]
    by_turn = details["colors_by_turn"]
    turns = sorted(by_turn)
    every = _every_color(len(colors))
    yours, perfect = details["yours"], details["perfect"]
    commander = "Both commanders out" if details["pair"] else "Commander out"
    return [
        '<div class="charts2"><div>',
        "<h3>Lands and cards of each color</h3>",
        charts.grouped_bars(
            "Lands that make each of your colors, and cards that need it",
            names,
            [
                (
                    "Lands that make it",
                    [details["lands_by_color"][color] for color in colors],
                ),
                (
                    "Cards that need it",
                    [details["cards_by_color"][color] for color in colors],
                ),
            ],
            lambda value: f"{value:.0f}",
            y_label="Number of cards",
            caption="A land or card of two colors counts for both",
        ),
        "</div><div>",
        f"<h3>Can you make {every} of your colors?</h3>",
        charts.bars(
            f"Chance you can make {every} of your colors, by turn",
            [f"by turn {turn}" for turn in turns],
            [by_turn[turn] for turn in turns],
            lambda value: f"{value:.0%}",
            y_label=f"% of games with {every} colors",
            caption="Counting lands, mana rocks and land ramp",
        ),
        "</div></div>",
        f'<p class="note">{details["every"]} of your '
        f"{wording.plural(details['lands'], 'land')} make {every} of your "
        "colors. "
        "A color with many cards and few lands is the one to add lands for. "
        "A fetch land counts for every color it can find. Lands that enter "
        "tapped count as untapped here, since what that costs is measured "
        "on its own.</p>",
        charts.number_table(
            ["", "Your lands", "If every land made every color"],
            [
                [
                    "Mana spent by turn 8",
                    f"{yours['spent_t1_t8']:.2f}",
                    f"{perfect['spent_t1_t8']:.2f}",
                ],
                [
                    f"{commander}, average turn",
                    f"{yours['cmdr_turn']:.2f}",
                    f"{perfect['cmdr_turn']:.2f}",
                ],
                [
                    "Cards in hand on turn 5 you can't make the colors for",
                    *(f"{stuck:.2f}" for stuck in details["stuck_t5"]),
                ],
            ],
        ),
    ]


QUESTION = question.Question(
    folder="colors",
    text="Does your mana base fix your colors well enough?",
    topic="Lands and colors",
    shape=Details,
    ask=_ask,
    tables=_tables,
    verdict=_verdict,
    about="your colors",
    heading="Your colors",
    section=_section,
    needs=_needs_two_colors,
)
