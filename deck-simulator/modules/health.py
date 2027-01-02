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
needs work past that. A number past a limit by no more than luck can move it
keeps the better color: other shuffles could have put it on either side. The
plan (questions/plan.py) tries changes to the deck and keeps the one that
closes the most of its shortfall (shortfall()).

The margins are a judgment, not a rule of the game, so a sign a little past
healthy can be a fair trade: questions/trade_offs.py plays a few, and says
what each one gains and gives up.

Typical use:

    for seen in health.compare([yours, changed], benchmark):
        for reading in seen.readings:
            print(seen.sign.name, reading.text, reading.label.color)
"""

import dataclasses
import itertools
from collections.abc import Collection, Mapping, Sequence
from typing import Literal, NamedTuple

from modules import batch_math, sim_cards, sim_rows

# A vital sign's status.
HEALTHY, WATCH, WORK = "healthy", "watch", "work"
# The status of unused mana in a deck whose commander has an ability to spend
# it on: it's there on purpose, so it isn't judged.
ON_PURPOSE = "on purpose"


class Label(NamedTuple):
    """How the pages show a status.

    Attributes:
        icon: Shown beside its number.
        word: What it's called.
        color: The color it's drawn in, for sentences.
    """

    icon: str
    word: str
    color: str


LABELS = {
    HEALTHY: Label("\u2713", "Healthy", "green"),
    WATCH: Label("!", "Worth a look", "yellow"),
    WORK: Label("\u2715", "Needs work", "red"),
    ON_PURPOSE: Label("\u2022", "On purpose", "blue"),
}
# The turn by which you'd want the mana for your commander's ability, and the
# least change in that chance worth naming.
SPARE_TURN = 8
SPARE_NOTICE = 0.03


# The numbers a vital sign can be.
SignKey = Literal[
    "idle_t2_t4", "stuck_t4", "cmdr_turn", "empty_t8", "wasted_t1_t8"
]


# A part of the deck that advice adds to or cuts from: spells of one cost by
# that cost, and those from card_changes.PRICEY up as "big".
Part = Literal["lands", "ramp", "draw", "big"] | int
# How many cards of each part a change adds, or cuts (below 0).
Moves = Mapping[Part, int]


class Remedy(NamedTuple):
    """Something that usually helps a vital sign that's off.

    Attributes:
        words: What to do: "more card draw".
        against: The signs that ask for the opposite when they're off, so it
            isn't said then: no "fewer lands" to a deck stuck on two.
        parts: The parts of the deck it changes, or none if swapping a card
            for its like is enough.
        more: Whether it adds to them.
    """

    words: str
    against: tuple[SignKey, ...] = ()
    parts: tuple[Part, ...] = ()
    more: bool = True

    def undone_by(self, moves: Moves) -> bool:
        """Says whether a change does the opposite of this."""
        change = sum(moves.get(part, 0) for part in self.parts)
        return change < 0 if self.more else change > 0

    def possible(self, missing: Collection[Part]) -> bool:
        """Says whether a deck can do this: it can't cut what it has none of."""
        return self.more or not set(self.parts) <= set(missing)


# What helps a sign when the plan does the opposite of all that usually does.
SEE_PLAN = "the change under What to do next, which the sims played"


