"""curve: would one land more or less suit your curve?

The mana curve video's question, with your deck's own spells. A land cut
becomes a 3-drop; a land added replaces your priciest spell. The value is the
mana one land fewer spends by turn 8, next to your count. land-sweep asks the
same more widely, so the report's own page shows that one; these numbers are
on the sims page.
"""

from typing import TypedDict

from modules import question, sim_rows, sim_run, sim_tables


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
    sim = run.load("curve", "curve")
    by_land_count = {}
    for land_count in (deck["lands"] - 1, deck["lands"], deck["lands"] + 1):
        curve = dict(deck["curve"]) or {3: 1}
        if land_count < deck["lands"]:
            # The cut land becomes a 3-drop.
            curve[3] = curve.get(3, 0) + 1
        elif land_count > deck["lands"]:
            # The new land replaces your priciest spell.
            priciest = max(cost for cost, count in curve.items() if count)
            curve[priciest] -= 1
        by_land_count[land_count] = sim.deck_test(
            lands=land_count,
            ramp=run.ramp_counts(sim),
            draw=run.draw_counts(sim),
            commander=deck["commander"],
            games=run.games,
            curve=curve,
            random_search=True,
            cmdr_ability=run.cmdr_ability,
        )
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
        details=Details(
            lands=deck["lands"],
            by_lands={
                land_count: sim_rows.game_stats(result)
                for land_count, result in by_land_count.items()
            },
        ),
        question=f"Your curve (average {deck['avg']:.2f}): one land more or "
        "less?",
    )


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
)
