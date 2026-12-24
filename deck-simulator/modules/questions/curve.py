"""curve: would one land more or less suit your curve?

The mana curve video's question, with your deck's own spells. The value is the
mana one land fewer spends by turn 8, next to your count. land-sweep asks the
same more widely, and plays the decks for both, so the report's own page shows
that one; these numbers are on the sims page.
"""

from typing import TypedDict

from modules import (
    card_changes,
    classify,
    question,
    sim_rows,
    sim_run,
    sim_tables,
)
from modules.questions import land_sweep


class Details(TypedDict):
    """Your land count next to one fewer and one more.

    Attributes:
        lands: How many your deck has.
        by_lands: {land count: how it plays}.
    """

    lands: int
    by_lands: dict[int, sim_rows.GameStats]


def _ask(run: sim_run.SimRun) -> question.Answer[Details]:
    """Plays your deck with one land fewer, its own and one more."""
    deck = run.deck
    by_land_count = land_sweep.by_lands(run, range(-1, 2))
    cost = card_changes.common_costs(deck["curve"])[0]
    return question.Answer(
        "  ".join(
            f"{land_count} lands: spent T1-8 "
            f"{by_land_count[land_count]['spent_t1_t8']:.1f}, missed drops "
            f"T1-6 {by_land_count[land_count]['missed_t1_t6']:.2f};"
            for land_count in sorted(by_land_count)
        ),
        value=by_land_count[deck["lands"] - 1]["spent_t1_t8"]
        - by_land_count[deck["lands"]]["spent_t1_t8"],
        value_label="mana spent T1-8, one land fewer minus your count",
        details=Details(lands=deck["lands"], by_lands=by_land_count),
        question=f"Your curve (average {deck['avg']:.2f}): one land more or "
        f"less (swapped for {card_changes.spells_of(cost)[1]})?",
    )


def _needs(deck: classify.Profile) -> str:
    """Says why it can't be asked: it swaps a land and a spell."""
    if card_changes.plain_lands(deck) > 0:
        return land_sweep.needs_spells(deck)
    return "your deck has no plain land to swap for a spell"


def _tables(details: Details) -> list[sim_tables.Table]:
    """One land more or fewer."""
    return [sim_tables.by_lands(details["by_lands"], details["lands"])]


QUESTION = question.Question(
    folder="curve",
    text="Your curve: one land more or less?",
    topic="Lands and colors",
    shape=Details,
    ask=_ask,
    tables=_tables,
    needs=_needs,
)
