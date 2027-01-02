"""land-sweep: would a few more or fewer lands help?

Your deck plays with 3 fewer to 3 more lands, and if the benchmark deck's count
is further off, with every count up to that one: a deck of 50 lands isn't told
that 47 is best because nothing lower was tried. Each land is swapped for a
spell of your most common cost (the cheapest, on a tie). The best count isn't
the one that spends the most mana, since a few more lands always spend a little
more: it's the smallest change that leaves nothing worth having (see
best_count). The value is how much more mana it spends by turn 8 than yours.
"""

import collections
import html
from typing import TypedDict

from modules import (
    advice,
    card_changes,
    cardtext,
    charts,
    classify,
    deck_results,
    health,
    land_cards,
    question,
    sim_rows,
    sim_run,
    sim_tables,
    whole_deck,
    wording,
)
from modules.questions import plan, your_deck

# At least this many lands fewer and more than the deck has are tried.
SWEEP = 3


def _changes(lands: int) -> range:
    """Returns how many lands to add (or cut, below 0) to a deck of this many.

    It reaches the benchmark deck's count, a sensible one for most decks. It
    goes by the deck alone and not by which count did best, since a question
    asks for the same games however they turn out (see sim_run).
    """
    to_benchmark = whole_deck.TYPICAL["lands"] - lands
    return range(min(-SWEEP, to_benchmark), max(SWEEP, to_benchmark) + 1)


class Details(TypedDict):
    """Your deck by land count.

    Attributes:
        lands: How many your deck has.
        best: The count worth playing (see best_count).
        cost: The mana value of the spells swapped for lands.
        by_lands: {land count: how it plays}.
    """

    lands: int
    best: int
    cost: int
    by_lands: dict[int, sim_rows.GameStats]


def by_lands(
    run: sim_run.SimRun, changes: range
) -> dict[int, sim_rows.GameStats]:
    """Plays your deck with more and fewer lands.

    Each land is swapped for a spell of the deck's most common cost. A change
    that takes more of those spells, or more plain lands, than the deck has
    is skipped, and so is one that takes its last spell.

    Args:
        run: The run.
        changes: How many lands to add each time, or cut below 0.

    Returns:
        How it plays with each land count, its own included.
    """
    deck = run.deck
    sim = run.load("curve", "curve")
    cost = card_changes.common_costs(deck["curve"])[0]
    played = {}
    for change in changes:
        changed = dict(deck["curve"])
        changed[cost] -= change
        too_few_lands = card_changes.plain_lands(deck) + change < 0
        too_few_spells = changed[cost] < 0 or not any(changed.values())
        # The deck as it is always plays, whatever its lands.
        if change and (too_few_lands or too_few_spells):
            continue
        played[deck["lands"] + change] = whole_deck.play(
            run, sim, {"lands": deck["lands"] + change, "curve": changed}
        )
    return played


def best_count(by_lands: dict[int, sim_rows.GameStats], lands: int) -> int:
    """Returns the land count worth playing, going by mana spent by turn 8.

    That's the one closest to yours that spends clearly more than yours, and
    that no other count clearly beats. A deck of 25 lands was told to play 36
    for 0.3 more mana than 29 gave it. If no count spends clearly more than
    yours, it's the one that spends the most.

    Args:
        by_lands: {land count: how it plays}.
        lands: Your land count.
    """
    spent = {count: played["spent_t1_t8"] for count, played in by_lands.items()}
    most = max(spent, key=lambda count: spent[count])
    worth_it = [
        count
        for count in spent
        if (count > lands) == (most > lands)
        and spent[count] - spent[lands] >= advice.SMALL_MANA
        and spent[most] - spent[count] < advice.SMALL_MANA
    ]
    return min(worth_it, key=lambda count: abs(count - lands), default=most)


