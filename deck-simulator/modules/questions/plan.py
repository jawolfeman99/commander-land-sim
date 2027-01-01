"""plan: which few card changes bring your deck closest to healthy?

Every plan of up to 4 card changes the deck can make is played whole, on the
same shuffles as your deck, and judged by health.shortfall: how far the deck's
five vital signs are past healthy, next to the typical deck with your
commander. The value is how much of the shortfall the best plan closes; like
best-change, picking the best of many adds a little luck to it.

A plan that adds big spells must also spend at least as much mana by turn 8 as
your deck does: a hand that's never empty because you can't cast what's in it
isn't an improvement. If your commander has an ability that needs a lot of
mana, no plan cuts lands or ramp.

A question's calls mustn't depend on their results (see sim_run), so it plays
every plan and picks at the end.
"""

import collections
import html
import itertools
from typing import TypedDict

from modules import (
    card_changes,
    classify,
    deck_results,
    health,
    page_shell,
    question,
    rule_check,
    sim_rows,
    sim_run,
    sim_tables,
    whole_deck,
    wording,
)
from modules.questions import colors, trade_offs

# Each change is tried with this many cards, and two changes of PAIR cards
# each together. The answer lists this many plans, and calls one worth making
# when it closes this much of the shortfall (health.shortfall), or all of a
# smaller one.
SIZES = (2, 4)
PAIR = 2
SHOWN = 3
WORTH = 0.3
# A change a plan may make: what goes, and what comes in.
Move = tuple[card_changes.Cut, card_changes.AddKind]


class Plan(TypedDict):
    """A plan the sims played.

    Attributes:
        steps: Its changes.
        cards: How many cards it changes.
        shortfall: How far from healthy it leaves the deck
            (health.shortfall).
        result: How the changed deck plays.
    """

    steps: list[card_changes.Step]
    cards: int
    shortfall: float
    result: sim_rows.GameStats


class _KeptLater(TypedDict, total=False):
    """What results saved before January 2027 don't say.

    Attributes:
        no_ramp: Whether your deck has no ramp, so none can be cut.
    """

    no_ramp: bool


class Details(_KeptLater):
    """The plans that bring the deck closest to healthy.

    Attributes:
        standard: How the typical deck plays.
        yours: How your deck plays.
        shortfall: How far from healthy your deck is.
        worth: How much of it a plan must close to be recommended, unless it
            closes all of it.
        most_cards: The most cards any plan changes.
        plans: The best few, best first.
        tried: How many were played.
    """

    standard: sim_rows.GameStats
    yours: sim_rows.GameStats
    shortfall: float
    worth: float
    most_cards: int
    plans: list[Plan]
    tried: int


def moves(run: sim_run.SimRun, sim: sim_run.SimModule) -> list[Move]:
    """Returns the changes a plan may make, each one card at a time.

    Only changes the deck can make are listed: a cut the deck has cards
    for, green ramp in a green deck.
    """
    deck = run.deck
    ramp = {kind: n for kind, n in run.ramp_counts(sim).items() if n}
    ramp.pop(sim.SOL, None)
    cuts: dict[str, card_changes.Cut] = {}
    needs_mana = card_changes.needs_mana(deck)
    if card_changes.plain_lands(deck) > 0 and not needs_mana:
        cuts["land"] = {"what": "land"}
    # A commander that has them enter untapped does this swap's work.
    if deck["tapped"] >= PAIR and "commander_untaps" not in deck:
        cuts["tapped"] = {"what": "tapped"}
    if ramp and not needs_mana:
        kind = max(ramp, key=lambda kind: (sim.COST[kind], ramp[kind]))
        cuts["ramp"] = {"what": "ramp", "kind": kind}
    for name, costs in (
        ("common", card_changes.common_costs(deck["curve"])),
        ("cheap", card_changes.cheap_costs(deck["curve"])),
        ("priciest", card_changes.pricey_costs(deck["curve"])),
    ):
        if costs:
            cuts[name] = {"what": "spell", "cost": costs[0]}
    pairs: list[tuple[str, card_changes.AddKind]] = [
        # Card draw goes in for spells where lands have to stay.
        ("land" if "land" in cuts else "common", "draw2"),
        ("land", "engine"),
        ("ramp", "engine"),
        ("common", "engine"),
        ("priciest", "spell"),
        ("tapped", "lands"),
        ("common", "lands"),
        ("common", "rock"),
        ("cheap", "big"),
        ("ramp", "big"),
        ("common", "dork"),
    ]
    return [
        (cuts[cut], add)
        for cut, add in pairs
        if cut in cuts and card_changes.fits_colors(add, deck)
    ]


