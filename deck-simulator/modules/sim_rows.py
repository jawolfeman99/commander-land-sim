"""The shape of what the sims hand the report: one row per question.

Each sim adds one row (sim_run.SimRun.add_row): the question, the answer in
words, the number it turns on, and "details", the numbers behind it that
report.html's charts and verdicts read. Every sim has its own details, and
each one's shape is written down here, so mypy catches a misspelled key or a
number that was never saved before anyone runs the code.

A sim that was skipped or couldn't run has a row with no details, so readers
ask for them with get():

    details = sim_rows.details_of(rows)
    ramp = details.get("ramp")
    if ramp:
        ramp["yours"]["spent_t1_t8"]

Adding a sim: write its details class and add it to Details and AllDetails.
"python tests/check.py rows" checks that every sim fills in what its class
promises.
"""

from collections.abc import Mapping
from typing import Any, Literal, TypedDict, cast

# One number per game that a game summary (curve.Tally.result) holds and the
# report reads.
StatKey = Literal[
    "cmdr_turn",
    "idle_t2_t4",
    "no_spell_t1_t4",
    "stuck_t4",
    "missed_t1_t6",
    "spent_t1_t6",
    "spent_t1_t8",
    "spent_t1_t10",
    "spent_t1_t12",
    "wasted_t1_t8",
    "empty_t8",
    "mulls",
]
STAT_KEYS: tuple[StatKey, ...] = (
    "cmdr_turn",
    "idle_t2_t4",
    "no_spell_t1_t4",
    "stuck_t4",
    "missed_t1_t6",
    "spent_t1_t6",
    "spent_t1_t8",
    "spent_t1_t10",
    "spent_t1_t12",
    "wasted_t1_t8",
    "empty_t8",
    "mulls",
)
# Every sim plays this many turns (the ramp video's fewer).
TURNS = 12


class GameStats(TypedDict, total=False):
    """A deck's averages over every game, as the report reads them.

    The early videos' sims count fewer things than curve.py, so a stat may be
    missing: ramp's has no empty hands, and only the whole-deck sims have
    idle_t2_t4.

    Attributes:
        cmdr_turn: The turn your commander is cast (both, for two).
        idle_t2_t4: Share of turns 2-4 in which you cast nothing at all.
        no_spell_t1_t4: Chance of casting no other spell by turn 4.
        stuck_t4: Chance of being on 2 lands on turn 4.
        missed_t1_t6: Land drops missed in turns 1-6.
        spent_t1_t6: Mana spent in turns 1-6; the next three, to 8, 10, 12.
        wasted_t1_t8: Mana left unused in turns 1-8.
        empty_t8: Chance your hand is empty by turn 8.
        mulls: Mulligans taken.
        spent_by_turn: Mana spent up to turn 1, 2, 3 and so on.
        empty_by_turn: Chance your hand is empty on turn 1, 2, 3 and so on.
        need_by_turn: What your commander and the cards you've drawn cost, by
            turn 1, 2, 3 and so on.
        had_by_turn: All the mana you've had by then, spent or not.
    """

    cmdr_turn: float
    idle_t2_t4: float
    no_spell_t1_t4: float
    stuck_t4: float
    missed_t1_t6: float
    spent_t1_t6: float
    spent_t1_t8: float
    spent_t1_t10: float
    spent_t1_t12: float
    wasted_t1_t8: float
    empty_t8: float
    mulls: float
    spent_by_turn: list[float]
    empty_by_turn: list[float]
    need_by_turn: list[float]
    had_by_turn: list[float]


def game_stats(result: Mapping[str, Any]) -> GameStats:
    """Reads an engine's game summary (a sim's deck_test) into GameStats."""
    stats: GameStats = {}
    for key in STAT_KEYS:
        if key in result:
            stats[key] = result[key]
    turns = range(1, TURNS + 1)
    if all(f"spent_t{turn}" in result for turn in turns):
        stats["spent_by_turn"] = [result[f"spent_t{turn}"] for turn in turns]
    if all(f"empty_t{turn}" in result for turn in turns):
        stats["empty_by_turn"] = [result[f"empty_t{turn}"] for turn in turns]
    if all(f"need_t{turn}" in result for turn in turns):
        stats["need_by_turn"] = [result[f"need_t{turn}"] for turn in turns]
        stats["had_by_turn"] = [result[f"had_t{turn}"] for turn in turns]
    return stats


class TypicalDeck(TypedDict):
    """What the videos' typical deck (the benchmark deck) is made of.

    Attributes:
        lands: How many lands.
        ramp: How many ramp cards.
        draw: How many card draw spells.
        avg: What its cards that aren't lands cost on average.
    """

    lands: int
    ramp: int
    draw: int
    avg: float


