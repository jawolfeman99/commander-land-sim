"""card-draw: what are your draw cards worth?

The card draw video's question: your deck plays next to the same deck with no
draw cards, more of its other spells in their place. The value is the chance
your hand is empty by turn 8. The video's sim counts a little differently from
curve.py, so its numbers compare with each other, not with your-deck's.
"""

import html
from typing import TypedDict

from modules import (
    advice,
    charts,
    classify,
    deck_results,
    notes,
    question,
    sim_rows,
    sim_run,
    sim_tables,
)
from modules.questions import your_deck

# An empty hand by turn 8 in more games than the benchmark deck by this much
# is worth a look.
MORE_EMPTY = 0.05


class Details(TypedDict):
    """Your draw cards (how many) next to none."""

    draw: int
    with_draw: sim_rows.GameStats
    no_draw: sim_rows.GameStats


def _ask(run: sim_run.SimRun) -> question.Answer[Details]:
    """Plays your deck with its draw, and with none."""
    deck = run.deck
    sim = run.load("card-draw", "draw")
    draw = run.draw_counts(sim)
    settings = {
        "lands": deck["lands"],
        "ramp": run.ramp_counts(sim),
        "commander": deck["commander"],
        "games": run.games,
        "curve": run.spell_curve,
        "random_search": True,
        "cmdr_ability": run.cmdr_ability,
    }
    with_draw = sim.deck_test(draw=draw, **settings)
    # The draw cards' slots go to more of your other spells, not blanks.
    no_draw = sim.deck_test(draw=dict.fromkeys(draw, 0), **settings)
    return question.Answer(
        f"empty hand by T8: {with_draw['empty_t8']:.0%} (with no draw: "
        f"{no_draw['empty_t8']:.0%}); mana spent T1-10 "
        f"{with_draw['spent_t1_t10']:.1f} vs {no_draw['spent_t1_t10']:.1f}",
        value=with_draw["empty_t8"],
        value_label="chance of an empty hand by turn 8",
        details=Details(
            draw=deck["draw"],
            with_draw=sim_rows.game_stats(with_draw),
            no_draw=sim_rows.game_stats(no_draw),
        ),
        question=f"What are your {deck['draw']} draw cards worth?",
    )


def _verdict(
    details: Details, margin: advice.Margin, rows: sim_rows.Rows
) -> advice.Finding:
    """How often you run out of cards, with and without your draw."""
    del margin
    with_draw, no_draw = details["with_draw"], details["no_draw"]
    saved = no_draw["empty_t8"] - with_draw["empty_t8"]
    text = (
        f"Your {details['draw']} draw cards keep your hand from running "
        f"out by turn 8 in {saved * 100:.0f} more games out of 100 than "
        "with none."
    )
    whole = your_deck.QUESTION.details_in(rows)
    if whole:
        yours, typical = whole["yours"], whole["typical"]
        text = (
            f"Your hand is empty by turn 8 in {yours['empty_t8']:.0%} of "
            f"games (the benchmark deck: {typical['empty_t8']:.0%}). " + text
        )
        if yours["empty_t8"] > typical["empty_t8"] + MORE_EMPTY:
            return advice.finding(
                advice.LOOK,
                "You run out of cards more than the benchmark deck",
                text + " More card draw, or a few more spells in place of "
                "lands or ramp, keeps your hand full.",
            )
    return advice.finding(
        advice.GOOD, "Your card draw keeps your hand going", text
    )


def _tables(details: Details) -> list[sim_tables.Table]:
    """Your card draw next to none."""
    return [
        sim_tables.compare(
            [f"Your {details['draw']} draw cards", "None"],
            [details["with_draw"], details["no_draw"]],
        )
    ]


def _section(details: Details, found: deck_results.DeckResults) -> list[str]:
    """How often your hand runs out, turn by turn, with your draw and none."""
    turns = [str(turn) for turn in range(1, sim_rows.TURNS + 1)]
    with_draw = details["with_draw"]["empty_by_turn"]
    no_draw = details["no_draw"]["empty_by_turn"]
    return [
        *_pricey_draw(found.entries),
        '<p class="note">This chart comes from the card draw video\'s '
        "sim, which counts a little differently from the charts above: "
        "compare its two lines with each other.</p>",
        charts.lines(
            "Chance your hand is empty, with and without your card draw",
            turns,
            [
                (f"With your {details['draw']} draw", with_draw),
                ("With none", no_draw),
            ],
            lambda value: f"{value:.0%}",
            y_label="% of games, empty hand",
            caption="Turn",
            top=max(*with_draw, *no_draw, 0.1),
        ),
        charts.number_table(
            ["Turn", "Empty hand: with your draw", "with none"],
            [
                [turn, f"{drawing:.0%}", f"{none:.0%}"]
                for turn, drawing, none in zip(
                    turns, with_draw, no_draw, strict=True
                )
            ],
        ),
    ]


def _pricey_draw(entries: list[classify.Entry]) -> list[str]:
    """Returns the note that some card draw costs more than the sims charge."""
    pricey = [
        str(entry["name"])
        for entry in entries
        if entry.get("kind") in notes.SIM_DRAW
        and notes.flatters(entry.get("not_modeled", ""))
    ]
    if not pricey:
        return []
    one = len(pricey) == 1
    return [
        f'<p class="note">{html.escape("; ".join(pricey))} '
        f"{'costs' if one else 'cost'} more than the sims charge for card "
        "draw, so your real games draw a little less than this (see "
        '<a href="#checks">Card checks</a>).</p>'
    ]


QUESTION = question.Question(
    folder="card-draw",
    text="What are your draw cards worth?",
    topic="Ramp and card draw",
    shape=Details,
    ask=_ask,
    tables=_tables,
    verdict=_verdict,
    about="card draw",
    heading="Ramp and card draw",
    title="Card draw",
    section=_section,
)
