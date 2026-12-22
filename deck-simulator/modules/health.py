"""The deck's vital signs: does it set up smoothly?

A goldfish game can't say whether a deck wins, but it can say whether it
sets up smoothly. Five vital signs measure that, each one a thing that goes
wrong in real games: nothing to cast early, too few lands, a late
commander, an empty hand, and mana with nothing to spend it on. Each is
judged against the benchmark deck (the videos' typical deck: 36 lands, 8
ramp, 10 card draw) with your commander, played on the same shuffles, since
what's normal depends on the commander: one that draws a card each turn
keeps any deck's hand fuller.

A vital sign is healthy when it's no worse than the benchmark deck's by
more than its HEALTHY margin, needs a look up to its WATCH margin, and
needs work past that. The plan (questions/plan.py) tries changes to the deck
and keeps the one that closes the most of its shortfall (shortfall()).

The margins are a judgment, not a rule of the game, so a sign a little past
healthy can be a fair trade: questions/trade_offs.py plays a few, and says
what each one gains and gives up.

Typical use:

    status = health.status(sign, yours[sign.key], benchmark[sign.key])
    words = health.show(sign, yours[sign.key])
"""

import dataclasses
from typing import Literal

from modules import sim_rows

# A vital sign's status, each shown with its icon and word.
HEALTHY, WATCH, WORK = "healthy", "watch", "work"
STATUS_LABELS = {
    HEALTHY: ("\u2713", "Healthy"),
    WATCH: ("!", "Worth a look"),
    WORK: ("\u2715", "Needs work"),
}


# The numbers a vital sign can be.
SignKey = Literal[
    "idle_t2_t4", "stuck_t4", "cmdr_turn", "empty_t8", "wasted_t1_t8"
]


@dataclasses.dataclass(frozen=True)
class Sign:
    """One vital sign: a number from a game summary where lower is better.

    Attributes:
        key: Which number (see sim_rows.GameStats).
        name: What it's called on the page.
        measure: What its number counts, for a table.
        says: Your deck's number as a sentence, with {} for the number.
        healthy: How much worse than the benchmark deck is still healthy.
        watch: How much worse needs a look; past this, it needs work.
        notice: The least change in it that's worth naming.
        percent: Whether it's a share of games (shown as a percentage).
        unit: What it counts, when it isn't a share of games.
        afford: What a deck with room to spare in it can afford, or "" where
            no trade changes it much.
        better: What it means for the number to go down, in a few words.
        worse: What it means for the number to go up.
        fix: What usually helps when it's off.
    """

    key: SignKey
    name: str
    measure: str
    says: str
    healthy: float
    watch: float
    notice: float
    afford: str
    better: str
    worse: str
    percent: bool
    unit: str
    fix: str


# The margins come from what the sims show moves them: going from 6 to 14
# card draw cuts the empty-hand chance by about 7 points, 32 to 40 lands
# moves stuck-on-2 by about 2 points, and turns with nothing cast move a few
# points between a cheap curve and a pricey one.
SIGNS = [
    Sign(
        key="idle_t2_t4",
        name="Fast start",
        measure="Turns 2-4 with nothing cast",
        says="You cast nothing at all (no spell, ramp, card draw or "
        "commander) in {} of your turns 2, 3 and 4.",
        healthy=0.02,
        watch=0.05,
        notice=0.01,
        afford="a few bigger spells in place of cheap ones",
        better="fewer early turns with nothing cast",
        worse="more early turns with nothing cast",
        percent=True,
        unit="",
        fix="more cheap spells (1-2 mana), or fewer lands that enter tapped",
    ),
    Sign(
        key="stuck_t4",
        name="Enough lands",
        measure="Stuck on 2 lands on turn 4",
        says="You're stuck on 2 lands on turn 4 in {} of games.",
        healthy=0.02,
        watch=0.05,
        notice=0.01,
        afford="a land or two fewer",
        better="you're stuck on 2 lands less often",
        worse="you're stuck on 2 lands more often",
        percent=True,
        unit="",
        fix="a land or two more, or cheap ramp",
    ),
    Sign(
        key="cmdr_turn",
        name="Commander on time",
        measure="Turn your commander is cast",
        says="Your commander comes down on {}, on average.",
        healthy=0.2,
        watch=0.5,
        notice=0.1,
        afford="",
        better="your commander comes down sooner",
        worse="your commander comes down later",
        percent=False,
        unit="turn",
        fix="more cheap ramp (Sol Ring, 2-mana rocks, Llanowar Elves)",
    ),
    Sign(
        key="empty_t8",
        name="Cards to play",
        measure="Hand empty by turn 8",
        says="Your hand is empty by turn 8 in {} of games.",
        healthy=0.05,
        watch=0.15,
        notice=0.03,
        afford="cheaper spells, more lands or more ramp",
        better="your hand runs out less often",
        worse="your hand runs out more often",
        percent=True,
        unit="",
        fix="more card draw, or a few bigger spells in place of cheap ones "
        "or ramp",
    ),
    Sign(
        key="wasted_t1_t8",
        name="Mana put to use",
        measure="Mana left unused, turns 1-8",
        says="You leave {} unused in your first 8 turns, with nothing to "
        "spend it on.",
        healthy=1.0,
        watch=2.5,
        notice=0.3,
        afford="more lands or ramp",
        better="less mana left unused",
        worse="more mana left unused",
        percent=False,
        unit="mana",
        fix="more card draw, a few bigger spells, or fewer lands or ramp",
    ),
]


def status(sign: Sign, yours: float, benchmark: float) -> str:
    """Says whether a vital sign is healthy, worth a look or needs work."""
    worse = yours - benchmark
    if worse <= sign.healthy:
        return HEALTHY
    return WATCH if worse <= sign.watch else WORK


def shortfall(
    result: sim_rows.GameStats, benchmark: sim_rows.GameStats
) -> float:
    """Returns how far a deck falls short of healthy, over every sign.

    Each sign counts how far it is past its healthy margin, in units of its
    watch margin's width, so a sign that just needs work counts about 1.
    A healthy deck's shortfall is 0.
    """
    total = 0.0
    for sign in SIGNS:
        worse = result[sign.key] - benchmark[sign.key] - sign.healthy
        if worse > 0:
            total += worse / (sign.watch - sign.healthy)
    return total


def show(sign: Sign, value: float) -> str:
    """Formats a vital sign's value: "71%", "turn 3.5" or "10.8 mana".

    A small percentage has a decimal, since green can end at 2.7%.
    """
    if sign.percent:
        return f"{value:.0%}" if value >= 0.0995 else f"{value:.1%}"
    if sign.unit == "turn":
        return f"turn {value:.1f}"
    return f"{value:.1f} {sign.unit}"


def statuses(
    yours: sim_rows.GameStats, benchmark: sim_rows.GameStats
) -> list[tuple[Sign, str]]:
    """Returns each vital sign with its status."""
    return [
        (sign, status(sign, yours[sign.key], benchmark[sign.key]))
        for sign in SIGNS
    ]


def measured(sign: Sign) -> str:
    """Names a vital sign with what its number counts, for a table."""
    return f"{sign.name}: {sign.measure[0].lower()}{sign.measure[1:]}"


def says(sign: Sign, value: float, pair: bool = False) -> str:
    """Says your deck's number for a vital sign as a sentence.

    Args:
        sign: The vital sign.
        value: Your deck's number.
        pair: Whether the deck has two commanders; their turn is then the
            turn both are out.
    """
    sentence = sign.says
    if pair and sign.key == "cmdr_turn":
        sentence = "Both your commanders are out by {}, on average."
    return sentence.format(show(sign, value))