def _either(remedies: Sequence[Remedy]) -> str:
    """Joins what helps: "A", "A, or B", "A, B, or C"."""
    words = [remedy.words for remedy in remedies]
    return ", ".join([*words[:-1], f"or {words[-1]}"] if words[1:] else words)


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
            that room can't be spent on its own.
        strains: The sign that gets worse when that room is spent, or None.
            If it's off already, there's no room after all.
        better: What it means for the number to go down, in a few words.
        worse: What it means for the number to go up.
        good: What a deck that's healthy here does: "has enough lands".
        bad: What one that isn't does: "gets stuck on two lands".
        remedies: What usually helps when it's off.
    """

    key: SignKey
    name: str
    measure: str
    says: str
    healthy: float
    watch: float
    notice: float
    afford: str
    strains: SignKey | None
    better: str
    worse: str
    good: str
    bad: str
    percent: bool
    unit: str
    remedies: tuple[Remedy, ...]

    @property
    def fix(self) -> str:
        """All that usually helps, whatever the deck's other signs say."""
        return _either(self.remedies)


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
        strains=None,
        better="fewer early turns with nothing cast",
        worse="more early turns with nothing cast",
        good="starts on time",
        bad="starts slowly",
        percent=True,
        unit="",
        remedies=(
            Remedy("more cheap spells (1-2 mana)", parts=(1, 2)),
            Remedy("fewer lands that enter tapped"),
        ),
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
        strains=None,
        better="you're stuck on 2 lands less often",
        worse="you're stuck on 2 lands more often",
        good="has enough lands",
        bad="gets stuck on 2 lands",
        percent=True,
        unit="",
        remedies=(
            Remedy("a land or two more", parts=("lands",)),
            Remedy("cheap ramp", against=("wasted_t1_t8",), parts=("ramp",)),
        ),
    ),
    Sign(
        key="cmdr_turn",
        name="Commander on time",
        measure="Turn your commander is cast",
        says="Your commander comes down on {}, on average.",
        healthy=0.2,
        watch=0.5,
        notice=0.1,
        # No trade changes it much.
        afford="",
        strains=None,
        better="your commander comes down sooner",
        worse="your commander comes down later",
        good="casts your commander on time",
        bad="casts your commander late",
        percent=False,
        unit="turn",
        remedies=(
            Remedy(
                "more cheap ramp (Sol Ring, "
                f"{sim_cards.CARDS['rock'].cost}-mana rocks)",
                parts=("ramp",),
            ),
        ),
    ),
    Sign(
        key="empty_t8",
        name="Cards to play",
        measure="Hand empty by turn 8",
        says="Your hand is empty by turn 8 in {} of games.",
        healthy=0.05,
        watch=0.15,
        notice=0.03,
        # Not more ramp: the ramp question plays your deck with less of it,
        # and may find that you have too much.
        afford="cheaper spells or more lands",
        strains="wasted_t1_t8",
        better="your hand runs out less often",
        worse="your hand runs out more often",
        good="keeps cards in your hand",
        bad="runs out of cards",
        percent=True,
        unit="",
        remedies=(
            Remedy("more card draw", parts=("draw",)),
            Remedy(
                "a few bigger spells in place of cheap ones",
                against=("idle_t2_t4",),
                parts=("big",),
            ),
        ),
    ),
    Sign(
        key="wasted_t1_t8",
        name="Mana put to use",
        measure="Mana left unused, turns 1-8",
        says="You leave {} unused in your first 8 turns.",
        healthy=1.0,
        watch=2.5,
        notice=0.3,
        # More lands empty your hand too, so "Cards to play" says if
        # you can afford them.
        afford="",
        strains=None,
        better="less mana left unused",
        worse="more mana left unused",
        good="puts its mana to use",
        bad="leaves mana unused",
        percent=False,
        unit="mana",
        remedies=(
            Remedy("more card draw", parts=("draw",)),
            Remedy(
                "a few bigger spells", against=("idle_t2_t4",), parts=("big",)
            ),
            Remedy(
                "fewer lands",
                against=("stuck_t4", "cmdr_turn"),
                parts=("lands",),
                more=False,
            ),
            Remedy(
                "less ramp",
                against=("cmdr_turn",),
                parts=("ramp",),
                more=False,
            ),
        ),
    ),
]


def sign_for(key: SignKey) -> Sign:
    """Returns the vital sign with this key."""
    return next(sign for sign in SIGNS if sign.key == key)


def shortfall(
    result: sim_rows.GameStats,
    benchmark: sim_rows.GameStats,
    before: sim_rows.GameStats | None = None,
) -> float:
    """Returns how far a deck falls short of healthy, over every sign.

    Each sign counts how far it is past its healthy margin, in units of its
    watch margin's width, so a sign that just needs work counts about 1.
    A healthy deck's shortfall is 0.

    Args:
        result: How the deck plays.
        benchmark: How the benchmark deck plays.
        before: For a changed deck, how it played before. A sign that was off
            counts until it's back within its margin. Otherwise the least
            nudge would fix one just past what luck can move: two draw engines
            took a deck short on lands from 3.9% to 3.8%.
    """
    was_off = (
        set()
        if before is None
        else {
            seen.sign.key for seen in compare([before], benchmark) if seen.off
        }
    )
    total = 0.0
    for seen in compare([result], benchmark):
        past = seen.yours.value - seen.green_to
        if seen.off or (past > 0 and seen.sign.key in was_off):
            total += past / (seen.sign.watch - seen.sign.healthy)
    return total


