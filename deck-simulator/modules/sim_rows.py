"""The shape of what the sims hand the report: one row per question.

A question's row holds what it asked, the answer in words, the number that
answer turns on, and "details": the numbers behind it, which the verdicts,
tables and charts read. Each question's details have a class of their own, in
the question's file (questions/), so mypy catches a misspelled key or a number
that was never saved before anyone runs the code. Its Question hands them out:

    details = ramp.QUESTION.details_in(rows)
    if details:
        details["yours"]["spent_t1_t8"]

A sim that was skipped or couldn't run has a row with no details. "python
tests/check.py rows" checks that every question fills in what its class
promises.
"""

from collections.abc import Mapping
from typing import Any, Literal, TypedDict, get_args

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
STAT_KEYS: tuple[StatKey, ...] = get_args(StatKey)
# Every sim plays this many turns (the ramp video's fewer).
TURNS = 12
# What the charts and tables call them.
TURN_LABELS = [str(turn) for turn in range(1, TURNS + 1)]


class SpareMana(TypedDict):
    """How often you can pay for your commander's own ability.

    Attributes:
        mana: What the ability costs.
        by_turn: The chance you've had a turn with that much mana left unused,
            your commander already out, by turn 1, 2, 3 and so on.
    """

    mana: int
    by_turn: list[float]


class GameStats(TypedDict, total=False):
    """A deck's averages over every game, as the report reads them.

    The early videos' sims count fewer things than curve.py, so a stat may be
    missing: ramp's has no empty hands, and only the whole-deck sims have
    idle_t2_t4.

    Attributes:
        cmdr_turn: The turn your commander is cast (both, for two).
        idle_t2_t4: Share of turns 2-4 in which you cast nothing at all.
        no_spell_t1_t4: Chance of casting nothing but ramp, card draw and
            your commander by turn 4. Saved, but not shown: idle_t2_t4 counts
            those too, so it doesn't make a deck that draws early look slow.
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
        spare: How often there's mana for your commander's ability. Only if
            it has one that uses a lot (classify's commander_sink).
        by_batch: Each batch's own average, for the numbers above that are
            one number: how much they differ shows how far luck moves it.
            Only from the whole-deck sims, and only if there were batches.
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
    spare: SpareMana
    by_batch: dict[StatKey, list[float]]


def game_stats(result: Mapping[str, Any], sink: int = 0) -> GameStats:
    """Reads an engine's game summary (a sim's deck_test) into GameStats.

    Args:
        result: The summary.
        sink: The mana your commander's ability costs, if spare mana was
            counted for it.
    """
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
    if sink:
        chances = [result[f"spare_t{turn}"] for turn in turns]
        stats["spare"] = {"mana": sink, "by_turn": chances}
    return stats


class _Answer(TypedDict):
    """What every row has (see Row)."""

    folder: str
    question: str
    answer: str
    value: float | str
    value_label: str
    margin: float | str
    games: int | str
    details: Any


class Row(_Answer, total=False):
    """One sim's answer.

    Attributes:
        folder: The question's name (question.Question.folder).
        question: What it asks about this deck.
        answer: The answer, in words and numbers.
        value: The one number the answer turns on, or "" with none.
        value_label: What value measures.
        margin: The value's 95% margin of error, or "" with none.
        games: Games played for it, or "" for a single run.
        details: The numbers behind the answer, in the question's own class
            (question.Question.shape); None if the sim was skipped, couldn't
            run or had nothing to measure.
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
