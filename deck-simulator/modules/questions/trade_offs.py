"""trade-offs: what do you gain and give up with bigger spells, or cheaper ones?

The plan looks for a healthier deck. A healthy one can still be pushed on
purpose: a slower start for more to do late, or the other way around. This
question swaps SWAP cards of your deck each way, plays every version on the
same shuffles as the plan, and leaves the choice to you: the report's "Room to
play with". The value is the mana the first way gains by turn 8.
"""

import html
from typing import Literal, TypedDict

from modules import (
    abilities,
    card_changes,
    classify,
    deck_results,
    health,
    page_shell,
    question,
    sim_rows,
    sim_run,
    sim_tables,
    whole_deck,
)

# Each way swaps this many cards, or as many as the deck has for it if that's
# at least MIN_SWAP.
SWAP = 4
MIN_SWAP = 2
# The ways a deck is changed.
Way = Literal["bigger", "cheaper", "lands"]
# What each is called, and why you'd do it.
WAY_NAMES: dict[Way, str] = {
    "bigger": "Bigger spells",
    "cheaper": "Cheaper spells",
    "lands": "More lands",
}
WAY_REASONS: dict[Way, str] = {
    "bigger": "to do more in the late game",
    "cheaper": "to get going faster",
    "lands": "to make your land drops",
}
# Mana spent, where more is better: (which number, what it's called, the
# least change worth naming).
SPENT: list[tuple[Literal["spent_t1_t8", "spent_t1_t12"], str, float]] = [
    ("spent_t1_t8", "Mana spent by turn 8", 0.3),
    ("spent_t1_t12", "Mana spent by turn 12", 0.5),
]
# Each status as the color the page shows it in.
COLORS = {
    health.HEALTHY: "green",
    health.WATCH: "yellow",
    health.WORK: "red",
}
# A sign has room if it's at least this share of its healthy margin away from
# turning yellow.
ROOM = 0.5


class TradeOff(TypedDict):
    """Your deck changed one way: the swaps, and how it then plays."""

    way: Way
    steps: list[card_changes.Step]
    result: sim_rows.GameStats


class Details(TypedDict):
    """Your deck with bigger spells, cheaper ones or more lands.

    Attributes:
        standard: How the typical deck plays.
        yours: How your deck plays.
        ways: Your deck changed each way it can be.
    """

    standard: sim_rows.GameStats
    yours: sim_rows.GameStats
    ways: list[TradeOff]


def ways(curve: dict[int, int]) -> list[tuple[Way, list[card_changes.Step]]]:
    """Returns the ways to change a deck, each with its swaps.

    Bigger spells and more lands both go in for cheap spells, your most
    common cost first, so the two can be compared. Cheaper spells go in for
    your priciest.

    Args:
        curve: The deck's other spells, {mana value: count}.
    """
    cheap = sorted(
        (mv for mv in curve if mv <= card_changes.CHEAP),
        key=lambda mv: (-curve[mv], mv),
    )
    pricey = sorted(
        (mv for mv in curve if mv >= card_changes.PRICEY), reverse=True
    )
    wanted: list[tuple[Way, list[int], card_changes.AddKind]] = [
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
    curve: dict[int, int], costs: list[int], add: card_changes.AddKind
) -> list[card_changes.Step]:
    """Cuts up to SWAP spells of these costs, the first cost first."""
    steps: list[card_changes.Step] = []
    left = SWAP
    for cost in costs:
        count = min(curve[cost], left)
        if count > 0:
            cut: card_changes.Cut = {"what": "spell", "cost": cost}
            steps.append({"cut": cut, "add": add, "count": count})
            left -= count
    return steps


def _needs(deck: classify.Profile) -> str:
    """Says why no way can be tried, or ""."""
    if ways(deck["curve"]):
        return ""
    return "your deck has no cheap or pricey spells to swap"


