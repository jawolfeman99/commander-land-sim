"""bonus-01: when does your commander come down, colors counted?

The turn-3 commander video's question: the turn your commander is cast, with
the colored mana its cost asks for. The video's sim counts every land as
making every color, so your deck plays with its real lands' colors, as it does
in the colors question (see deck_colors.play). For two commanders it's the
turn both are out, cast one at a time. The value is the average turn.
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
from modules.questions import plan, your_deck

# On time: cast by the turn its cost says in at least this share of games.
ON_CURVE = 0.6
# A commander costing more than the sim tracks is late when its average turn
# is this much past its cost.
LATE_TURNS = 0.5


class _KeptLater(TypedDict, total=False):
    """What results saved before it was kept don't have.

    Attributes:
        costs: What each of your commanders costs, cheapest first.
        tapped: How many of your lands enter tapped, which this plays as
            untapped.
    """

    costs: list[int]
    tapped: int


class Details(_KeptLater):
    """When your commander comes down.

    Attributes:
        commander: Its mana value (the costlier one's, for two).
        turn: The average turn.
        perfect_turn: The same if every land made every color.
        by_turn: {turn: the chance it's out by then}.
        colors: Your deck's colors, such as "GU", or "" for none to wait for.
    """

    colors: str
    commander: int
    turn: float
    perfect_turn: float
    by_turn: dict[int, float]


def _due(costs: list[int]) -> int:
    """Returns the turn your commanders can be out on, with a land each turn.

    That's the turn its cost says, for one. Two are cast one at a time, so two
    that cost 4 are both out on turn 5.
    """
    *cheaper, costliest = costs
    return max([costliest, *(cost + 1 for cost in cheaper)])


def _ask(run: sim_run.SimRun) -> question.Answer[Details]:
    """Plays your deck until your commander is out."""
    deck = run.deck
    result = deck_colors.play(run)
    perfect = deck_colors.play(run, perfect=True)
    by_turn = "  ".join(
        f"by T{turn}: {result[f'cmdr_by_t{turn}']:.0%}" for turn in (3, 4, 5, 6)
    )
    return question.Answer(
        f"{by_turn}; average turn {result['cmdr_turn']:.2f}",
        value=result["cmdr_turn"],
        value_label="average turn your commander comes down",
        details=Details(
            colors=deck.get("colors", ""),
            commander=deck["commander"],
            costs=sorted(deck.get("commander_costs") or [deck["commander"]]),
            tapped=deck["tapped"],
            turn=result["cmdr_turn"],
            perfect_turn=perfect["cmdr_turn"],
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

    That's by the turn it can be (see _due), and about when it does in the
    benchmark deck. If it would be sooner with perfect lands, the colors are
    what your commander waits for.
    """
    del margin
    costs = details.get("costs") or [details["commander"]]
    due, by_turn = _due(costs), details["by_turn"]
    pair = len(costs) > 1
    text = (
        f"Your commanders, which cost {' and '.join(map(str, costs))}, are "
        "both out"
        if pair
        else f"Your {costs[0]}-mana commander comes down"
    ) + f" on turn {details['turn']:.1f} on average"
    if details["colors"]:
        text = (
            f"Counting the colors your lands make, {text[0].lower()}{text[1:]}"
        )
    # The sim tracks a few turns (3 to 6); a cheaper commander is judged by
    # the first of them, a pricier one by its average turn.
    turn = min((turn for turn in by_turn if turn >= due), default=None)
    if turn is None:
        late = details["turn"] > due + LATE_TURNS
        text += f", later than turn {due}." if late else "."
    else:
        late = by_turn[turn] < ON_CURVE
        text += f", and by turn {turn} in {by_turn[turn]:.0%} of games."
    timing = your_deck.vital_signs(rows).get("cmdr_turn")
    it = "them" if pair else "it"
    fix = f" More cheap ramp gets {it} out sooner."
    if details["turn"] - details["perfect_turn"] >= advice.SMALL_TURNS:
        fix = (
            f" Lands that make more of your colors get {it} out sooner, and "
            "so does cheap ramp."
        )
    # Mana left unused asks for less ramp, which a late commander can use.
    fix += plan.cuts_ramp(rows) or plan.other_way(
        rows,
        {"ramp": 1},
        f"when your commander{'s' if pair else ''} can come down",
    )
    if late:
        return advice.finding(
            advice.LOOK,
            "Your commanders are often out late"
            if pair
            else "Your commander often comes down late",
            text + fix,
        )
    if timing and timing.off:
        turns = timing.yours.value - timing.benchmark
        return advice.finding(
            advice.LOOK,
            "Your commanders are out later than in the benchmark deck"
            if pair
            else "Your commander comes down later than in the benchmark deck",
            f"{text} With colors left out of both, the benchmark deck gets "
            f"{it} out {turns:.1f} turns sooner." + fix,
        )
    return advice.finding(
        advice.GOOD,
        "Your commanders are usually out on time"
        if pair
        else "Your commander usually comes down on time",
        text,
    )


def comes_late(rows: sim_rows.Rows) -> bool:
    """Says whether your commander is late, so that cheap ramp would help."""
    verdict = QUESTION.verdict_in(rows)
    return bool(verdict and verdict["status"] == advice.LOOK)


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


def _what_counts(details: Details, rows: sim_rows.Rows) -> str:
    """Says what this turn counts, and why the health check's is another.

    This one counts your lands' colors but not that some enter tapped; the
    health check's is the other way around. Either can be the later one.
    """
    timing = your_deck.vital_signs(rows).get("cmdr_turn")
    if "tapped" not in details:
        # Saved before it was kept, so the reason would be a guess.
        return ""
    tapped = details["tapped"]
    enter = wording.verb(tapped, "enter")
    # The two turns only need explaining if they're different ones.
    same = timing and timing.yours.text == f"turn {details['turn']:.1f}"
    if not timing or same or not details["colors"]:
        return (
            f"This plays your {wording.plural(tapped, 'land')} that {enter} "
            "tapped as untapped, since what that costs is measured on its own."
            if tapped
            else ""
        )
    if not tapped:
        return (
            "This counts the colors your lands really make. The health check "
            "leaves them out, for your deck and the benchmark deck alike, so "
            f"it says {timing.yours.text}."
        )
    return (
        "This counts the colors your lands really make, but plays the "
        f"{tapped} that {enter} tapped as untapped. The health check does the "
        "opposite: it counts tapped lands and leaves colors out, for your "
        f"deck and the benchmark deck alike, so it says {timing.yours.text}."
    )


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
    counts=_what_counts,
)