def _ask(run: sim_run.SimRun) -> question.Answer[Details]:
    """Plays your deck with each land count."""
    deck = run.deck
    cost = card_changes.common_costs(deck["curve"])[0]
    by_land_count = by_lands(run, _changes(deck["lands"]))
    best = best_count(by_land_count, deck["lands"])
    return question.Answer(
        "  ".join(
            f"{lands}{'*' if lands == deck['lands'] else ''} lands: spent "
            f"T1-8 {result['spent_t1_t8']:.1f}, T1-12 "
            f"{result['spent_t1_t12']:.1f}, on 2 lands T4 "
            f"{result['stuck_t4']:.0%}, missed drops T1-6 "
            f"{result['missed_t1_t6']:.2f};"
            for lands, result in sorted(by_land_count.items())
        )
        + f" (* your deck; the best count: {best} lands)",
        value=by_land_count[best]["spent_t1_t8"]
        - by_land_count[deck["lands"]]["spent_t1_t8"],
        value_label="mana spent T1-8, the best land count minus yours",
        details=Details(
            lands=deck["lands"],
            best=best,
            cost=cost,
            by_lands=by_land_count,
        ),
        question=f"Your deck with {min(by_land_count)} to "
        f"{max(by_land_count)} lands (swapped for "
        f"{card_changes.spells_of(cost)[1]})",
    )


def needs_spells(deck: classify.Profile) -> str:
    """Says why it can't be asked: it swaps spells for lands."""
    if deck["curve"]:
        return ""
    return "your deck has no spells besides ramp and draw to swap for lands"


def _verdict(
    details: Details, margin: advice.Margin, rows: sim_rows.Rows
) -> advice.Finding:
    """Whether a few more or fewer lands would help.

    More mana isn't all a land count is for: a deck that gets stuck on 2
    lands too often isn't told that its count is right, or too high.
    """
    lands, best, cost = details["lands"], details["best"], details["cost"]
    by_lands = details["by_lands"]
    gain = by_lands[best]["spent_t1_t8"] - by_lands[lands]["spent_t1_t8"]
    shown = advice.mana(
        advice.mana_gap(
            by_lands[best]["spent_t1_t8"], by_lands[lands]["spent_t1_t8"]
        )
    )
    clear = best != lands and advice.is_clear(gain, margin, advice.SMALL_MANA)
    stuck = your_deck.vital_signs(rows).get("stuck_t4")
    if stuck and stuck.off and (best < lands or not clear):
        return _too_few(details, stuck, rows, fewer_spend_more=clear)
    if not clear:
        return advice.finding(
            advice.GOOD,
            f"Your land count ({lands}) works",
            _none_better(details) + _room(details, rows),
        )
    if best < lands and "spare" in by_lands[lands]:
        less = health.spare_change(by_lands[lands], by_lands[best])[1]
        return advice.finding(
            advice.GOOD,
            f"Your land count ({lands}) works",
            f"With {best} you'd spend {shown} more mana on spells by turn "
            "8, but your commander has an ability to spend mana on too"
            + (f", and you'd less often have {less}." if less else "."),
        )
    count = abs(best - lands)
    one, many = card_changes.spells_of(cost)
    swap = (
        f"cut {count} of your {many} for {wording.plural(count, 'more land')}"
        if best > lands
        else f"cut {wording.plural(count, 'land')} for "
        f"{count} more {many if count > 1 else one}"
    )
    return advice.finding(
        advice.TRY,
        f"Try {best} lands instead of {lands}",
        f"That is, {swap}. You'd spend {shown} more mana on spells by "
        f"turn 8 ({advice.mana(by_lands[best]['spent_t1_t8'])} instead of "
        f"{advice.mana(by_lands[lands]['spent_t1_t8'])})."
        + _at_the_end(details)
        + your_deck.gives_up(rows, by_lands[best])
        + plan.other_way(rows, _moves(details)),
    )


def _moves(details: Details) -> collections.Counter[health.Part]:
    """Counts what playing the best land count adds and cuts."""
    return card_changes.moves(
        [
            {
                "cut": {"what": "spell", "cost": details["cost"]},
                "add": "lands",
                "count": details["best"] - details["lands"],
            }
        ]
    )


