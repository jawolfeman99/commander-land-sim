"""curve-shape: which mana costs would your deck gain from most?

The best curve shape video's question, asked of your own deck: MORE spells of
one cost go in for as many of your others, spread evenly, and every version
plays the same shuffles. The value is the mana the best cost gains by turn 8.

A deck that starts slowly is told which cost speeds it up. Any other is told
which spends clearly more mana, unless that makes a vital sign worse. The sims
can't tell how strong a card is, so it never says which cost to cut.
"""

import collections
import html
from typing import NamedTuple, TypedDict

from modules import (
    advice,
    card_changes,
    charts,
    classify,
    deck_results,
    health,
    question,
    sim_rows,
    sim_run,
    sim_tables,
    whole_deck,
    wording,
)
from modules.questions import best_change, land_sweep, plan, trade_offs

# How many spells of a cost go in: enough to see what it does, and as many
# cards as the plan changes at most.
MORE = 4
# Costs whose gains are this close (in mana by turn 8) do about as well.
AS_GOOD = 0.1
# The vital sign that a cheaper curve helps.
FAST_START: health.SignKey = "idle_t2_t4"
# A vital sign's statuses, best first.
STATUSES = (health.ON_PURPOSE, health.HEALTHY, health.WATCH, health.WORK)


class Details(TypedDict):
    """Your deck with more spells of each cost.

    Attributes:
        standard: How the typical deck plays.
        yours: How your deck plays.
        more: How many spells of a cost were added each time.
        by_cost: {mana value: how your deck plays with more of those}.
    """

    standard: sim_rows.GameStats
    yours: sim_rows.GameStats
    more: int
    by_cost: dict[int, sim_rows.GameStats]


class Pick(NamedTuple):
    """The cost worth more spells.

    Attributes:
        costs: It, then any that do about as well.
        faster: Whether it's for a faster start, not for more mana spent.
    """

    costs: list[int]
    faster: bool


def with_more(curve: dict[int, int], cost: int) -> dict[int, int] | None:
    """Returns a curve with MORE spells of one cost, and as many others fewer.

    Each other cost gives up its share, so the rest keeps its shape.

    Args:
        curve: The deck's other spells, {mana value: count}.
        cost: The mana value to add.

    Returns:
        The new curve, or None if there aren't enough others to take out.
    """
    others = {each: n for each, n in curve.items() if n and each != cost}
    total = sum(others.values())
    if total < MORE:
        return None
    shares = {each: MORE * n / total for each, n in others.items()}
    cut = {each: int(share) for each, share in shares.items()}
    # What rounding down left over comes from the costs it favored most.
    by_rest = sorted(shares, key=lambda each: (cut[each] - shares[each], each))
    for each in by_rest[: MORE - sum(cut.values())]:
        cut[each] += 1
    return {
        **{each: n - cut[each] for each, n in others.items()},
        cost: curve.get(cost, 0) + MORE,
    }


def _versions(curve: dict[int, int]) -> dict[int, dict[int, int]]:
    """Returns every curve to play, by the cost it has more of."""
    costs = range(classify.CURVE_BOTTOM, classify.CURVE_TOP + 1)
    tried = {cost: with_more(curve, cost) for cost in costs}
    return {cost: changed for cost, changed in tried.items() if changed}


def _needs(deck: classify.Profile) -> str:
    """Says why no cost can be tried, or ""."""
    if _versions(deck["curve"]):
        return ""
    return f"your deck has fewer than {MORE} other spells to swap"


def _gain(details: Details, cost: int) -> float:
    """Returns the mana more spells of a cost gain by turn 8."""
    after = details["by_cost"][cost]
    return after["spent_t1_t8"] - details["yours"]["spent_t1_t8"]


