"""What the opening-hand questions share: keep a risky hand, or mulligan?

Each of them deals your deck a video's hand (two lands and a rock, one land
and Sol Ring), plays it out both ways and compares the mana spent by turn 8.
hand_question() makes a Question of one; the report shows them all together in
one table (section).

Every sim behind them but two-land-hand's plays the videos' typical mix of
ramp and draw, as many cards of each as your deck has
(sim_run.SimRun.mix_settings).

Typical use, in the hand's own file:

    QUESTION = hands.hand_question(
        folder="solring",
        text="One land and Sol Ring: keep?",
        hand=(1, 6),
        name=lambda details: "1 land and Sol Ring",
        shape=hands.StuckHandDetails,
        ask=_ask,
        tables=hands.stuck_tables,
    )
"""

from collections.abc import Callable, Iterable, Mapping
from typing import Any, TypedDict, TypeVar

from modules import (
    advice,
    charts,
    classify,
    page_shell,
    question,
    sim_rows,
    sim_run,
    sim_tables,
)

# Their heading, on the sims page and in the report.
HEADING = "Opening hands: keep or mulligan?"
# What each one's value measures.
VALUE_LABEL = "mana spent T1-8, keep minus mulligan"


class HandDetails(TypedDict):
    """Mana spent by turn 8 keeping the hand, or mulliganing."""

    keep: float
    mulligan: float


class StuckHandDetails(HandDetails):
    """A hand whose sim also counts being on 2 lands on turn 4.

    Attributes:
        stuck_t4: The chance (keeping, after a mulligan).
    """

    stuck_t4: tuple[float, float]


H = TypeVar("H", bound=HandDetails)


def hand_question(
    *,
    folder: str,
    text: str,
    hand: tuple[int, int],
    name: Callable[[H], str],
    shape: type[H],
    ask: Callable[[sim_run.SimRun], question.Answer[H]],
    tables: Callable[[H], list[sim_tables.Table]],
    needs: Callable[[classify.Profile], str] | None = None,
) -> question.Question[H]:
    """Makes the Question for one opening hand.

    Args:
        folder: The video's folder.
        text: What it asks.
        hand: The hand it deals: (lands, other cards).
        name: Names the hand in a few words, from its details.
        shape: The class of its details.
        ask: Plays it both ways.
        tables: Lays its details out as tables.
        needs: Says why a deck can't be dealt the hand, or "".
    """

    def verdict(
        details: H, margin: advice.Margin, rows: sim_rows.Rows
    ) -> advice.Finding:
        """Says whether to keep the hand."""
        del rows
        call = keep_or_mulligan(details, margin)
        numbers = (
            f"Keeping it, you spend {advice.mana(details['keep'])} mana by "
            f"turn 8; after a mulligan, {advice.mana(details['mulligan'])}."
        )
        if call == "Either":
            return advice.finding(
                advice.CLOSE, f"{name(details)}: keep or mulligan", numbers
            )
        return advice.finding(
            advice.GOOD if call == "Keep" else advice.TRY,
            f"{name(details)}: {call.lower()}",
            numbers,
        )

    return question.Question(
        folder=folder,
        text=text,
        topic=HEADING,
        shape=shape,
        ask=ask,
        tables=tables,
        verdict=verdict,
        hand=hand,
        hand_name=name,
        needs=needs,
    )


def keep_or_mulligan(details: HandDetails, margin: advice.Margin) -> str:
    """Returns "Keep", "Mulligan" or "Either" for a hand's answer."""
    difference = details["keep"] - details["mulligan"]
    if not advice.is_clear(difference, margin, advice.SMALL_MANA):
        return "Either"
    return "Keep" if difference > 0 else "Mulligan"


def spent_answer(
    result: Mapping[str, sim_rows.GameStats],
) -> question.Answer[HandDetails]:
    """Answers a hand question with the mana spent alone.

    Args:
        result: The sim's hand_test: {"keep": ..., "mulligan": ...}.
    """
    keep = result["keep"]["spent_t1_t8"]
    mulligan = result["mulligan"]["spent_t1_t8"]
    return question.Answer(
        f"keep: spent T1-8 {keep:.1f}; mulligan: {mulligan:.1f}",
        value=keep - mulligan,
        value_label=VALUE_LABEL,
        details=HandDetails(keep=keep, mulligan=mulligan),
    )


def hand_tables(
    details: HandDetails, *chances: tuple[str, tuple[float, float]]
) -> list[sim_tables.Table]:
    """Lays out one hand's numbers: kept, and after a mulligan.

    Args:
        details: The hand's numbers.
        *chances: What else its sim counts, each (its name, (keeping, after
            a mulligan)).
    """
    lines = [
        [
            sim_tables.STATS["spent_t1_t8"][0],
            f"{details['keep']:.1f}",
            f"{details['mulligan']:.1f}",
        ]
    ]
    for label, (keep, mulligan) in chances:
        lines.append([label, f"{keep:.0%}", f"{mulligan:.0%}"])
    return [sim_tables.Table(["", "If you keep", "If you mulligan"], lines)]


def stuck_tables(details: StuckHandDetails) -> list[sim_tables.Table]:
    """Lays out a hand whose sim also counts being stuck on 2 lands."""
    return hand_tables(
        details, (sim_tables.STATS["stuck_t4"][0], details["stuck_t4"])
    )


def section(
    asked: Iterable[question.Question[Any]], rows: sim_rows.Rows
) -> list[str]:
    """Returns the report's section on opening hands, all in one table.

    Args:
        asked: The questions that deal a hand, in the table's order.
        rows: The sims' rows by folder.
    """
    hands = [
        (each.hand_name(details), details, rows[each.folder]["margin"])
        for each in asked
        if each.hand_name and (details := each.details_in(rows))
    ]
    if not hands:
        return []
    lines = []
    for number, (name, hand, margin) in enumerate(hands, start=1):
        call = keep_or_mulligan(hand, margin)
        word = "Too close to call" if call == "Either" else call
        lines.append(
            [
                f"{number}. {name}",
                page_shell.Html(f"<strong>{word}</strong>"),
                f"{hand['keep']:.1f}",
                f"{hand['mulligan']:.1f}",
            ]
        )
    parts = [
        "<p>Some starting hands look risky. For each, your deck played it "
        "out both ways: keeping it, and taking a mulligan (a new 7, then "
        "a card to the bottom). Keep the hand when keeping spends more "
        "mana by turn 8.</p>",
        page_shell.table(
            [
                "Opening hand",
                "Keep or mulligan?",
                "Mana by turn 8 if you keep",
                "after a mulligan",
            ],
            lines,
            numbers=2,
        ),
        charts.grouped_bars(
            "Mana spent by turn 8: keep or mulligan each hand",
            [f"Hand {number}" for number in range(1, len(hands) + 1)],
            [
                ("Keep", [hand["keep"] for _, hand, _ in hands]),
                ("Mulligan", [hand["mulligan"] for _, hand, _ in hands]),
            ],
            charts.ONE_PLACE,
            tick_fmt=charts.WHOLE,
            y_label="Mana spent, turns 1-8",
            caption="  ".join(
                f"Hand {number}: {name}"
                for number, (name, _, _) in enumerate(hands, start=1)
            )
            if len(hands) <= 2
            else "Hands in the order of the table above",
        ),
        '<p class="note">Your first mulligan is free (you still keep 7 '
        "cards), which is why many shaky hands are worth sending back.</p>",
    ]
    return [page_shell.topic(HEADING, parts)]