def _number(sign: Sign, value: float, extra: int) -> str:
    """Formats a vital sign's value without its unit: "71%" or "3.5"."""
    if sign.percent:
        # A small percentage has a decimal, since green can end at 2.7%.
        digits = (0 if value >= 0.0995 else 1) + extra
        return f"{value:.{digits}%}"
    return f"{value:.{1 + extra}f}"


def show(sign: Sign, value: float, extra: int = 0) -> str:
    """Formats a vital sign's value: "71%", "turn 3.5" or "10.8 mana".

    A number shown with its color or its limits comes from compare instead,
    which knows how many decimals it needs.

    Args:
        sign: The vital sign.
        value: Its value.
        extra: How many more decimals than usual to show.
    """
    number = _number(sign, value, extra)
    if sign.unit == "turn":
        return f"turn {number}"
    return f"{number} {sign.unit}".rstrip()


@dataclasses.dataclass(frozen=True)
class Reading:
    """One deck's number for a vital sign, ready to show.

    Attributes:
        value: The number itself.
        text: The number as the page writes it, such as "turn 4.8".
        number: The same without its unit, for a table that names it: "4.8".
        status: HEALTHY, WATCH or WORK.
        close: Whether it's past that status's limit, but by no more than
            luck can move it.
    """

    value: float
    text: str
    number: str
    status: str
    close: bool

    @property
    def label(self) -> Label:
        """The status's icon, word and color."""
        return LABELS[self.status]

    @property
    def luck(self) -> str:
        """Says why a number past its color's limit keeps it, or ""."""
        if not self.close:
            return ""
        color = self.label.color
        return (
            f"past {color}'s limit, but by no more than luck can move it, so "
            f"it counts as {color}"
        )


@dataclasses.dataclass(frozen=True)
class Comparison:
    """A vital sign of decks shown together, next to the benchmark deck's.

    Attributes:
        sign: The vital sign.
        readings: Each deck's number, in the order they were given.
        benchmark: The benchmark deck's number.
        green_to: The highest number that's still healthy.
        red_past: The highest number that only needs a look.
        extra: How many more decimals than usual its numbers have.
        remedies: What usually helps, if it's off: none that would make
            worse another sign that's off too, or that the plan undoes.
    """

    sign: Sign
    readings: tuple[Reading, ...]
    benchmark: float
    green_to: float
    red_past: float
    extra: int
    remedies: tuple[Remedy, ...] = ()

    @property
    def fix(self) -> str:
        """What usually helps, in words, or "" if it's healthy."""
        if not self.off:
            return ""
        return _either(self.remedies) or SEE_PLAN

    @property
    def yours(self) -> Reading:
        """The first deck's number: your deck, as it is now."""
        return self.readings[0]

    @property
    def off(self) -> bool:
        """Whether your deck isn't healthy here."""
        return self.yours.status in (WATCH, WORK)

    @property
    def healthy(self) -> bool:
        """Whether your deck is healthy here (not just off on purpose)."""
        return self.yours.status == HEALTHY

    def show(self, value: float) -> str:
        """Formats another number to go beside these, such as a limit."""
        return show(self.sign, value, self.extra)

    def told_apart(self) -> list[str]:
        """Writes every deck's number with the decimals that tell them apart.

        For words about two numbers of different colors: "11% to 11%, yellow
        to red" is 10.8% to 11.4%. Tables keep the usual decimals, so the same
        number reads the same in all of them.
        """
        values = [reading.value for reading in self.readings]
        apart = _extra_decimals(self.sign, list(itertools.pairwise(values)))
        extra = max(self.extra, apart)
        return [show(self.sign, value, extra) for value in values]

    def says(self, pair: bool = False) -> str:
        """Says your deck's number as a sentence.

        Args:
            pair: Whether the deck has two commanders; their turn is then the
                turn both are out.
        """
        sentence = self.sign.says
        if pair and self.sign.key == "cmdr_turn":
            sentence = "Both your commanders are out by {}, on average."
        return sentence.format(self.yours.text)


