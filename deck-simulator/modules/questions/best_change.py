"""best-change: which one card swap helps your deck most?

Every cut in cuts() is tried with every card in ADDS that your colors have,
each deck played whole (tapped lands and all) on the same shuffles as yours.
The value is the best swap's gain in mana spent by turn 8. Picking the best of
many adds a little luck to it, so a gain inside its margin of error isn't one
to act on.
"""

import collections
from typing import TypedDict

from modules import (
    advice,
    card_changes,
    charts,
    deck_results,
    health,
    question,
    sim_rows,
    sim_run,
    sim_tables,
    whole_deck,
    wording,
)
from modules.questions import land_sweep, plan

# What can come in, and what the answer calls it.
ADDS: list[tuple[str, card_changes.AddKind]] = [
    ("a land", "lands"),
    (card_changes.ADD_WORDS["rock"][0], "rock"),
    (card_changes.ADD_WORDS["dork"][0], "dork"),
    ("a land ramp spell (Rampant Growth)", "growth"),
    ("a draw-two spell", "draw2"),
    ("a draw engine", "engine"),
]
# The answer lists this many of the best swaps, each gaining at least this
# much mana by turn 8 (less shows as +0.0).
SHOWN_CHANGES = 3
SMALLEST_GAIN = 0.05
# The chart and the table show this many, best first.
SHOWN_SWAPS = 8


class _Step(TypedDict, total=False):
    """What results saved before December 2026 leave out."""

    step: card_changes.Step


class Swap(_Step):
    """One card swap: what it is, and the mana it gains by turns 8 and 12.

    Attributes:
        swap: What it is, in words.
        step: The change itself.
        t8: The mana it gains by turn 8.
        t12: The mana it gains by turn 12.
    """

    swap: str
    t8: float
    t12: float


class Details(TypedDict):
    """Every swap tried, best first.

    Attributes:
        yours: Your deck's mana spent by turn 8.
        smallest_gain: The least gain worth listing.
        swaps: The swaps.
    """

    yours: float
    smallest_gain: float
    swaps: list[Swap]


def cuts(run: sim_run.SimRun) -> list[tuple[str, card_changes.Cut]]:
    """Returns the cards that may go, each with what the answer calls it.

    A basic land (if the deck has one that isn't tapped or a fetch, and its
    commander doesn't need the mana), the priciest spell, and a spell of the
    most common cost (the cheapest, on a tie) if that's a different cost.
    """
    deck = run.deck
    found: list[tuple[str, card_changes.Cut]] = []
    if card_changes.plain_lands(deck) > 0 and not card_changes.needs_mana(deck):
        found.append(("a land", {"what": "land"}))
    costs = card_changes.common_costs(deck["curve"])
    if costs:
        common, priciest = costs[0], max(costs)
        found.append(
            (
                f"your priciest spell ({card_changes.cost_words(priciest)} "
                "mana)",
                {"what": "spell", "cost": priciest},
            )
        )
        if common != priciest:
            found.append(
                (f"a {common}-drop", {"what": "spell", "cost": common})
            )
    return found


def _ask(run: sim_run.SimRun) -> question.Answer[Details]:
    """Plays your deck with every swap."""
    sim = run.load("curve", "curve")
    yours = whole_deck.play(run, sim)
    gains = []
    for gone, cut in cuts(run):
        for new, add in ADDS:
            if cut["what"] == "land" and add == "lands":
                continue
            if not card_changes.fits_colors(add, run.deck):
                continue
            step: card_changes.Step = {"cut": cut, "add": add, "count": 1}
            changes = card_changes.changes(run, sim, [step])
            if changes is None:
                continue
            result = whole_deck.play(run, sim, changes)
            gains.append(
                (
                    result["spent_t1_t8"] - yours["spent_t1_t8"],
                    result["spent_t1_t12"] - yours["spent_t1_t12"],
                    f"cut {gone} for {new}",
                    step,
                )
            )
    gains.sort(key=lambda gain: -gain[0])
    best = [gain for gain in gains[:SHOWN_CHANGES] if gain[0] >= SMALLEST_GAIN]
    if best:
        answer = "; ".join(
            f"{swap}: mana spent T1-8 {t8:+.1f}, T1-12 {t12:+.1f}"
            for t8, t12, swap, _ in best
        ) + (
            f" (your deck: {yours['spent_t1_t8']:.1f} by turn 8; "
            f"{len(gains)} swaps tried)"
        )
    else:
        answer = (
            f"none of the {len(gains)} swaps tried spends more mana by turn "
            f"8 than your deck ({yours['spent_t1_t8']:.1f})"
        )
    return question.Answer(
        answer,
        value=gains[0][0] if gains else 0.0,
        value_label="mana spent T1-8, the best swap minus your deck",
        details=Details(
            yours=yours["spent_t1_t8"],
            smallest_gain=SMALLEST_GAIN,
            swaps=[
                {"swap": swap, "step": step, "t8": t8, "t12": t12}
                for t8, t12, swap, step in gains
            ],
        ),
        question="What one card swap helps your deck most (mana spent by turn "
        "8)?",
    )


