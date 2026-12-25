"""card-draw: what are your draw cards worth?

The card draw video's question: your deck plays next to the same deck with no
draw cards, more of its other spells in their place. The value is the chance
your hand is empty by turn 8. The video's sim plays no tapped lands, so your
deck plays on the curve engine, as it does everywhere else.
"""

import html
from typing import TypedDict

from modules import (
    advice,
    cardsort,
    cardtext,
    charts,
    classify,
    deck_results,
    health,
    question,
    sim_rows,
    sim_run,
    sim_tables,
    whole_deck,
    wording,
)
from modules.questions import your_deck

# The least change in how often your hand runs out that's worth naming.
NOTICE = health.sign_for("empty_t8").notice


class Details(TypedDict):
    """Your draw cards (how many) next to none."""

    draw: int
    with_draw: sim_rows.GameStats
    no_draw: sim_rows.GameStats


def _ask(run: sim_run.SimRun) -> question.Answer[Details]:
    """Plays your deck with its draw, and with none."""
    deck = run.deck
    sim = run.load("curve", "curve")
    with_draw = whole_deck.play(run, sim)
    # The draw cards' slots go to more of your other spells, not blanks.
    no_draw = whole_deck.play(run, sim, {"draw": {}})
    return question.Answer(
        f"empty hand by T8: {with_draw['empty_t8']:.0%} (with no draw: "
        f"{no_draw['empty_t8']:.0%}); mana spent T1-10 "
        f"{with_draw['spent_t1_t10']:.1f} vs {no_draw['spent_t1_t10']:.1f}",
        value=with_draw["empty_t8"],
        value_label="chance of an empty hand by turn 8",
        details=Details(
            draw=deck["draw"],
            with_draw=with_draw,
            no_draw=no_draw,
        ),
        question=f"What are your draw cards ({deck['draw']}) worth?",
    )


def _saved(details: Details) -> float:
    """Returns the share of games your draw keeps your hand from running out.

    Below zero if your hand runs out more often with it: a cheap card that
    draws one is soon cast, and a bigger spell in its place stays in hand.
    """
    return details["no_draw"]["empty_t8"] - details["with_draw"]["empty_t8"]


def _worth(details: Details) -> str:
    """Says what your draw cards do for how often your hand runs out."""
    if not details["draw"]:
        return "Your deck has no card draw."
    saved = _saved(details)
    cards = wording.plural(details["draw"], "draw card")
    one = details["draw"] == 1
    if saved >= NOTICE:
        return (
            f"Your {cards} {'keeps' if one else 'keep'} your hand from "
            f"running out by turn 8 in {saved * 100:.0f} more games out of 100 "
            "than with none."
        )
    if saved <= -NOTICE:
        return (
            f"With more of your other spells in place of your {cards}, your "
            f"hand would run out by turn 8 in {-saved * 100:.0f} fewer games "
            "out of 100."
        )
    return (
        f"Your {cards} {'makes' if one else 'make'} little difference to how "
        "often your hand runs out by turn 8."
    )


def _verdict(
    details: Details, margin: advice.Margin, rows: sim_rows.Rows
) -> advice.Finding:
    """How often you run out of cards, with and without your draw."""
    del margin
    text = _worth(details)
    empty = your_deck.vital_signs(rows).get("empty_t8")
    if empty:
        text = (
            f"{empty.says()} Benchmark deck: {empty.show(empty.benchmark)}. "
            + text
        )
        if empty.off:
            return advice.finding(
                advice.LOOK,
                "You run out of cards more than the benchmark deck",
                text + " More card draw, or a few more spells in place of "
                "lands or ramp, keeps your hand full.",
            )
    return advice.finding(
        advice.GOOD,
        "Your card draw keeps your hand going"
        if _saved(details) >= NOTICE
        else "Your hand lasts, with or without your card draw",
        text,
    )


def _tables(details: Details) -> list[sim_tables.Table]:
    """Your card draw next to none."""
    return [
        sim_tables.compare(
            [f"Your draw cards ({details['draw']})", "None"],
            [details["with_draw"], details["no_draw"]],
        )
    ]


def _section(details: Details, found: deck_results.DeckResults) -> list[str]:
    """How often your hand runs out, turn by turn, with your draw and none."""
    if not details["draw"]:
        return []
    turns = sim_rows.TURN_LABELS
    with_draw = details["with_draw"]["empty_by_turn"]
    no_draw = details["no_draw"]["empty_by_turn"]
    return [
        *_pricey_draw(found.entries),
        charts.lines(
            "Chance your hand is empty, with and without your card draw",
            turns,
            [
                (f"With your {details['draw']} draw", with_draw),
                ("With none", no_draw),
            ],
            charts.PERCENT,
            y_label="% of games, empty hand",
            caption="Turn",
            top=max(*with_draw, *no_draw, 0.1),
        ),
        charts.number_table(
            sim_tables.Table(
                ["Turn", "Empty hand: with your draw", "with none"],
                [
                    [turn, f"{drawing:.0%}", f"{none:.0%}"]
                    for turn, drawing, none in zip(
                        turns, with_draw, no_draw, strict=True
                    )
                ],
            )
        ),
    ]


def _pricey_draw(entries: list[classify.Entry]) -> list[str]:
    """Returns the note that some card draw costs more than the sims charge."""
    pricey = [
        cardtext.called(entry)
        for entry in entries
        if entry.get("kind") in cardsort.DRAW and entry.get("too_cheap")
    ]
    if not pricey:
        return []
    one = len(pricey) == 1
    return [
        f'<p class="note">{html.escape("; ".join(pricey))} '
        f"{'costs' if one else 'cost'} more than the sims charge for card "
        f"draw, or {'needs' if one else 'need'} something first, so your real "
        "games draw a little less than this (see "
        '<a href="#checks">Card checks</a>).</p>'
    ]


QUESTION = question.Question(
    folder="card-draw",
    text="What are your draw cards worth?",
    topic="Ramp and card draw",
    shape=Details,
    percent=True,
    ask=_ask,
    tables=_tables,
    verdict=_verdict,
    about="card draw",
    heading="Ramp and card draw",
    title="Card draw",
    section=_section,
)
