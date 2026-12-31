"""colors: does your mana base fix your colors well enough?

The color fixing video's question: your lands' colors next to lands that all
make every color. Both decks play the same shuffles with your spells' colors
(how many cards need each) and your commander's own cost. Every land counts as
untapped in both, so the gap is what the colors alone cost: the tapped
question has the rest (see deck_colors.play). The value is the mana your
colors cost you by turn 8.
"""

import html
from typing import TypedDict

from modules import (
    advice,
    cardtext,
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
        colorless: How many of them make none of your colors.
        limited: How many of those do, but only for some of your cards
            (land_cards.limit_colors). Missing from older results.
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
    colorless: int
    limited: int
    lands_by_color: dict[str, int]
    cards_by_color: dict[str, int]
    pair: bool
    yours: sim_rows.GameStats
    perfect: sim_rows.GameStats
    stuck_t5: tuple[float, float]
    colors_by_turn: dict[int, float]


def _every_color(count: int) -> str:
    """Says a deck's colors all together: "both", or "all 3"."""
    return "both" if count == 2 else f"all {count}"


def _ask(run: sim_run.SimRun) -> question.Answer[Details]:
    """Plays your deck with its lands' colors, and with perfect ones."""
    deck = run.deck
    colors = deck["colors"]
    lands = deck_colors.colored_lands(deck)
    needs = deck.get("spell_colors") or {}
    pair = classify.is_pair(deck)
    yours = deck_colors.play(run)
    perfect = deck_colors.play(run, perfect=True)
    lands_by_color = {
        color: sum(color in made for made in lands["land_list"])
        for color in colors
    }
    return question.Answer(
        f"mana spent T1-8 {yours['spent_t1_t8']:.1f} vs "
        f"{perfect['spent_t1_t8']:.1f} if every land made every color; "
        f"{'both commanders out' if pair else 'commander'} turn "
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
            # Not the sims' lands: these are named, so they're your deck's.
            colorless=(deck.get("land_colors") or {}).get("", 0),
            limited=deck.get("limited_lands", 0),
            lands_by_color=lands_by_color,
            cards_by_color={color: needs.get(color, 0) for color in colors},
            pair=pair,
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


def _no_use(details: Details) -> int:
    """Counts the lands that make none of your colors for any card."""
    return max(0, details["colorless"] - details.get("limited", 0))


def _lands_to_swap(details: Details) -> str:
    """Says which lands to swap for ones that fix your colors, worst first.

    A land that makes none of your colors holds them back the most. Swapping
    Sonic the Hedgehog's 2 worst for lands of two colors brought his commander
    out twice as much sooner as swapping 2 that made one color. Not Cavern of
    Souls, which makes every color for The Ur-Dragon and its Dragons.
    """
    count = _no_use(details)
    if not count:
        return "Swap out ones that make only one."
    one = count == 1
    return (
        f"Swap out the {wording.count_word(count)} that "
        f"{'makes' if one else 'make'} none of them first (if you can spare "
        f"what else {'it does' if one else 'they do'}), then ones that make "
        "only one."
    )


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
        + ", and "
        + wording.your_commander(details["pair"], "comes down ", "are out ")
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
            f"{text} A few more lands that make two or more of your colors "
            f"would help a little. {_lands_to_swap(details)}",
        )
    return advice.finding(
        advice.TRY,
        "Play more lands that make two or more of your colors",
        f"{text} Lands that make two or more of your colors close the gap. "
        f"{_lands_to_swap(details)} Start with the color the chart below "
        "shows short of lands.",
    )


def to_fix(rows: sim_rows.Rows) -> str:
    """Says what to do about your colors, or "" if they cost you little.

    The vital signs leave colors out, so whatever calls a deck healthy by
    them asks this too.

    Args:
        rows: The sims' rows by folder.
    """
    verdict = QUESTION.verdict_in(rows)
    if verdict is None or verdict["status"] != advice.TRY:
        return ""
    title = verdict["title"]
    return title[0].lower() + title[1:]


def _cost_table(details: Details) -> sim_tables.Table:
    """Lays out what missing a color costs you."""
    games = sim_tables.compare(
        ["Your lands", "If every land made every color"],
        [details["yours"], details["perfect"]],
        ("spent_t1_t8", "spent_t1_t12", "cmdr_turn"),
    )
    if details["pair"]:
        games.lines[-1][0] = "Both commanders cast by turn (average)"
    games.lines.append(
        [
            "Cards in hand on turn 5 you can't make the colors for",
            *(f"{cards:.2f}" for cards in details["stuck_t5"]),
        ]
    )
    return games


def _tables(details: Details) -> list[sim_tables.Table]:
    """Your colors: the cost of missing one, and what makes each."""
    return [
        _cost_table(details),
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


def _no_colors(details: Details, entries: list[classify.Entry]) -> str:
    """Names the lands that make none of your colors, or only for some cards.

    Returns:
        A sentence for each of the two, or "" if every land makes one.
    """
    # The lands' names, by what limits their colors ("" for no colors at all).
    names: dict[str, list[str]] = {}
    for entry in entries:
        if entry["kind"] == "land" and not classify.colors_made(
            entry, details["colors"]
        ):
            names.setdefault(entry.get("limited", ""), []).append(
                cardtext.called(entry)
            )
    text = ""
    if count := _no_use(details):
        text += (
            f"{count} {wording.verb(count, 'make')} none of them "
            f"({wording.join_names(names.pop('', []))}). "
        )
    if count := details["colorless"] - count:
        casts = "; ".join(
            f"{wording.join_names(lands)}: {limit}"
            for limit, lands in names.items()
            if limit
        )
        text += (
            f"{count} {wording.verb(count, 'make')} colors for only some of "
            f"your cards, so {'it isn' if count == 1 else 'they aren'}'t "
            f"counted as making them ({casts}). "
        )
    return text


def _section(details: Details, found: deck_results.DeckResults) -> list[str]:
    """Which color is short of lands, and when you can make them all."""
    colors = details["colors"]
    names = [deck_colors.COLOR_NAMES[color].capitalize() for color in colors]
    by_turn = details["colors_by_turn"]
    turns = sorted(by_turn)
    every = _every_color(len(colors))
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
            charts.WHOLE,
            y_label="Number of cards",
            caption="A land or card of two colors counts for both",
        ),
        "</div><div>",
        f"<h3>Can you make {every} of your colors?</h3>",
        charts.bars(
            f"Chance you can make {every} of your colors, by turn",
            [f"by turn {turn}" for turn in turns],
            [by_turn[turn] for turn in turns],
            charts.PERCENT,
            y_label=f"% of games with {every} colors",
            caption="Counting lands, mana rocks and land ramp",
        ),
        "</div></div>",
        f'<p class="note">{details["every"]} of your '
        f"{wording.plural(details['lands'], 'land')} "
        f"{wording.verb(details['every'], 'make')} {every} of your colors. "
        f"{html.escape(_no_colors(details, found.entries))}"
        "A color with many cards and few lands is the one to add lands for. "
        "A fetch land counts for every color it can find in your deck, and a "
        "land that has you choose a color (Thriving Isle) for every one you "
        "could choose.</p>",
        charts.number_table(_cost_table(details)),
    ]


def _what_counts(details: Details, rows: sim_rows.Rows) -> str:
    """Says that tapped lands aren't counted here (the tapped question has)."""
    del details, rows
    return (
        "Lands that enter tapped count as untapped here, since what that "
        "costs is measured on its own."
    )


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
    counts=_what_counts,
    needs=_needs_two_colors,
)