def _ask(run: sim_run.SimRun) -> question.Answer[Details]:
    """Plays your deck changed each way."""
    sim = run.load("curve", "curve")
    standard = whole_deck.play_typical(run, sim)
    yours = whole_deck.play(run, sim)
    played: list[TradeOff] = [
        {
            "way": way,
            "steps": steps,
            "result": whole_deck.play(
                run, sim, card_changes.changes(run, sim, steps)
            ),
        }
        for way, steps in ways(run.spell_curve or {})
    ]
    first = played[0]
    return question.Answer(
        "; ".join(
            " and ".join(
                f"cut {step['count']} {card_changes.cut_name(step['cut'])} "
                f"for {step['add']}"
                for step in trade["steps"]
            )
            + f": mana spent T1-8 {_gain(trade, yours, 'spent_t1_t8'):+.1f}, "
            f"T1-12 {_gain(trade, yours, 'spent_t1_t12'):+.1f}, nothing cast "
            f"T2-4 {trade['result']['idle_t2_t4']:.1%} (yours "
            f"{yours['idle_t2_t4']:.1%})"
            for trade in played
        ),
        value=_gain(first, yours, "spent_t1_t8"),
        value_label="mana spent T1-8, your deck with "
        f"{WAY_NAMES[first['way']].lower()} minus your deck",
        details=Details(standard=standard, yours=yours, ways=played),
    )


def _gain(
    trade: TradeOff, yours: sim_rows.GameStats, key: sim_rows.StatKey
) -> float:
    """Returns how much more of a number the changed deck has."""
    return trade["result"][key] - yours[key]


def _tables(details: Details) -> list[sim_tables.Table]:
    """Your deck changed each way: its vital signs, and its mana."""
    decks = [
        ("Your deck now", details["yours"]),
        *(
            (WAY_NAMES[trade["way"]], trade["result"])
            for trade in details["ways"]
        ),
    ]
    spent = [
        [name, *(f"{deck[key]:.1f}" for _, deck in decks)]
        for key, name, _ in SPENT
    ]
    return [
        sim_tables.Table(
            ["Version", "What it changes"],
            [
                [
                    WAY_NAMES[trade["way"]],
                    "Swap " + card_changes.short_swaps(trade["steps"]),
                ]
                for trade in details["ways"]
            ],
            words=True,
        ),
        sim_tables.signs(decks),
        sim_tables.Table(
            ["Higher is better", *(name for name, _ in decks)], spent
        ),
    ]


def trade_words(
    before: sim_rows.GameStats,
    after: sim_rows.GameStats,
    benchmark: sim_rows.GameStats,
) -> tuple[list[str], list[str]]:
    """Says what a change to a deck makes better, and what it makes worse.

    Small changes are left out, unless one changes a sign's color.

    Args:
        before: How the deck plays.
        after: How the changed deck plays.
        benchmark: How the benchmark deck plays, for the colors.

    Returns:
        (better, worse), such as "your hand runs out less often (71% to 61%,
        red to yellow)".
    """
    better: list[str] = []
    worse: list[str] = []
    for sign in health.SIGNS:
        old, new = before[sign.key], after[sign.key]
        colors = [
            COLORS[health.status(sign, value, benchmark[sign.key])]
            for value in (old, new)
        ]
        turned = colors[0] != colors[1]
        shown = health.show(sign, old), health.show(sign, new)
        if shown[0] == shown[1]:
            continue
        if turned or abs(new - old) >= sign.notice:
            # The unit once: "5.2 to 4.6 mana", "turn 6.0 to 5.7".
            words = shown[0].removesuffix(f" {sign.unit}")
            words += f" to {shown[1].removeprefix(f'{sign.unit} ')}"
            if turned:
                words += f", {colors[0]} to {colors[1]}"
            if new < old:
                better.append(f"{sign.better} ({words})")
            else:
                worse.append(f"{sign.worse} ({words})")
    for key, name, notice in SPENT:
        old, new = before[key], after[key]
        if abs(new - old) >= notice:
            words = f"{name[0].lower()}{name[1:]} ({old:.1f} to {new:.1f})"
            if new > old:
                better.append(f"more {words}")
            else:
                worse.append(f"less {words}")
    return better, worse


