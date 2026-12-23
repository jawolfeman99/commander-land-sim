"""best-change: which one card swap helps your deck most?

Every cut in cuts() is tried with every card in ADDS, each deck played whole
(tapped lands and all) on the same shuffles as yours. The value is the best
swap's gain in mana spent by turn 8. Picking the best of many adds a little
luck to it, so a gain inside its margin of error isn't one to act on.
"""

from typing import TypedDict

from modules import (
    advice,
    charts,
    deck_results,
    question,
    sim_rows,
    sim_run,
    sim_tables,
    whole_deck,
)

# What can come in: (label, what it does to the deck: "lands", or a ramp or
# draw kind of curve.py).
ADDS = [
    ("a land", "lands"),
    ("a 2-mana rock", "rock"),
    ("a 1-mana mana creature", "dork"),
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


class Swap(TypedDict):
    """One card swap: what it is, and the mana it gains by turns 8 and 12."""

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


def cuts(run: sim_run.SimRun) -> list[tuple[str, str, int]]:
    """Returns the cards that may go: (label, "land" or "spell", cost).

    A basic land (if the deck has one that isn't tapped or a fetch), the
    priciest spell, and a spell of the most common cost (the cheapest, on a
    tie) if that's a different cost.
    """
    deck = run.deck
    found = []
    if deck["lands"] > deck["tapped"] + deck["fetches"]:
        found.append(("a land", "land", 0))
    curve = run.spell_curve or {}
    spells = {cost: count for cost, count in curve.items() if count}
    if spells:
        priciest = max(spells)
        common = max(spells, key=lambda mv: (spells[mv], -mv))
        found.append(
            (f"your priciest spell ({priciest} mana)", "spell", priciest)
        )
        if common != priciest:
            found.append((f"a {common}-drop", "spell", common))
    return found


def _swapped(
    run: sim_run.SimRun,
    sim: sim_run.SimModule,
    cut: tuple[str, str, int],
    add: str,
) -> whole_deck.Changes | None:
    """Returns the deck's changes for one swap, or None if it's no change.

    Args:
        run: The run.
        sim: The curve engine.
        cut: From cuts().
        add: The kind added (see ADDS).
    """
    _, cut_kind, cost = cut
    if cut_kind == "land" and add == "lands":
        return None
    lands = run.deck["lands"]
    curve = dict(run.spell_curve or {})
    ramp, draw = run.ramp_counts(sim), run.draw_counts(sim)
    if cut_kind == "land":
        lands -= 1
    else:
        curve[cost] -= 1
    if add == "lands":
        lands += 1
    elif add in ramp:
        ramp[add] += 1
    else:
        draw[add] += 1
    return {"lands": lands, "curve": curve, "ramp": ramp, "draw": draw}


def _ask(run: sim_run.SimRun) -> question.Answer[Details]:
    """Plays your deck with every swap."""
    sim = run.load("curve", "curve")
    yours = whole_deck.play(run, sim)
    gains = []
    for cut in cuts(run):
        for label, add in ADDS:
            changes = _swapped(run, sim, cut, add)
            if changes is None:
                continue
            result = whole_deck.play(run, sim, changes)
            gains.append(
                (
                    result["spent_t1_t8"] - yours["spent_t1_t8"],
                    result["spent_t1_t12"] - yours["spent_t1_t12"],
                    f"cut {cut[0]} for {label}",
                )
            )
    gains.sort(key=lambda gain: -gain[0])
    best = [gain for gain in gains[:SHOWN_CHANGES] if gain[0] >= SMALLEST_GAIN]
    if best:
        answer = "; ".join(
            f"{swap}: mana spent T1-8 {t8:+.1f}, T1-12 {t12:+.1f}"
            for t8, t12, swap in best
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
                {"swap": swap, "t8": t8, "t12": t12} for t8, t12, swap in gains
            ],
        ),
        question="What one card swap helps your deck most (mana spent by turn "
        "8)?",
    )


def _verdict(
    details: Details, margin: advice.Margin, rows: sim_rows.Rows
) -> advice.Finding:
    """The one card swap that helps most, if any clearly does."""
    del rows
    swaps = details["swaps"]
    best = swaps[0] if swaps else None
    if (
        best is None
        or best["t8"] < details["smallest_gain"]
        or not advice.is_clear(best["t8"], margin, advice.SMALL_MANA)
    ):
        return advice.finding(
            advice.GOOD,
            "No single card swap clearly helps",
            f"Of the {len(swaps)} one-card swaps tried (a land, mana rock, "
            "mana creature, land ramp or card draw in, a land or a spell "
            "out), none spends clearly more mana by turn 8. That's one card "
            "at a time: changing several at once can still help.",
        )
    return advice.finding(
        advice.TRY,
        f"Best single swap: {best['swap']}",
        f"It spends {best['t8']:.1f} more mana on spells by turn 8 and "
        f"{best['t12']:.1f} more by turn 12. Picking the best of "
        f"{len(swaps)} swaps adds a little luck, so treat a small gain as "
        "a hint.",
    )


def _gain(value: float) -> str:
    """Writes mana gained or lost: +0.3, -0.1 or 0.0."""
    text = f"{value:+.1f}"
    return "0.0" if text in ("+0.0", "-0.0") else text


def _tables(details: Details) -> list[sim_tables.Table]:
    """The best swaps."""
    return [
        sim_tables.Table(
            ["Swap", "Extra mana by turn 8", "By turn 12"],
            [
                [
                    swap["swap"][:1].upper() + swap["swap"][1:],
                    _gain(swap["t8"]),
                    _gain(swap["t12"]),
                ]
                for swap in details["swaps"][:SHOWN_SWAPS]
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
            lambda value: f"{value:+.2f}",
        ),
        '<p class="note">Each bar is the change in mana spent by turn 8 '
        "after swapping one card. Right of the line helps, left hurts. "
        "Gains under about 0.1 mana are within luck.</p>",
        charts.number_table(
            ["Swap", "Mana by turn 8", "Mana by turn 12"],
            [
                [swap["swap"], f"{swap['t8']:+.2f}", f"{swap['t12']:+.2f}"]
                for swap in swaps
            ],
        ),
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
