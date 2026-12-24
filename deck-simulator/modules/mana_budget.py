"""Your mana budget: what your cards cost next to the mana you've had.

Every card you draw asks for mana. Early on you have far less than your hand
asks for; later your mana catches up, and then your hand runs out. How much of
that cost you can pay by turn 8 tells a fast deck (cheap cards, plenty of
mana, runs out of cards) from a big one (more cards than it can cast, runs out
of mana). Neither is better: it's a style, so nothing here is green or red.

The curve engine adds it up (deck_test's mana_budget=True). A mana rock's cost
is in what your cards need, and the mana it makes is in what you've had.

Typical use:

    lean = mana_budget.lean(yours, benchmark)
    words = mana_budget.LEAN_WORDS[lean]
"""

import dataclasses
from typing import Literal

from modules import (
    classify,
    health,
    sim_rows,
    sim_tables,
    whole_deck,
    wording,
)

# The turn the budget is judged on, as the vital signs are.
TURN = 8
Lean = Literal["fast", "bit fast", "even", "bit big", "big"]
# A deck within EVEN of the benchmark deck's share is like it; past CLEAR it
# clearly leans one way. Swapping four cards moves the share 2 to 11 points.
EVEN = 0.05
CLEAR = 0.15
# The scale's usual ends: real decks fall between 70% and 140%.
SPAN = (0.6, 1.4)
FASTER: tuple[Lean, ...] = ("fast", "bit fast")
LEAN_WORDS: dict[Lean, str] = {
    "fast": "Your deck is fast",
    "bit fast": "Your deck is a little on the fast side",
    "even": "Your deck sits in the middle",
    "bit big": "Your deck is a little on the big side",
    "big": "Your deck is big",
}


def covered(stats: sim_rows.GameStats, turn: int = TURN) -> float:
    """Returns how much of your cards' cost your mana has covered by a turn.

    It's a share: 0.87 when they cost 41 mana in all and you've had 36. It
    passes 1.0 once you've had more mana than your cards could use.
    """
    need = stats["need_by_turn"][turn - 1]
    return stats["had_by_turn"][turn - 1] / need if need else 1.0


def lean(yours: sim_rows.GameStats, benchmark: sim_rows.GameStats) -> Lean:
    """Says whether your deck is faster or bigger than the benchmark deck."""
    gap = covered(yours) - covered(benchmark)
    if abs(gap) < EVEN:
        return "even"
    if gap > 0:
        return "fast" if gap >= CLEAR else "bit fast"
    return "big" if gap <= -CLEAR else "bit big"


def caught_up(stats: sim_rows.GameStats) -> int | None:
    """Returns the first turn your mana has paid for every card, if any."""
    for turn in range(1, sim_rows.TURNS + 1):
        if covered(stats, turn) >= 1.0:
            return turn
    return None


def runs_out_more(
    yours: sim_rows.GameStats, benchmark: sim_rows.GameStats
) -> bool:
    """Tells whether your hand runs out more often than the benchmark deck's."""
    empty = health.sign_for("empty_t8")
    return yours["empty_t8"] - benchmark["empty_t8"] >= empty.notice


def hand_words(yours: sim_rows.GameStats, benchmark: sim_rows.GameStats) -> str:
    """Says how often your hand runs out, and whether the budget is why."""
    empty = health.sign_for("empty_t8")
    mine, theirs = yours["empty_t8"], benchmark["empty_t8"]
    often = (
        f"empty by turn {TURN} in {health.show(empty, mine)} of games (the "
        f"benchmark deck's: {health.show(empty, theirs)})"
    )
    gap = covered(yours) - covered(benchmark)
    if gap >= EVEN and runs_out_more(yours, benchmark):
        return f"That's why your hand runs out more often: it's {often}."
    if gap <= -EVEN and runs_out_more(benchmark, yours):
        return f"That's why your hand runs out less often: it's {often}."
    return f"Your hand is {often}."


@dataclasses.dataclass(frozen=True)
class _Cause:
    """One way a deck differs from the benchmark deck, that moves its budget.

    Attributes:
        fast: Whether more of it makes a deck faster.
        gap: How much more of it your deck has.
        notice: The least gap worth naming.
        more: What having more of it is called.
        less: What having less of it is called.
        numbers: Your deck's number and the benchmark's.
    """

    fast: bool
    gap: float
    notice: float
    more: str
    less: str
    numbers: str


def causes(
    profile: classify.Profile, benchmark: whole_deck.TypicalDeck, leans: Lean
) -> list[str]:
    """Says what makes a deck faster, or bigger, than the benchmark deck.

    Args:
        profile: The deck's counts.
        benchmark: The benchmark deck's.
        leans: Which way it leans: only what pushes it that way counts.

    Returns:
        Such as ["cheaper spells (2.8 mana on average, to 3.2)"]. Nothing for
        a deck that's like the benchmark deck.
    """
    if leans == "even":
        return []
    faster = leans in FASTER
    draw = profile["draw"] + len(profile.get("partners", []))
    found = [
        _Cause(
            False,
            profile["avg"] - benchmark["avg"],
            0.15,
            "pricier spells",
            "cheaper spells",
            f"{profile['avg']:.1f} mana on average, to {benchmark['avg']:.1f}",
        ),
        _Cause(
            True,
            profile["lands"] - benchmark["lands"],
            2,
            "more lands",
            "fewer lands",
            f"{profile['lands']} to {benchmark['lands']}",
        ),
        _Cause(
            True,
            profile["ramp"] - benchmark["ramp"],
            2,
            "more ramp",
            "less ramp",
            f"{wording.plural(profile['ramp'], 'card')} to {benchmark['ramp']}",
        ),
        # Every card you draw is one more to pay for.
        _Cause(
            False,
            draw - benchmark["draw"],
            2,
            "more card draw",
            "less card draw",
            f"{wording.plural(draw, 'card')} to {benchmark['draw']}",
        ),
    ]
    return [
        f"{cause.more if cause.gap > 0 else cause.less} ({cause.numbers})"
        for cause in found
        if abs(cause.gap) >= cause.notice
        and (cause.gap > 0) == (cause.fast == faster)
    ]


def spending(stats: sim_rows.GameStats) -> tuple[int, int, int]:
    """Splits the mana you've had by turn 8, in whole mana.

    Returns:
        (spent on spells and your commander, on ramp and card draw, unused).
        They add up to all of it, rounded: the middle one takes up the slack.
    """
    had = round(stats["had_by_turn"][TURN - 1])
    spells = round(stats["spent_t1_t8"])
    unused = min(round(stats["wasted_t1_t8"]), had - spells)
    return spells, had - spells - unused, unused


def table(
    yours: sim_rows.GameStats, benchmark: sim_rows.GameStats
) -> sim_tables.Table:
    """Lays out the budget turn by turn."""
    head = [
        "Turn",
        "Your cards need",
        "You've had",
        "Covered",
        "Benchmark covered",
    ]
    rows = [
        [
            str(turn),
            f"{yours['need_by_turn'][turn - 1]:.0f} mana",
            f"{yours['had_by_turn'][turn - 1]:.0f} mana",
            f"{covered(yours, turn):.0%}",
            f"{covered(benchmark, turn):.0%}",
        ]
        for turn in range(1, sim_rows.TURNS + 1)
    ]
    return sim_tables.Table(head, rows)
