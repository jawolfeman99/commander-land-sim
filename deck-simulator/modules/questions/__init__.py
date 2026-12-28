"""The questions the sims answer about a deck, each in a file of its own.

A question's file has all there is to it (modules/question.py says what), and
this package holds nothing else. QUESTIONS lists them in the order they run
and print; the report's pages follow it too, except where they name the ones
to show first.

To add one, write its file and add it to the list below: it's then played,
printed, saved, and put on the sims page (and in the report, if it has a
heading) without another change. "python tests/check.py rows" checks it.

Typical use:

    for folder, asked in questions.QUESTIONS.items():
        details = asked.details_in(rows)
"""

from collections.abc import Iterable
from typing import Any

from modules import question
from modules.questions import (
    best_change,
    bonus_01,
    bonus_04,
    card_draw,
    colors,
    curve,
    curve_shape,
    five_lands,
    land_sweep,
    landsim,
    missing_color,
    plan,
    ramp,
    slow_hand,
    solring,
    tapped,
    trade_offs,
    two_land_hand,
    your_deck,
)

# Every question by its folder, in the report's order: your deck as it is,
# then each video's question in the order the videos came out.
QUESTIONS: dict[str, question.Question[Any]] = {
    asked.folder: asked
    for asked in (
        your_deck.QUESTION,
        land_sweep.QUESTION,
        best_change.QUESTION,
        plan.QUESTION,
        trade_offs.QUESTION,
        curve_shape.QUESTION,
        landsim.QUESTION,
        two_land_hand.QUESTION,
        ramp.QUESTION,
        card_draw.QUESTION,
        curve.QUESTION,
        slow_hand.QUESTION,
        solring.QUESTION,
        tapped.QUESTION,
        five_lands.QUESTION,
        bonus_01.QUESTION,
        bonus_04.QUESTION,
        missing_color.QUESTION,
        colors.QUESTION,
    )
}


def in_order(
    first: Iterable[str], chosen: Iterable[question.Question[Any]]
) -> list[question.Question[Any]]:
    """Puts questions in a page's own order, with any it doesn't name after.

    So a new question shows up on a page without the page knowing about it.

    Args:
        first: The folders the page names, in its order.
        chosen: The questions to put in order.
    """
    left = {asked.folder: asked for asked in chosen}
    named = [left.pop(folder) for folder in first if folder in left]
    return [*named, *left.values()]