def advised(rows: sim_rows.Rows) -> collections.Counter[health.Part]:
    """Counts what the best land count changes, if it's worth trying."""
    details, verdict = QUESTION.details_in(rows), QUESTION.verdict_in(rows)
    if not details or not verdict or verdict["status"] != advice.TRY:
        return collections.Counter()
    return _moves(details)


def _at_the_end(details: Details) -> str:
    """Says if the best land count is the last one tried, or ""."""
    best, by_lands = details["best"], details["by_lands"]
    if best not in (min(by_lands), max(by_lands)):
        return ""
    fewest = best < details["lands"]
    return (
        f" That's the {'fewest' if fewest else 'most'} the sims tried, so "
        f"even {'fewer' if fewest else 'more'} may do better."
    )


def _none_better(details: Details) -> str:
    """Says that no land count tried spends clearly more mana than yours."""
    counts = details["by_lands"]
    return (
        f"No land count from {min(counts)} to {max(counts)} lets you cast "
        "clearly more in your first 8 turns than yours."
    )


def _stuck(
    details: Details, rows: sim_rows.Rows, count: int
) -> health.Comparison | None:
    """Judges how often your deck is stuck on 2 lands with this many lands.

    As the health check judges it, so a number just past green's limit isn't
    healthy in one place and too high in another.

    Returns:
        None if that count wasn't played, or your deck wasn't played whole.
    """
    played = details["by_lands"].get(count)
    return (
        your_deck.vital_signs(rows, played).get("stuck_t4") if played else None
    )


def _planned(rows: sim_rows.Rows, cuts_only: bool = False) -> str:
    """Says how the plan moves your land count for another sign, or "".

    Args:
        rows: Each sim's row; without the plan's, there's nothing to say.
        cuts_only: Whether only a plan that cuts lands needs saying.
    """
    best = plan.recommended(rows)
    change = plan.planned(rows)["lands"]
    if not best or not change or (cuts_only and change > 0):
        return ""
    stuck = health.sign_for("stuck_t4")
    return (
        f" The plan {'adds' if change > 0 else 'cuts'} "
        f"{wording.plural(abs(change), 'land')} to help another vital sign: "
        f"you'd then be stuck on 2 lands on turn 4 in "
        f"{health.show(stuck, best['result'][stuck.key])} of games."
    )


def _room(details: Details, rows: sim_rows.Rows) -> str:
    """Says how many lands could go for something else, or why none can.

    A deck was told it could spare "a land or two" when one fewer got it stuck
    on 2 lands more often than is healthy. A plan that moves the land count was
    played with what it adds, so what it does is said instead.

    Args:
        details: Your deck by land count.
        rows: Each sim's row.
    """
    if planned := _planned(rows):
        return planned
    lands = details["lands"]
    if "spare" in details["by_lands"][lands]:
        return (
            " Your commander has an ability to spend mana on, so extra lands "
            "aren't wasted."
        )
    one_fewer, two_fewer = (
        _stuck(details, rows, lands - fewer) for fewer in (1, 2)
    )
    if one_fewer and one_fewer.off:
        return (
            f" Don't go lower, though: with {lands - 1} you'd be stuck on 2 "
            f"lands on turn 4 in {one_fewer.yours.text} of games, more than "
            "is healthy."
        )
    spare = "a land" if two_fewer and two_fewer.off else "a land or two"
    return (
        f" So there's room to swap {spare} for something your deck needs "
        "more, if the plan finds one."
    )


