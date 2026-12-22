"""land-sweep: would a few more or fewer lands help?

Your deck plays with 3 fewer to 3 more lands, each swapped for a spell of its
most common cost (the cheapest, on a tie). The value is how much more mana the
best land count spends by turn 8 than yours.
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
    whole_deck,
)

# This many lands fewer and more than the deck has are tried.
SWEEP = 3


class Details(TypedDict):
    """Your deck by land count.

    Attributes:
        lands: How many your deck has.
        best: The count that spends the most mana by turn 8.
        cost: The mana value of the spells swapped for lands.
        by_lands: {land count: how it plays}.
    """

    lands: int
    best: int
    cost: int
    by_lands: dict[int, sim_rows.GameStats]


def _ask(run: sim_run.SimRun) -> question.Answer[Details]:
    """Plays your deck with each land count.

    A change that would leave fewer spells of that cost than none, or fewer
    lands than its tapped lands and fetches, is skipped.
    """
    deck = run.deck
    sim = run.load("curve", "curve")
    spells = dict(run.spell_curve or {})
    cost = max(spells, key=lambda mv: (spells[mv], -mv))
    by_land_count = {}
    for change in range(-SWEEP, SWEEP + 1):
        changed = dict(spells)
        changed[cost] -= change
        too_few_lands = deck["lands"] + change <= (
            deck["tapped"] + deck["fetches"]
        )
        # The deck as it is always plays, whatever its lands.
        if changed[cost] < 0 or (change and too_few_lands):
            continue
        by_land_count[deck["lands"] + change] = whole_deck.play(
            run, sim, {"lands": deck["lands"] + change, "curve": changed}
        )
    best = max(
        by_land_count, key=lambda lands: by_land_count[lands]["spent_t1_t8"]
    )
    return question.Answer(
        "  ".join(
            f"{lands}{'*' if lands == deck['lands'] else ''} lands: spent "
            f"T1-8 {result['spent_t1_t8']:.1f}, T1-12 "
            f"{result['spent_t1_t12']:.1f}, on 2 lands T4 "
            f"{result['stuck_t4']:.0%}, missed drops T1-6 "
            f"{result['missed_t1_t6']:.2f};"
            for lands, result in sorted(by_land_count.items())
        )
        + f" (* your deck; most mana by turn 8: {best} lands)",
        value=by_land_count[best]["spent_t1_t8"]
        - by_land_count[deck["lands"]]["spent_t1_t8"],
        value_label="mana spent T1-8, the best land count minus yours",
        details=Details(
            lands=deck["lands"],
            best=best,
            cost=cost,
            by_lands=by_land_count,
        ),
        question=f"Your deck with {SWEEP} fewer to {SWEEP} more lands "
        f"(swapped for {cost}-drops)",
    )


def _needs_spells(deck: classify.Profile) -> str:
    """Says why it can't be asked: it swaps spells for lands."""
    if deck["curve"]:
        return ""
    return "your deck has no spells besides ramp and draw to swap for lands"


def _verdict(
    details: Details, margin: advice.Margin, rows: sim_rows.Rows
) -> advice.Finding:
    """Whether a few more or fewer lands would help."""
    del rows
    lands, best, cost = details["lands"], details["best"], details["cost"]
    by_lands = details["by_lands"]
    gain = by_lands[best]["spent_t1_t8"] - by_lands[lands]["spent_t1_t8"]
    if best == lands or not advice.is_clear(gain, margin, advice.SMALL_MANA):
        return advice.finding(
            advice.GOOD,
            f"Your land count ({lands}) looks right",
            "Playing up to 3 lands more or fewer barely changes how much "
            "you get to cast in your first 8 turns.",
        )
    change = best - lands
    swap = (
        f"cut {change} of your {cost}-mana spells for {change} more "
        f"land{'s' if change > 1 else ''}"
        if change > 0
        else f"cut {-change} land{'s' if change < -1 else ''} for "
        f"{-change} more {cost}-mana spell{'s' if change < -1 else ''}"
    )
    return advice.finding(
        advice.TRY,
        f"Try {best} lands instead of {lands}",
        f"That is, {swap}. You'd spend {gain:.1f} more mana on spells by "
        f"turn 8 ({advice.mana(by_lands[best]['spent_t1_t8'])} instead of "
        f"{advice.mana(by_lands[lands]['spent_t1_t8'])}).",
    )


def _tables(details: Details) -> list[sim_tables.Table]:
    """Your deck by land count."""
    return [sim_tables.by_lands(details["by_lands"], details["lands"])]


def _section(details: Details, found: deck_results.DeckResults) -> list[str]:
    """What each land count does to your mana and your bad starts."""
    del found
    counts = sorted(details["by_lands"])
    results = [details["by_lands"][count] for count in counts]
    labels = [
        f"{count}{' (yours)' if count == details['lands'] else ''}"
        for count in counts
    ]
    mine = counts.index(details["lands"])
    return [
        f'<p class="note">Your deck played with {counts[0]} to '
        f"{counts[-1]} lands. Each land added or cut swaps with one of "
        f"your {details['cost']}-mana spells, your most common cost.</p>",
        '<div class="charts2"><div>',
        "<h3>Mana spent by turn 8</h3>",
        charts.bars(
            "Mana spent by turn 8, by land count",
            labels,
            [result["spent_t1_t8"] for result in results],
            lambda value: f"{value:.1f}",
            highlight=mine,
            y_label="Mana spent, turns 1-8",
            caption="Lands in the deck",
            tick_fmt=lambda value: f"{value:.0f}",
        ),
        "</div><div>",
        "<h3>Stuck on 2 lands on turn 4</h3>",
        charts.bars(
            "Chance of being stuck on 2 lands on turn 4, by land count",
            labels,
            [result["stuck_t4"] for result in results],
            lambda value: f"{value:.0%}",
            highlight=mine,
            y_label="% of games stuck on 2 lands",
            caption="Lands in the deck",
        ),
        "</div></div>",
        '<p class="note">Too few lands and you get stuck; too many and '
        "you draw lands instead of spells. The best count spends the "
        "most mana.</p>",
        charts.number_table(
            [
                "Lands",
                "Mana spent T1-8",
                "T1-12",
                "Stuck on 2 lands T4",
                "Missed land drops T1-6",
            ],
            [
                [
                    str(count),
                    f"{result['spent_t1_t8']:.2f}",
                    f"{result['spent_t1_t12']:.2f}",
                    f"{result['stuck_t4']:.1%}",
                    f"{result['missed_t1_t6']:.2f}",
                ]
                for count, result in zip(counts, results, strict=True)
            ],
        ),
    ]


QUESTION = question.Question(
    folder="land-sweep",
    text="Your deck with 3 fewer to 3 more lands",
    topic="Lands and colors",
    shape=Details,
    ask=_ask,
    tables=_tables,
    verdict=_verdict,
    about="land count",
    heading="Lands",
    section=_section,
    needs=_needs_spells,
)
