"""bonus-01: when does your commander come down, colors counted?

The turn-3 commander video's question: the turn your commander is cast, with
the colored mana its cost asks for. For two commanders it's the turn both are
out, cast one at a time. Their abilities aren't in it. The value is the
average turn.
"""

from typing import TypedDict

from modules import (
    advice,
    charts,
    classify,
    deck_results,
    question,
    sim_rows,
    sim_run,
    sim_tables,
)
from modules.questions import your_deck

# On time: cast by the turn its cost says in at least this share of games.
ON_CURVE = 0.6
# A commander costing more than the sim tracks is late when its average turn
# is this much past its cost.
LATE_TURNS = 0.5


class Details(TypedDict):
    """When your commander comes down.

    Attributes:
        commander: Its mana value (the costlier one's, for two).
        turn: The average turn.
        by_turn: {turn: the chance it's out by then}.
    """

    commander: int
    turn: float
    by_turn: dict[int, float]


def _ask(run: sim_run.SimRun) -> question.Answer[Details]:
    """Plays your deck until your commander is out."""
    deck = run.deck
    sim = run.load("bonus-01-turn3-commander", "t3cmdr")
    settings = run.deck_settings() | {
        # Not run.ramp_counts: it lists rocks before mana creatures, and the
        # order the deck is built in decides the shuffles.
        "ramp": sim.ramp_custom(
            sol=deck["sol"],
            dorks=deck["dorks"],
            rocks=deck["rocks"],
            growth=deck["growth"],
            cult=deck["cult"],
        ),
        "draw": deck["draw"],
        "pips": deck["pips"],
        "colors": True,
        # Two commanders are cast one at a time; abilities aren't in it.
        "cmdr_ability": (
            {"partner": run.cmdr_ability["partner"]}
            if run.cmdr_ability and "partner" in run.cmdr_ability
            else None
        ),
    }
    result = sim.deck_test(**settings)
    by_turn = "  ".join(
        f"by T{turn}: {result[f'cmdr_by_t{turn}']:.0%}" for turn in (3, 4, 5, 6)
    )
    return question.Answer(
        f"{by_turn}; average turn {result['cmdr_turn']:.2f}",
        value=result["cmdr_turn"],
        value_label="average turn your commander comes down",
        details=Details(
            commander=deck["commander"],
            turn=result["cmdr_turn"],
            by_turn={turn: result[f"cmdr_by_t{turn}"] for turn in (3, 4, 5, 6)},
        ),
        question=(
            f"When are both your commanders ({classify.costs_text(deck)} "
            "mana) out (colors counted)?"
            if classify.is_pair(deck)
            else f"When does your {deck['commander']}-mana commander come "
            "down (colors counted)?"
        ),
    )


def _verdict(
    details: Details, margin: advice.Margin, rows: sim_rows.Rows
) -> advice.Finding:
    """Whether your commander comes down on time.

    That's by the turn its cost says, and about when it does in the benchmark
    deck.
    """
    del margin
    cost, by_turn = details["commander"], details["by_turn"]
    text = (
        f"Your {cost}-mana commander comes down on turn "
        f"{details['turn']:.1f} on average"
    )
    # The sim tracks a few turns (3 to 6); a cheaper commander is judged by
    # the first of them, a pricier one by its average turn.
    turn = min((turn for turn in by_turn if turn >= cost), default=None)
    if turn is None:
        late = details["turn"] > cost + LATE_TURNS
        text += f", later than turn {cost}." if late else "."
    else:
        late = by_turn[turn] < ON_CURVE
        text += f", and by turn {turn} in {by_turn[turn]:.0%} of games."
    fix = " More cheap ramp gets it out sooner."
    if late:
        return advice.finding(
            advice.LOOK, "Your commander often comes down late", text + fix
        )
    behind = your_deck.vital_signs(rows).get("cmdr_turn")
    if behind and behind.off:
        turns = behind.yours.value - behind.benchmark
        return advice.finding(
            advice.LOOK,
            "Your commander comes down later than in the benchmark deck",
            f"{text} The benchmark deck gets it out {turns:.1f} turns sooner."
            + fix,
        )
    return advice.finding(
        advice.GOOD, "Your commander usually comes down on time", text
    )


def _tables(details: Details) -> list[sim_tables.Table]:
    """The chance your commander is out, by turn."""
    return [
        sim_tables.Table(
            ["By turn", "Commander cast"],
            [
                [str(turn), f"{chance:.0%}"]
                for turn, chance in sorted(details["by_turn"].items())
            ],
        )
    ]


def _section(details: Details, found: deck_results.DeckResults) -> list[str]:
    """When your commander comes down, by turn."""
    del found
    by_turn = details["by_turn"]
    turns = sorted(by_turn)
    return [
        charts.bars(
            "Chance your commander has been cast, by turn",
            [f"by turn {turn}" for turn in turns],
            [by_turn[turn] for turn in turns],
            charts.PERCENT,
            y_label="% of games, commander out",
            caption="Counting the colored mana it needs",
        ),
    ]


QUESTION = question.Question(
    folder="bonus-01",
    text="When does your commander come down (colors counted)?",
    topic="Your commander",
    shape=Details,
    ask=_ask,
    tables=_tables,
    verdict=_verdict,
    about="commander timing",
    heading="Your commander",
    section=_section,
)