def _verdict(
    details: Details, margin: advice.Margin, rows: sim_rows.Rows
) -> advice.Finding:
    """The one card swap that helps most, if any clearly does."""
    swaps = details["swaps"]
    best = swaps[0] if swaps else None
    if (
        best is None
        or best["t8"] < details["smallest_gain"]
        or not advice.is_clear(best["t8"], margin, advice.SMALL_MANA)
    ):
        return advice.finding(
            advice.GOOD,
            "No single card swap helps much",
            f"Of the {len(swaps)} one-card swaps tried (a land, ramp or card "
            "draw in, a land or a spell out), none clearly spends even "
            f"{advice.SMALL_MANA} more mana by turn 8, the least worth "
            "changing a card for. That's one card at a time: changing "
            "several at once can still help.",
        )
    later = f"{abs(best['t12']):.1f} {'more' if best['t12'] >= 0 else 'less'}"
    return advice.finding(
        advice.TRY,
        f"Best single swap: {best['swap']}",
        f"It spends {best['t8']:.1f} more mana on spells by turn 8 and "
        f"{later} by turn 12. Picking the best of "
        f"{len(swaps)} swaps adds a little luck, so treat a small gain as "
        "a hint." + _other_way(rows, _moves(best)),
    )


def _other_way(
    rows: sim_rows.Rows, asked: collections.Counter[health.Part]
) -> str:
    """Says what else in the report goes against the best swap, or "".

    Both count the mana you spend, but the land count swaps lands for your
    most common spells, and this may cut another.
    """
    if against := plan.other_way(rows, asked):
        return against
    change = card_changes.opposite(land_sweep.advised(rows), asked)
    if not change:
        return ""
    return (
        f" The advice on your land count {change} instead, for spells of "
        "another cost. Make one change, then check the deck again."
    )


def _moves(swap: Swap) -> collections.Counter[health.Part]:
    """Counts what a swap adds to each part of the deck, or cuts."""
    step = swap.get("step")
    return card_changes.moves([step] if step else [])


def advised(rows: sim_rows.Rows) -> collections.Counter[health.Part]:
    """Counts what the best swap changes, if it's worth making."""
    details, verdict = QUESTION.details_in(rows), QUESTION.verdict_in(rows)
    if not details or not verdict or verdict["status"] != advice.TRY:
        return collections.Counter()
    return _moves(details["swaps"][0])


def _gain(value: float) -> str:
    """Writes mana gained or lost: +0.32, -0.08 or 0.00."""
    text = f"{value:+.2f}"
    return "0.00" if text in ("+0.00", "-0.00") else text


def _tables(details: Details) -> list[sim_tables.Table]:
    """Every swap, the best first."""
    return [
        sim_tables.Table(
            ["Swap", "Extra mana by turn 8", "By turn 12"],
            [
                [
                    wording.capitalized(swap["swap"]),
                    _gain(swap["t8"]),
                    _gain(swap["t12"]),
                ]
                for swap in details["swaps"]
            ],
        )
    ]


def _section(details: Details, found: deck_results.DeckResults) -> list[str]:
    """The swaps, best first."""
    del found
    swaps = details["swaps"]
    shown = swaps[:SHOWN_SWAPS]
    return [
        f"<h3>The best {len(shown)} of {len(swaps)} swaps tried</h3>",
        charts.swaps(
            "Mana spent by turn 8 after each swap, next to your deck",
            [swap["swap"] for swap in shown],
            [swap["t8"] for swap in shown],
            _gain,
        ),
        '<p class="note">Each bar is the change in mana spent by turn 8 '
        "after swapping one card. Right of the line helps, left hurts. "
        f"A gain under {advice.SMALL_MANA} mana is too small to notice.</p>",
        *map(charts.number_table, _tables(details)),
    ]


QUESTION = question.Question(
    folder="best-change",
    text="What one card swap helps your deck most?",
    topic="Your whole deck",
    shape=Details,
    ask=_ask,
    tables=_tables,
    verdict=_verdict,
    about="one-card swaps",
    heading="One-card swaps",
    section=_section,
)