def _ask(run: sim_run.SimRun) -> question.Answer[Details]:
    """Plays your deck with more spells of each cost."""
    sim = run.load("curve", "curve")
    details = Details(
        standard=whole_deck.play_typical(run, sim),
        yours=whole_deck.play(run, sim),
        more=MORE,
        by_cost={
            cost: whole_deck.play(run, sim, {"curve": changed})
            for cost, changed in _versions(run.deck["curve"]).items()
        },
    )
    return question.Answer(
        f"mana spent T1-8 with {MORE} more spells of each cost (yours: "
        f"{details['yours']['spent_t1_t8']:.1f}): "
        + "; ".join(
            f"{card_changes.cost_words(cost)} mana {_signed(gain)}"
            for cost in details["by_cost"]
            for gain in [_gain(details, cost)]
        ),
        value=max(_gain(details, cost) for cost in details["by_cost"]),
        value_label=f"mana spent T1-8, {MORE} more spells of the cost that "
        "adds the most, minus your deck",
        details=details,
    )


def _harms(details: Details, cost: int) -> bool:
    """Tells whether more spells of a cost make a vital sign worse.

    That's a worse color, or one that's off already moving further.
    """
    decks = [details["yours"], details["by_cost"][cost]]
    for seen in health.compare(decks, details["standard"]):
        old, new = seen.readings
        if STATUSES.index(new.status) > STATUSES.index(old.status):
            return True
        if seen.off and new.value - old.value >= seen.sign.notice:
            return True
    return False


def _pick(details: Details, margin: advice.Margin) -> Pick | None:
    """Returns the cost worth more spells, or None if none stands out."""
    yours = details["yours"]
    fits = [cost for cost in details["by_cost"] if not _harms(details, cost)]
    signs = health.compare([yours], details["standard"])
    slow = any(seen.off for seen in signs if seen.sign.key == FAST_START)
    if slow and fits:
        fastest = min(
            fits, key=lambda cost: details["by_cost"][cost][FAST_START]
        )
        sooner = yours[FAST_START] - details["by_cost"][fastest][FAST_START]
        if sooner >= health.sign_for(FAST_START).notice:
            return Pick([fastest], faster=True)
    clear = [
        cost
        for cost in fits
        if advice.is_clear(_gain(details, cost), margin, advice.SMALL_MANA)
        and _gain(details, cost) > 0
    ]
    if not clear:
        return None
    best = max(clear, key=lambda cost: _gain(details, cost))
    near = [
        cost
        for cost in clear
        if cost != best
        and _gain(details, best) - _gain(details, cost) < AS_GOOD
    ]
    return Pick([best, *near], faster=False)


def _other_way(
    rows: sim_rows.Rows, asked: collections.Counter[health.Part], faster: bool
) -> str:
    """Says how the rest of the report's advice fits with this, or "".

    Args:
        rows: Each sim's row.
        asked: What this advice adds.
        faster: Whether it's for a faster start.
    """
    goes_by = "how fast you start" if faster else plan.BY_MANA
    if against := plan.other_way(rows, asked, goes_by):
        return against
    for other, moved in (
        ("advice on your land count", land_sweep.advised(rows)),
        ("best single swap", best_change.advised(rows)),
    ):
        if change := card_changes.opposite(moved, asked):
            return (
                f" The {other} {change} instead. Make one change, then check "
                "the deck again."
            )
    planned = plan.planned(rows)
    shared = [card_changes.part_words(p) for p in asked if planned[p] > 0]
    if shared:
        return f" The plan adds {wording.join_words(shared)} too."
    if any(planned.values()):
        return (
            " The plan makes other changes: make those or this one, not both, "
            "then check the deck again."
        )
    return ""