def combinations(possible: list[Move]) -> list[list[card_changes.Step]]:
    """Returns every plan to try: each move alone, and every two together."""
    plans = [[_step(move, size)] for move in possible for size in SIZES]
    for first, second in itertools.combinations(possible, 2):
        together = _together(first, second)
        if together and together not in plans:
            plans.append(together)
    return plans


def _together(first: Move, second: Move) -> list[card_changes.Step]:
    """Returns two moves made at once, or [] if that makes no sense.

    Two that meet are one: 8-mana spells for 2-mana ones, and 2-mana spells
    for lands, is 8-mana spells for lands.
    """
    # Cutting big spells to add big ones.
    if {first[1], second[1]} == {"spell", "big"}:
        return []
    for (cut, middle), (next_cut, add) in (first, second), (second, first):
        if card_changes.adds_back(middle, next_cut):
            # A tapped land can only be swapped for an untapped one.
            if cut["what"] == "tapped" or card_changes.adds_back(add, cut):
                return []
            return [_step((cut, add), PAIR)]
    return [_step(first, PAIR), _step(second, PAIR)]


def _step(move: Move, count: int) -> card_changes.Step:
    """Returns a move made with this many cards."""
    return {"cut": move[0], "add": move[1], "count": count}


def gets_stuck(
    steps: list[card_changes.Step],
    result: sim_rows.GameStats,
    yours: sim_rows.GameStats,
) -> bool:
    """Says whether a plan's big spells sit in hand, too pricey to cast."""
    return (
        any(step["add"] == "big" for step in steps)
        and result["spent_t1_t8"] < yours["spent_t1_t8"]
    )


def _ask(run: sim_run.SimRun) -> question.Answer[Details]:
    """Plays every plan from combinations(), and picks the healthiest."""
    sim = run.load("curve", "curve")
    standard = whole_deck.play_typical(run, sim)
    yours = whole_deck.play(run, sim)
    shortfall = health.shortfall(yours, standard)
    tried: list[Plan] = []
    stuck = 0
    for steps in combinations(moves(run, sim)):
        changed = card_changes.changes(run, sim, steps)
        if changed is None:
            continue
        result = whole_deck.play(run, sim, changed)
        if gets_stuck(steps, result, yours):
            stuck += 1
            continue
        tried.append(
            {
                "steps": steps,
                "cards": sum(step["count"] for step in steps),
                "shortfall": health.shortfall(result, standard, yours),
                "result": result,
            }
        )
    # The healthiest plan; of plans about as healthy, the fewest cards.
    tried.sort(
        key=lambda plan: (
            round(plan["shortfall"], 1),
            plan["cards"],
            -plan["result"]["spent_t1_t8"],
        )
    )
    best = tried[:SHOWN]
    healthy = sum(not seen.off for seen in health.compare([yours], standard))
    return question.Answer(
        f"your deck: {healthy} of {len(health.SIGNS)} vital signs healthy "
        f"(shortfall {shortfall:.2f}); "
        + "; ".join(
            f"{card_changes.steps_name(plan['steps'])}: shortfall "
            f"{plan['shortfall']:.2f}"
            for plan in best
        )
        + f" ({len(tried) + stuck} plans tried)",
        value=shortfall - best[0]["shortfall"] if best else 0.0,
        value_label="shortfall from healthy, your deck minus the best plan",
        details=Details(
            standard=standard,
            yours=yours,
            shortfall=shortfall,
            worth=WORTH,
            most_cards=max(*SIZES, 2 * PAIR),
            plans=best,
            tried=len(tried) + stuck,
            no_ramp=not run.deck["ramp"],
        ),
        question="What few changes make your deck healthiest (its vital signs "
        "next to the videos' typical deck)?",
    )


def _tables(details: Details) -> list[sim_tables.Table]:
    """The best plans, and the vital signs each one leaves."""
    changes = []
    for number, best in enumerate(details["plans"], start=1):
        swaps = card_changes.short_steps(best["steps"])
        changes.append([f"Plan {number}", f"Swap {swaps}"])
    decks = [
        ("Your deck now", details["yours"]),
        *(
            (name, best["result"])
            for (name, _), best in zip(changes, details["plans"], strict=True)
        ),
        ("Benchmark deck", details["standard"]),
    ]
    return [
        sim_tables.Table(["Plan", "What it changes"], changes, words=True),
        sim_tables.signs(decks, details["standard"]),
    ]