def compare(
    decks: Sequence[sim_rows.GameStats],
    benchmark: sim_rows.GameStats,
    planned: Moves | None = None,
    missing: Collection[Part] = (),
) -> list[Comparison]:
    """Judges every vital sign of some decks against the benchmark deck's.

    This is the only place that gives a number its color, and it writes the
    number too, so the two always agree on the page.

    Args:
        decks: How each deck plays, yours first.
        benchmark: How the benchmark deck plays.
        planned: What the plan changes, so no sign asks for the opposite.
        missing: The parts your deck has none of, so no sign asks for less.
    """
    signs = [_compare(sign, decks, benchmark) for sign in SIGNS]
    off = {seen.sign.key for seen in signs if seen.off}
    return [
        dataclasses.replace(
            seen,
            remedies=tuple(
                remedy
                for remedy in seen.sign.remedies
                if off.isdisjoint(remedy.against)
                and not remedy.undone_by(planned or {})
                and remedy.possible(missing)
            ),
        )
        if seen.off
        else seen
        for seen in signs
    ]


def _compare(
    sign: Sign,
    decks: Sequence[sim_rows.GameStats],
    benchmark: sim_rows.GameStats,
) -> Comparison:
    """Judges one vital sign of some decks (see compare)."""
    typical = benchmark[sign.key]
    on_purpose = sign.key == "wasted_t1_t8" and "spare" in benchmark
    limits = (typical + sign.healthy, typical + sign.watch)
    # Each deck's number, and how many of the limits it's clearly past.
    judged = []
    for deck in decks:
        value, luck = deck[sign.key], _luck(sign, deck, benchmark)
        judged.append((value, sum(value - luck > limit for limit in limits)))
    extra = _extra_decimals(
        sign,
        [(value, limit) for value, past in judged for limit in limits[:past]],
    )
    return Comparison(
        sign=sign,
        readings=tuple(
            Reading(
                value,
                text=show(sign, value, extra),
                number=_number(sign, value, extra),
                status=ON_PURPOSE
                if on_purpose
                else (HEALTHY, WATCH, WORK)[past],
                close=not on_purpose
                and any(value > limit for limit in limits[past:]),
            )
            for value, past in judged
        ),
        benchmark=typical,
        green_to=limits[0],
        red_past=limits[1],
        extra=extra,
    )


def spare_chance(played: sim_rows.GameStats, turn: int = SPARE_TURN) -> float:
    """Returns how often you've had the mana for your commander's ability.

    Args:
        played: How the deck plays. Only for one that counts it ("spare").
        turn: By which turn.
    """
    return played["spare"]["by_turn"][turn - 1]


def spare_measure(played: sim_rows.GameStats) -> str:
    """Names what spare_chance counts: "7 mana to spare on some turn ..."."""
    return (
        f"{played['spare']['mana']} mana to spare on some turn by turn "
        f"{SPARE_TURN}"
    )


def spare_change(
    before: sim_rows.GameStats, after: sim_rows.GameStats
) -> tuple[float, str]:
    """Says how a change moves the mana for your commander's ability.

    Returns:
        How much more often you have it, and the words: "7 mana to spare on
        some turn by turn 8 (34% to 27%)". (0.0, "") if it wasn't counted, or
        hardly changes.
    """
    if "spare" not in before or "spare" not in after:
        return 0.0, ""
    was, now = spare_chance(before), spare_chance(after)
    if abs(now - was) < SPARE_NOTICE:
        return 0.0, ""
    return now - was, f"{spare_measure(before)} ({was:.0%} to {now:.0%})"


def _luck(
    sign: Sign, deck: sim_rows.GameStats, benchmark: sim_rows.GameStats
) -> float:
    """Returns how far luck can move a deck's gap to the benchmark deck.

    It's the gap's 95% margin of error, from how much it differs between the
    batches; both decks play the same shuffles in each. 0 for a single run,
    which can't tell.
    """
    yours, typical = (
        played.get("by_batch", {}).get(sign.key, [])
        for played in (deck, benchmark)
    )
    gaps = [mine - theirs for mine, theirs in zip(yours, typical, strict=True)]
    return batch_math.margin(gaps) or 0.0


# The most decimals added to tell a value from the limit it's past.
MOST_EXTRA = 2


def _extra_decimals(sign: Sign, past: Sequence[tuple[float, float]]) -> int:
    """Counts the decimals to add so rounding doesn't hide a color's reason.

    A commander on turn 4.83 is yellow when green goes up to turn 4.78, but
    with one decimal both say "turn 4.8".

    Args:
        sign: The vital sign.
        past: Each value with a limit it's past.

    Returns:
        How many tell every value from the limits it's past: 0 for most, and
        no more than MOST_EXTRA.
    """
    for extra in range(MOST_EXTRA):
        if all(
            show(sign, value, extra) != show(sign, limit, extra)
            for value, limit in past
        ):
            return extra
    return MOST_EXTRA