def roomiest(
    yours: sim_rows.GameStats, benchmark: sim_rows.GameStats
) -> health.Sign | None:
    """Returns the sign that can get the most worse and stay healthy.

    None if every sign is near its margin, or past it.
    """

    def room(sign: health.Sign) -> float:
        """Returns how far the sign is from its margin, in margins."""
        limit = benchmark[sign.key] + sign.healthy
        return (limit - yours[sign.key]) / sign.healthy

    best = max((sign for sign in health.SIGNS if sign.afford), key=room)
    return best if room(best) >= ROOM else None


def section(found: deck_results.DeckResults) -> list[str]:
    """Returns "Room to play with": what each way to push the deck costs."""
    details = QUESTION.details_in(found.by_folder)
    if not details:
        return []
    yours, benchmark = details["yours"], details["standard"]
    parts = [
        '<h2 id="room">Room to play with</h2>',
        "<p>Yellow isn't wrong if you choose it: your deck gives up a little "
        "there, and you may like what it gets. To show the trade, the sims "
        "swapped a few of your cards each way and played every version on "
        "the same shuffles.</p>",
    ]
    room = roomiest(yours, benchmark)
    if room:
        limit = health.show(room, benchmark[room.key] + room.healthy)
        parts.append(
            f"<p>Your deck has the most room in <strong>{room.name}</strong>. "
            f"{html.escape(health.says(room, yours[room.key]))} That "
            f"stays green up to {limit}, so you can afford {room.afford}.</p>"
        )
    if any(abilities.SINK_UNUSED in note for note in found.missed):
        parts.append(
            "<p>Your commander's own ability can use spare mana, which the "
            "sims don't play, so you may want fewer bigger spells than this "
            "suggests.</p>"
        )
    parts.append('<ul class="ways">')
    for trade in details["ways"]:
        better, worse = trade_words(yours, trade["result"], benchmark)
        swaps = card_changes.short_swaps(trade["steps"])
        gains, costs = (
            html.escape("; ".join(words) or "nothing much")
            for words in (better, worse)
        )
        parts.append(
            f"<li><strong>{WAY_NAMES[trade['way']]}</strong>, "
            f"{WAY_REASONS[trade['way']]}: swap {html.escape(swaps)}.<br>"
            f"<strong>Better:</strong> {gains}.<br>"
            f"<strong>Worse:</strong> {costs}.</li>"
        )
    decks = [yours, *(trade["result"] for trade in details["ways"])]
    lines = []
    for sign in health.SIGNS:
        cells = [health.measured(sign)]
        for deck in decks:
            status = health.status(sign, deck[sign.key], benchmark[sign.key])
            icon = health.STATUS_LABELS[status][0]
            cells.append(f"{icon} {health.show(sign, deck[sign.key])}")
        lines.append(cells)
    for key, name, _ in SPENT:
        lines.append(
            [
                f"{name} (higher is better)",
                *(f"{deck[key]:.1f}" for deck in decks),
            ]
        )
    return [
        *parts,
        "</ul>",
        page_shell.table(
            [
                "",
                "Your deck now",
                *(WAY_NAMES[trade["way"]] for trade in details["ways"]),
            ],
            lines,
        ),
        '<p class="note">\u2713 healthy, ! worth a look, \u2715 needs work. '
        "The sims can't tell how strong a card is, only what it costs, so "
        "which cards to swap is up to you.</p>",
    ]


QUESTION = question.Question(
    folder="trade-offs",
    text="What do you gain and give up with bigger spells, or cheaper ones?",
    topic="Your whole deck",
    shape=Details,
    ask=_ask,
    tables=_tables,
    # The plan's games, so "your deck now" has the same numbers in both.
    share=card_changes.SHARE,
    needs=_needs,
)