def _worth_making(details: Details, tried: Plan) -> bool:
    """Tells whether a plan helps enough to recommend.

    One that leaves every sign healthy does, however little was off: a deck
    just past one green limit has a shortfall under what's worth closing.
    """
    closes = details["shortfall"] - tried["shortfall"]
    return closes >= details["worth"] or (closes > 0 and not tried["shortfall"])


def recommended(rows: sim_rows.Rows) -> Plan | None:
    """Returns the plan worth making, or None if none helps enough."""
    details = QUESTION.details_in(rows)
    if not details or not details["plans"]:
        return None
    best = details["plans"][0]
    return best if _worth_making(details, best) else None


def as_good(details: Details, best: Plan) -> list[Plan]:
    """Returns the other plans that work about as well as the best one."""
    return [
        each
        for each in details["plans"]
        if each is not best
        and _worth_making(details, each)
        and each["shortfall"] - best["shortfall"] < details["worth"]
    ]


def planned(rows: sim_rows.Rows) -> collections.Counter[health.Part]:
    """Counts the cards the plan adds to each part of the deck, or cuts."""
    best = recommended(rows)
    return card_changes.moves(best["steps"] if best else [])


def missing(rows: sim_rows.Rows) -> list[health.Part]:
    """Names the parts the deck has none of, for health.compare."""
    details = QUESTION.details_in(rows)
    return ["ramp"] if details and details.get("no_ramp") else []


def cuts_ramp(rows: sim_rows.Rows) -> str:
    """Says that the plan cuts ramp all the same, or ""."""
    cut = -planned(rows)["ramp"]
    if cut <= 0:
        return ""
    return (
        f" The plan still cuts {wording.plural(cut, 'ramp card')}, to help "
        "another vital sign."
    )


# What most advice outside the plan goes by.
BY_MANA = "the mana you spend"


def other_way(
    rows: sim_rows.Rows, asked: health.Moves, goes_by: str = BY_MANA
) -> str:
    """Says why the plan or a vital sign goes against some advice, or "".

    Args:
        rows: Each sim's row; without the plan's, there's nothing to say.
        asked: What the advice changes.
        goes_by: What the advice goes by, in words.
    """
    details = QUESTION.details_in(rows)
    if not details:
        return ""
    change = card_changes.opposite(planned(rows), asked)
    if change:
        # The Ur-Dragon's deck was told to add four 2-mana spells, and to cut
        # two for lands.
        return (
            f" The plan {change} instead: it goes by your vital signs, and "
            f"this by {goes_by}. Make one change or the other, then check the "
            "deck again."
        )
    best = recommended(rows)
    # Tiamat's deck was told to try 41 lands instead of 38, and that a plan
    # with two fewer works about as well.
    for other in as_good(details, best) if best else []:
        change = card_changes.opposite(
            card_changes.moves(other["steps"]), asked, ending=""
        )
        if change:
            return (
                f" Some of the other changes listed under the plan {change} "
                "instead: they go by your vital signs, and this by "
                f"{goes_by}."
            )
    signs = health.compare(
        [details["yours"]], details["standard"], planned(rows), missing(rows)
    )
    for seen in signs:
        for remedy in seen.remedies:
            if remedy.undone_by(asked):
                return (
                    f" {seen.sign.name}, one of your vital signs, usually "
                    f"asks for {remedy.words} instead: this goes by "
                    f"{goes_by}. Make one change, then check the deck again."
                )
    return ""


def section(found: deck_results.DeckResults) -> list[str]:
    """Returns the tested plan, step by step, or why there isn't one."""
    details = QUESTION.details_in(found.by_folder)
    if not details:
        return []
    best = recommended(found.by_folder)
    if not details["tried"]:
        return [
            "<p>The sims couldn't try any changes on this deck, so there's "
            "no plan. The bars above say what usually helps.</p>"
        ]
    if best is None:
        return [_no_plan(details, found)]
    yours, benchmark = details["yours"], details["standard"]
    better, worse = trade_offs.trade_words(yours, best["result"], benchmark)
    gains, costs = (
        html.escape("; ".join(words) or "nothing much")
        for words in (better, worse)
    )
    return [
        '<ol class="plan">',
        *(
            f"<li>{html.escape(_step_words(steps, found))}</li>"
            for steps in _merged(best["steps"])
        ),
        "</ol>",
        f"<p><strong>You gain:</strong> {gains}.<br>"
        f"<strong>You give up:</strong> {costs}.</p>",
        '<p class="note">The sims see a card\u2019s cost and kind, not what '
        "it does in your games, so pick the cards to cut yourself: keep "
        "the ones your deck is built around.</p>",
        *_numbers(details, best),
    ]