def _verdict(
    details: Details, margin: advice.Margin, rows: sim_rows.Rows
) -> advice.Finding:
    """Which cost your deck would gain from most, if one stands out."""
    count = wording.count_word(details["more"])
    pick = _pick(details, margin)
    if not pick:
        return advice.finding(
            advice.GOOD,
            "No mana cost stands out",
            f"{count.capitalize()} more spells of any one cost, in place of "
            f"{count} of your others, wouldn't clearly spend even "
            f"{advice.SMALL_MANA} more mana by turn 8 without making one of "
            "your vital signs worse." + _plan_adds(rows),
        )
    best = pick.costs[0]
    names = [card_changes.spells_of(cost)[1] for cost in pick.costs]
    better, worse = trade_offs.trade_words(
        details["yours"], details["by_cost"][best], details["standard"]
    )
    text = (
        f"With {count} more {names[0]} and {count} fewer of your other "
        f"spells: {'; '.join(better)}. What you'd give up: "
        f"{'; '.join(worse) or 'nothing much'}."
    )
    if names[1:]:
        text += (
            f" {count.capitalize()} more {wording.join_words(names[1:], 'or')} "
            "would do about as well."
        )
    asked = collections.Counter({card_changes.spell_part(best): MORE})
    return advice.finding(
        advice.LOOK,
        f"More {names[0]} would "
        + ("speed up your start" if pick.faster else "put more mana to use"),
        text + _other_way(rows, asked, pick.faster),
    )


def _plan_adds(rows: sim_rows.Rows) -> str:
    """Says that the plan adds spells of some cost all the same, or ""."""
    added = [
        card_changes.part_words(part)
        for part, change in plan.planned(rows).items()
        if change > 0 and (part == "big" or isinstance(part, int))
    ]
    if not added:
        return ""
    return (
        f" The plan still adds {wording.join_words(added)}, together with its "
        "other changes, to help a vital sign."
    )


def _signed(value: float) -> str:
    """Writes mana gained or lost: +0.9, -0.3 or 0.0."""
    text = f"{value:+.1f}"
    return "0.0" if text in ("+0.0", "-0.0") else text


def _tables(details: Details) -> list[sim_tables.Table]:
    """Your deck, then with more spells of each cost."""
    keys: tuple[sim_rows.StatKey, ...] = (
        "spent_t1_t8",
        "spent_t1_t12",
        FAST_START,
        "empty_t8",
    )
    decks = [("Your deck now", details["yours"])] + [
        (f"{details['more']} more: {card_changes.cost_words(cost)}", played)
        for cost, played in details["by_cost"].items()
    ]
    return [
        sim_tables.Table(
            ["Mana value", *(sim_tables.STATS[key][0] for key in keys)],
            [
                [
                    name,
                    *(
                        format(played[key], sim_tables.STATS[key][1])
                        for key in keys
                    ),
                ]
                for name, played in decks
            ],
            yours=0,
        )
    ]


def _section(details: Details, found: deck_results.DeckResults) -> list[str]:
    """What more spells of each cost do to your mana."""
    costs = list(details["by_cost"])
    count = wording.count_word(details["more"])
    pick = _pick(details, found.by_folder[QUESTION.folder]["margin"])
    big = pick is not None and pick.costs[0] >= card_changes.PRICEY
    return [
        *(trade_offs.spare_mana_note(found) if big else []),
        f"<h3>{count.capitalize()} more spells of each cost</h3>",
        charts.bars(
            f"Change in mana spent by turn 8 with {count} more spells of "
            "each cost",
            [card_changes.cost_words(cost) for cost in costs],
            [_gain(details, cost) for cost in costs],
            _signed,
            highlight=costs.index(pick.costs[0]) if pick else None,
            y_label="Extra mana spent, turns 1-8",
            caption="Mana value of the spells added",
        ),
        '<p class="note">'
        + html.escape(
            f"Each bar is your deck with {count} more spells of that cost and "
            f"{count} fewer of your others, a few from each cost. The sims "
            "count mana, not how strong a card is: a cheap removal spell can "
            "be worth far more than its cost, so keep the cheap cards that do "
            "a job."
        )
        + "</p>",
        *map(charts.number_table, _tables(details)),
    ]


QUESTION = question.Question(
    folder="curve-shape",
    text="Which mana costs would your deck gain from most?",
    topic="Your whole deck",
    shape=Details,
    ask=_ask,
    tables=_tables,
    verdict=_verdict,
    about="your curve",
    heading="Your curve",
    section=_section,
    needs=_needs,
)