def _too_few(
    details: Details,
    stuck: health.Comparison,
    rows: sim_rows.Rows,
    fewer_spend_more: bool,
) -> advice.Finding:
    """Says that more lands would get you stuck less, and what they'd cost.

    Args:
        details: Your deck by land count.
        stuck: How often it's stuck on 2 lands: more than is healthy.
        rows: Each sim's row.
        fewer_spend_more: Whether fewer lands clearly spend more mana.
    """
    lands, best, by_lands = (
        details["lands"],
        details["best"],
        details["by_lands"],
    )
    # The fewest that make it healthy, or else the most that were played.
    enough = min(
        (
            count
            for count in by_lands
            if count > lands
            and (then := _stuck(details, rows, count))
            and not then.off
        ),
        default=max(by_lands),
    )
    given_up = your_deck.gives_up(rows, by_lands[enough])
    mana = (
        f"{best} lands would spend more mana, but get you stuck even more "
        "often."
        if fewer_spend_more
        else _none_better(details)
        + ("" if given_up else " More lands cost you little, though.")
    )
    return advice.finding(
        advice.LOOK,
        "You get stuck on 2 lands more than the benchmark deck",
        f"{stuck.says()} Benchmark deck: {stuck.show(stuck.benchmark)}. With "
        f"{wording.plural(enough - lands, 'more land')} ({enough}) it's "
        f"{stuck.show(by_lands[enough]['stuck_t4'])}. {mana}{given_up}"
        + _planned(rows, cuts_only=True),
    )


def _tables(details: Details) -> list[sim_tables.Table]:
    """Your deck by land count."""
    return [sim_tables.by_lands(details["by_lands"], details["lands"])]


def _section(details: Details, found: deck_results.DeckResults) -> list[str]:
    """What each land count does to your mana and your bad starts."""
    counts = sorted(details["by_lands"])
    results = [details["by_lands"][count] for count in counts]
    labels = [str(count) for count in counts]
    caption = f"Lands in the deck (yours: {details['lands']})"
    mine = counts.index(details["lands"])
    return [
        f'<p class="note">Your deck played with {counts[0]} to '
        f"{counts[-1]} lands. Each land added or cut swaps with one of "
        f"your {card_changes.spells_of(details['cost'])[1]}, your most common "
        "cost.</p>",
        *_spell_lands(found),
        '<div class="charts2"><div>',
        "<h3>Mana spent by turn 8</h3>",
        charts.bars(
            "Mana spent by turn 8, by land count",
            labels,
            [result["spent_t1_t8"] for result in results],
            charts.ONE_PLACE,
            highlight=mine,
            y_label="Mana spent, turns 1-8",
            caption=caption,
            tick_fmt=charts.WHOLE,
        ),
        "</div><div>",
        "<h3>Stuck on 2 lands on turn 4</h3>",
        charts.bars(
            "Chance of being stuck on 2 lands on turn 4, by land count",
            labels,
            [result["stuck_t4"] for result in results],
            charts.PERCENT,
            highlight=mine,
            y_label="% of games stuck on 2 lands",
            caption=caption,
        ),
        "</div></div>",
        '<p class="note">Too few lands and you get stuck; too many and '
        "you draw lands instead of spells. A good count spends about the "
        "most mana without getting you stuck.</p>",
        *map(charts.number_table, _tables(details)),
    ]


def _spell_lands(found: deck_results.DeckResults) -> list[str]:
    """Says which lands are spells too, or nothing if there are none."""
    both = land_cards.spell_lands(found.entries)
    if not both:
        return []
    names = html.escape(wording.join_words([*map(cardtext.called, both)]))
    count = sum(entry["qty"] for entry in both)
    return [
        f'<p class="note">{count} of your lands '
        f"{'is a spell' if count == 1 else 'are spells'} on the other side: "
        f"{names}. The sims only play the land side, so each time you'd cast "
        "the spell instead, you have one land fewer than they show.</p>"
    ]


QUESTION = question.Question(
    folder="land-sweep",
    text="Your deck with more or fewer lands",
    topic="Lands and colors",
    shape=Details,
    ask=_ask,
    tables=_tables,
    verdict=_verdict,
    about="land count",
    heading="Lands",
    section=_section,
    needs=needs_spells,
)
