"""What your deck gains and gives up with bigger spells, cheaper ones or lands.

The plan (plans.py) looks for a healthier deck. A healthy one can still be
pushed on purpose: a slower start for more to do late, or the other way
around. This question swaps SWAP cards of your deck each way, plays every
version on the same shuffles as the plan, and leaves the choice to you.

Typical use:

    for way, steps in trade_offs.ways({2: 12, 6: 4}):
        changes = plans.changes(run, sim, steps)
"""

from modules import classify, health, plans, sim_rows, sim_run, whole_deck

# Each way swaps this many cards, or as many as the deck has for it if that's
# at least MIN_SWAP.
SWAP = 4
MIN_SWAP = 2


def ways(
    curve: dict[int, int],
) -> list[tuple[sim_rows.Way, list[sim_rows.Step]]]:
    """Returns the ways to change a deck, each with its swaps.

    Bigger spells and more lands both go in for cheap spells, your most
    common cost first, so the two can be compared. Cheaper spells go in for
    your priciest.

    Args:
        curve: The deck's other spells, {mana value: count}.
    """
    cheap = sorted(
        (mv for mv in curve if mv <= plans.CHEAP),
        key=lambda mv: (-curve[mv], mv),
    )
    pricey = sorted((mv for mv in curve if mv >= plans.PRICEY), reverse=True)
    wanted: list[tuple[sim_rows.Way, list[int], sim_rows.AddKind]] = [
        ("bigger", cheap, "big"),
        ("cheaper", pricey, "spell"),
        ("lands", cheap, "lands"),
    ]
    found = []
    for way, costs, add in wanted:
        steps = _swaps(curve, costs, add)
        if sum(step["count"] for step in steps) >= MIN_SWAP:
            found.append((way, steps))
    return found


def _swaps(
    curve: dict[int, int], costs: list[int], add: sim_rows.AddKind
) -> list[sim_rows.Step]:
    """Cuts up to SWAP spells of these costs, the first cost first."""
    steps: list[sim_rows.Step] = []
    left = SWAP
    for cost in costs:
        count = min(curve[cost], left)
        if count > 0:
            cut: sim_rows.Cut = {"what": "spell", "cost": cost}
            steps.append({"cut": cut, "add": add, "count": count})
            left -= count
    return steps


def _run_trade_offs(run: sim_run.SimRun) -> None:
    """Your deck with bigger spells, cheaper ones and more lands.

    The value is the mana the first way gains by turn 8.
    """
    sim = run.load("curve", "curve")
    standard = whole_deck.play_typical(run, sim)
    yours = whole_deck.play(run, sim)
    played: list[sim_rows.TradeOff] = [
        {
            "way": way,
            "steps": steps,
            "result": whole_deck.play(run, sim, plans.changes(run, sim, steps)),
        }
        for way, steps in ways(run.spell_curve or {})
    ]
    answer = "; ".join(
        " and ".join(
            f"cut {step['count']} {plans.cut_name(step['cut'])} for "
            f"{step['add']}"
            for step in trade["steps"]
        )
        + f": mana spent T1-8 {_gain(trade, yours, 'spent_t1_t8'):+.1f}, "
        f"T1-12 {_gain(trade, yours, 'spent_t1_t12'):+.1f}, nothing cast T2-4 "
        f"{trade['result']['idle_t2_t4']:.1%} (yours "
        f"{yours['idle_t2_t4']:.1%})"
        for trade in played
    )
    first = played[0]
    run.add_row(
        "trade-offs",
        QUESTION,
        answer,
        _gain(first, yours, "spent_t1_t8"),
        value_label="mana spent T1-8, your deck with "
        f"{health.WAY_NAMES[first['way']].lower()} minus your deck",
        details=sim_rows.TradeOffsDetails(
            standard=standard, yours=yours, ways=played
        ),
    )


def _gain(
    trade: sim_rows.TradeOff, yours: sim_rows.GameStats, key: sim_rows.StatKey
) -> float:
    """Returns how much more of a number the changed deck has."""
    return trade["result"][key] - yours[key]


def _needs(deck: classify.Profile) -> str:
    """Says why no way can be tried, or ""."""
    if ways(deck["curve"]):
        return ""
    return "your deck has no cheap or pricey spells to swap"


QUESTION = "What do you gain and give up with bigger spells, or cheaper ones?"
TRADE_OFFS = sim_run.Question(
    "trade-offs",
    QUESTION,
    _run_trade_offs,
    # The plan's games, so "your deck now" has the same numbers in both.
    share=plans.SHARE,
    needs=_needs,
)