class YourDeckDetails(TypedDict):
    """your-deck: your whole deck next to the typical one."""

    yours: GameStats
    typical: GameStats
    typical_deck: TypicalDeck


class LandSweepDetails(TypedDict):
    """land-sweep: your deck by land count.

    Attributes:
        lands: How many your deck has.
        best: The count that spends the most mana by turn 8.
        cost: The mana value of the spells swapped for lands.
        by_lands: {land count: how it plays}.
    """

    lands: int
    best: int
    cost: int
    by_lands: dict[int, GameStats]


class Swap(TypedDict):
    """One card swap: what it is, and the mana it gains by turns 8 and 12."""

    swap: str
    t8: float
    t12: float


class BestChangeDetails(TypedDict):
    """best-change: every swap tried, best first.

    Attributes:
        yours: Your deck's mana spent by turn 8.
        smallest_gain: The least gain worth listing.
        swaps: The swaps.
    """

    yours: float
    smallest_gain: float
    swaps: list[Swap]


class _CutWhat(TypedDict):
    """What every cut says."""

    what: Literal["land", "tapped", "spell", "ramp"]


class Cut(_CutWhat, total=False):
    """The cards a plan takes out.

    Attributes:
        what: The kind of card.
        cost: A spell's mana value.
        kind: A ramp card's kind (curve.py's: "rock", "dork", ...).
    """

    cost: int
    kind: str


# What a plan puts in: an untapped land, a 2-mana spell, a big spell
# (plans.BIG mana), or a ramp or draw kind of curve.py.
AddKind = Literal[
    "lands", "spell", "big", "rock", "dork", "growth", "draw2", "engine"
]


class Step(TypedDict):
    """One change of a plan: count cards of cut out, as many of add in."""

    cut: Cut
    add: AddKind
    count: int


class Plan(TypedDict):
    """A plan the sims played.

    Attributes:
        steps: Its changes.
        cards: How many cards it changes.
        shortfall: How far from healthy it leaves the deck
            (health.shortfall).
        result: How the changed deck plays.
    """

    steps: list[Step]
    cards: int
    shortfall: float
    result: GameStats


class PlanDetails(TypedDict):
    """plan: the plans that bring the deck closest to healthy.

    Attributes:
        standard: How the typical deck plays.
        yours: How your deck plays.
        shortfall: How far from healthy your deck is.
        worth: How much of it a plan must close to be recommended.
        most_cards: The most cards any plan changes.
        plans: The best few, best first.
        tried: How many were played.
    """

    standard: GameStats
    yours: GameStats
    shortfall: float
    worth: float
    most_cards: int
    plans: list[Plan]
    tried: int


# The ways trade-offs changes the deck.
Way = Literal["bigger", "cheaper", "lands"]


class TradeOff(TypedDict):
    """Your deck changed one way: the swaps, and how it then plays."""

    way: Way
    steps: list[Step]
    result: GameStats


class TradeOffsDetails(TypedDict):
    """trade-offs: your deck with bigger spells, cheaper ones or more lands.

    Attributes:
        standard: How the typical deck plays.
        yours: How your deck plays.
        ways: Your deck changed each way it can be.
    """

    standard: GameStats
    yours: GameStats
    ways: list[TradeOff]


class LandsimDetails(TypedDict):
    """landsim: chances for turns 1, 2, 3 and so on.

    Attributes:
        on_curve: Your mana is at least the turn number.
        all_drops: You made every land drop so far.
    """

    on_curve: list[float]
    all_drops: list[float]


class HandDetails(TypedDict):
    """A hand sim: mana spent by turn 8 keeping the hand, or mulliganing."""

    keep: float
    mulligan: float


class StuckHandDetails(HandDetails):
    """A hand sim that also counts being on 2 lands on turn 4.

    Attributes:
        stuck_t4: The chance (keeping, after a mulligan).
    """

    stuck_t4: tuple[float, float]


class MissingColorDetails(HandDetails):
    """missing-color: a hand with all its lands in one color.

    Attributes:
        main: The color those lands make, such as "G".
        missing: Your other colors, such as "UR".
        colors_by_t4: Chance of making every color by turn 4 (keeping,
            after a mulligan).
    """

    main: str
    missing: str
    colors_by_t4: tuple[float, float]


class RampDetails(TypedDict):
    """ramp: your ramp next to half as much.

    Attributes:
        ramp: Your ramp cards.
        half: How many the other deck plays.
        yours: How your deck plays.
        with_half: How it plays with half.
    """

    ramp: int
    half: int
    yours: GameStats
    with_half: GameStats