def _numbers(details: Details, best: Plan) -> list[str]:
    """Returns the plan's numbers, and the plans about as good, folded up."""
    decks = [
        ("Your deck now", details["yours"]),
        ("With the plan", best["result"]),
        ("Benchmark deck", details["standard"]),
    ]
    parts = [
        '<details class="numbers"><summary>Show the numbers, and other '
        "changes that work</summary>",
        f"<p>The sims tried {details['tried']} small changes to your deck (up "
        f"to {details['most_cards']} cards each) and played every one. This "
        "one brought your vital signs closest to healthy.</p>",
        page_shell.sim_table(sim_tables.signs(decks, details["standard"])),
    ]
    if others := as_good(details, best):
        parts.append(
            "<p>Other changes that work about as well: "
            + "; ".join(
                html.escape(card_changes.short_steps(p["steps"]))
                for p in others
            )
            + ".</p>"
        )
    return [*parts, "</details>"]


def size_first(checked: rule_check.RuleCheck, has_plan: bool) -> list[str]:
    """Returns the step before the plan: get the deck to 100 cards."""
    if not checked.extra:
        return []
    cards = wording.plural(abs(checked.extra), "card")
    step = f"cut {cards}" if checked.extra > 0 else f"add {cards}"
    swaps = (
        " The change below swaps one card for another, so they won't fix that."
        if has_plan
        else ""
    )
    return [
        f"<p><strong>First, {step}</strong> to get to "
        f"{rule_check.DECK_SIZE}: your list has {checked.size}.{swaps}</p>"
    ]


def _no_plan(details: Details, found: deck_results.DeckResults) -> str:
    """Says why no plan is recommended."""
    signs = health.compare([details["yours"]], details["standard"])
    if not any(seen.off for seen in signs):
        nothing = "Nothing else" if found.checked.extra else "Nothing"
        if colors.to_fix(found.by_folder):
            nothing += " but your colors (see Your colors, under The details)"
        return (
            f"<p>{nothing}: every vital sign is healthy. Of "
            f"{details['tried']} small changes the sims tried, none "
            "made your deck clearly smoother.</p>"
        )
    return (
        f"<p>The sims tried {details['tried']} changes of up to "
        f"{details['most_cards']} cards, and none helped enough to "
        "recommend. What's off may come from cards the sims can't see "
        '(see <a href="#checks">Card checks</a>), or need a bigger '
        "rebuild. The bars above say what usually helps.</p>"
    )


def _merged(steps: list[card_changes.Step]) -> list[list[card_changes.Step]]:
    """Groups a plan's steps by what they cut, so each cut is said once."""
    groups: dict[str, list[card_changes.Step]] = {}
    for step in steps:
        key = repr(sorted(step["cut"].items()))
        groups.setdefault(key, []).append(step)
    return list(groups.values())


def _step_words(
    steps: list[card_changes.Step], found: deck_results.DeckResults
) -> str:
    """Says one cut of a plan with real card names, and what replaces it.

    Args:
        steps: The plan's steps that cut the same cards (see _merged).
        found: The check, for the cards' names and the deck's colors.
    """
    cut = steps[0]["cut"]
    count = sum(step["count"] for step in steps)
    gone = card_changes.cut_words(
        cut, count, found.entries, found.checked.must_go
    )
    colors = found.profile.get("colors", "")
    if cut["what"] == "tapped":
        like = "basic lands"
        if len(colors) > 1:
            like = f"ones that make two or more of your colors, or {like}"
        return f"Swap {gone} for lands that come in untapped, like {like}."
    have = {str(entry["name"]).lower() for entry in found.entries}
    added = [
        card_changes.add_words(
            step["add"],
            step["count"],
            classify.new_card_colors(found.profile),
            have,
        )
        for step in steps
    ]
    return (
        f"Cut {gone}. In {'its' if count == 1 else 'their'} place, add "
        + "; and ".join(added)
        + "."
    )


QUESTION = question.Question(
    folder="plan",
    text="What few changes make your deck healthiest?",
    topic="Your whole deck",
    shape=Details,
    ask=_ask,
    tables=_tables,
    shows_value=False,
)
