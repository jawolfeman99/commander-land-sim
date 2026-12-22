"""landsim: how often is your mana at least the turn number?

The first video's question. Its sim plays lands, draw spells and one kind of
ramp, a 2-mana rock that adds 1 mana. Sol Ring, mana creatures and land ramp
(Rampant Growth, Cultivate) all add mana that stays, so they count as rocks
here. The value is the chance of 4 or more mana on turn 4.
"""

from typing import TypedDict

from modules import charts, deck_results, question, sim_run, sim_tables


class Details(TypedDict):
    """Chances for turns 1, 2, 3 and so on.

    Attributes:
        on_curve: Your mana is at least the turn number.
        all_drops: You made every land drop so far.
    """

    on_curve: list[float]
    all_drops: list[float]


def _ask(run: sim_run.SimRun) -> question.Answer[Details]:
    """Plays your lands, with your ramp as mana rocks."""
    deck = run.deck
    sim = run.load(".", "landsim")
    result = sim.simulate(
        deck["lands"], rocks=deck["ramp"], draw=deck["draw2"], games=run.games
    )
    on_curve = "  ".join(
        f"T{turn}: {result['p_on_curve'][turn - 1]:.0%}"
        for turn in (2, 3, 4, 5, 6)
    )
    all_drops = result["p_all_land_drops"][3]
    return question.Answer(
        f"{on_curve}; every land drop through T4: {all_drops:.0%}",
        value=result["p_on_curve"][3],
        value_label="chance your mana is at least the turn number on turn 4",
        details=Details(
            on_curve=list(result["p_on_curve"]),
            all_drops=list(result["p_all_land_drops"]),
        ),
    )


def _tables(details: Details) -> list[sim_tables.Table]:
    """Chances of having mana and lands on time, by turn."""
    return [
        sim_tables.Table(
            ["Turn", "At least that much mana", "Every land drop so far"],
            [
                [str(turn), f"{mana:.0%}", f"{drops:.0%}"]
                for turn, (mana, drops) in enumerate(
                    zip(
                        details["on_curve"], details["all_drops"], strict=False
                    ),
                    start=1,
                )
            ],
        )
    ]


def _section(details: Details, found: deck_results.DeckResults) -> list[str]:
    """How often your mana keeps up, by turn."""
    del found
    on_curve = details["on_curve"]
    turns = [str(turn) for turn in range(1, len(on_curve) + 1)]
    return [
        charts.lines(
            "Chance you have at least as much mana as the turn number",
            turns,
            [("Your deck", on_curve)],
            lambda value: f"{value:.0%}",
            y_label="% of games with enough mana",
            caption="Turn",
            top=1.0,
        ),
        f'<p class="note">On turn 4 you have 4 or more mana in '
        f"{on_curve[3]:.0%} of games. This early video's sim counts all "
        "ramp as 2-mana rocks.</p>",
        charts.number_table(
            ["Turn", "Games with enough mana"],
            [
                [turn, f"{chance:.0%}"]
                for turn, chance in zip(turns, on_curve, strict=True)
            ],
        ),
    ]


QUESTION = question.Question(
    folder="landsim",
    text="How often is your mana at least the turn number?",
    topic="Lands and colors",
    shape=Details,
    ask=_ask,
    tables=_tables,
    heading="Lands",
    title="Does your mana keep up with the turn number?",
    section=_section,
)