class CardDrawDetails(TypedDict):
    """card-draw: your draw cards (how many) next to none."""

    draw: int
    with_draw: GameStats
    no_draw: GameStats


class CurveDetails(TypedDict):
    """curve: your land count next to one fewer and one more."""

    lands: int
    by_lands: dict[int, GameStats]


class TappedDetails(TypedDict):
    """tapped: your tapped lands (how many) next to all untapped."""

    tapped: int
    with_tapped: GameStats
    all_untapped: GameStats


class FixingDetails(TypedDict):
    """colors: your lands next to lands that all make every color.

    Attributes:
        colors: Your deck's colors, such as "GU".
        lands: How many lands it plays.
        every: How many of them make every one of your colors.
        lands_by_color: {color: the lands that make it}.
        cards_by_color: {color: the nonland cards that need it}.
        pair: Whether it has two commanders; the commander's turn is then
            the turn both are out.
        yours: How your deck plays.
        perfect: How it plays if every land makes every color.
        stuck_t5: Cards in hand on turn 5 that you can't make the colors
            for (your lands, perfect ones).
        colors_by_turn: {turn: the chance you can make all your colors}.
    """

    colors: str
    lands: int
    every: int
    lands_by_color: dict[str, int]
    cards_by_color: dict[str, int]
    pair: bool
    yours: GameStats
    perfect: GameStats
    stuck_t5: tuple[float, float]
    colors_by_turn: dict[int, float]


class CommanderDetails(TypedDict):
    """bonus-01: when your commander comes down, colors counted.

    Attributes:
        commander: Its mana value (the costlier one's, for two).
        turn: The average turn.
        by_turn: {turn: the chance it's out by then}.
    """

    commander: int
    turn: float
    by_turn: dict[int, float]


class ThinningDetails(TypedDict):
    """bonus-04: spells drawn by turn 8, with your fetch lands and without."""

    fetches: int
    with_fetches: float
    no_fetches: float


Details = (
    YourDeckDetails
    | LandSweepDetails
    | BestChangeDetails
    | PlanDetails
    | TradeOffsDetails
    | LandsimDetails
    | HandDetails
    | StuckHandDetails
    | MissingColorDetails
    | RampDetails
    | CardDrawDetails
    | CurveDetails
    | TappedDetails
    | FixingDetails
    | CommanderDetails
    | ThinningDetails
)
# The sims that play out one opening hand both ways.
HandFolder = Literal[
    "two-land-hand", "slow-hand", "solring", "five-lands", "missing-color"
]
# Each sim's details by its folder (written this way since "your-deck" can't
# be a Python name). A sim that didn't run isn't there.
AllDetails = TypedDict(
    "AllDetails",
    {
        "your-deck": YourDeckDetails,
        "land-sweep": LandSweepDetails,
        "best-change": BestChangeDetails,
        "plan": PlanDetails,
        "trade-offs": TradeOffsDetails,
        "landsim": LandsimDetails,
        "two-land-hand": StuckHandDetails,
        "ramp": RampDetails,
        "card-draw": CardDrawDetails,
        "curve": CurveDetails,
        "slow-hand": HandDetails,
        "solring": StuckHandDetails,
        "tapped": TappedDetails,
        "five-lands": HandDetails,
        "bonus-01": CommanderDetails,
        "bonus-04": ThinningDetails,
        "missing-color": MissingColorDetails,
        "colors": FixingDetails,
    },
    total=False,
)


class _Answer(TypedDict):
    """What every row has (see Row)."""

    folder: str
    question: str
    answer: str
    value: float | str
    value_label: str
    margin: float | str
    games: int | str
    details: Details | None


class Row(_Answer, total=False):
    """One sim's answer.

    Attributes:
        folder: The sim (run_sims.SIMS).
        question: What it asks about this deck.
        answer: The answer, in words and numbers.
        value: The one number the answer turns on, or "" with none.
        value_label: What value measures.
        margin: The value's 95% margin of error, or "" with none.
        games: Games played for it, or "" for a single run.
        details: The numbers behind the answer; None if the sim was skipped,
            couldn't run or had nothing to measure.
        error: The full error, for a sim that couldn't run. Only there if
            it left one.
    """

    error: str


# The columns a CSV of rows has: all but the details, which are for the report.
CSV_FIELDS = [
    "folder",
    "question",
    "answer",
    "value",
    "value_label",
    "margin",
    "games",
]
# The rows by folder.
Rows = dict[str, Row]


def details_of(rows: Rows) -> AllDetails:
    """Returns the details of every sim that has some, by folder."""
    # Each row holds its own folder's class: check.py rows checks it.
    return cast(
        AllDetails,
        {
            folder: row["details"]
            for folder, row in rows.items()
            if row["details"]
        },
    )
