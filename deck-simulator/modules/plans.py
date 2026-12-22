"""The plan: the few card changes that bring your deck closest to healthy.

Every plan of up to 4 card changes the deck can make is played whole, on the
same shuffles as your deck, and judged by health.shortfall: how far the
deck's five vital signs are past healthy, next to the typical deck with your
commander.

Typical use:

    moves = plans.moves(run, sim)
    for steps in plans.combinations(moves):
        changes = plans.changes(run, sim, steps)
"""

import itertools

from modules import health, sim_rows, sim_run, whole_deck

# The plan tries each change with this many cards, and two changes of
# PLAN_PAIR cards each together; it lists this many plans, and calls one
# worth making when it closes this much of the shortfall (health.shortfall).
PLAN_SIZES = (2, 4)
PLAN_PAIR = 2
SHOWN_PLANS = 3
PLAN_WORTH = 0.3
# A spell this expensive or more is one the plan may cut for a cheap one.
PRICEY = 5
# A spell this cheap or less is one it may cut for a big one, played as a
# spell that costs BIG mana.
CHEAP = 3
BIG = 6
# The plan plays this share of the games (see sim_run.Question.share).
SHARE = 4
# A change the plan may make: what goes, and what comes in.
Move = tuple[sim_rows.Cut, sim_rows.AddKind]


def moves(run: sim_run.SimRun, sim: sim_run.SimModule) -> list[Move]:
    """Returns the changes the plan may make, each one card at a time.

    Only changes the deck can make are listed: a cut the deck has cards
    for, green ramp in a green deck.
    """
    deck = run.deck
    spells = {cost: n for cost, n in (run.spell_curve or {}).items() if n}
    ramp = {kind: n for kind, n in run.ramp_counts(sim).items() if n}
    ramp.pop(sim.SOL, None)
    cuts: dict[str, sim_rows.Cut] = {}
    # The engine's tapped lands and fetches are separate groups; a land cut
    # takes a plain untapped land.
    if deck["lands"] > deck["tapped"] + deck["fetches"]:
        cuts["land"] = {"what": "land"}
    if deck["tapped"] >= PLAN_PAIR:
        cuts["tapped"] = {"what": "tapped"}
    if ramp:
        kind = max(ramp, key=lambda kind: (sim.COST[kind], ramp[kind]))
        cuts["ramp"] = {"what": "ramp", "kind": kind}
    if spells:
        by_count = sorted(spells, key=lambda mv: (-spells[mv], mv))
        cuts["common"] = {"what": "spell", "cost": by_count[0]}
        cheap = [mv for mv in by_count if mv <= CHEAP]
        if cheap:
            cuts["cheap"] = {"what": "spell", "cost": cheap[0]}
        priciest = max(spells)
        if priciest >= PRICEY:
            cuts["priciest"] = {"what": "spell", "cost": priciest}
    green = "G" in (deck.get("colors") or "")
    pairs: list[tuple[str, sim_rows.AddKind]] = [
        ("land", "draw2"),
        ("land", "engine"),
        ("ramp", "engine"),
        ("common", "engine"),
        ("priciest", "spell"),
        ("tapped", "lands"),
        ("common", "lands"),
        ("common", "rock"),
        ("cheap", "big"),
        ("ramp", "big"),
    ]
    if green:
        pairs.append(("common", "dork"))
    return [(cuts[cut], add) for cut, add in pairs if cut in cuts]


def changes(
    run: sim_run.SimRun, sim: sim_run.SimModule, steps: list[sim_rows.Step]
) -> whole_deck.Changes | None:
    """Returns the deck's changes for a plan, or None if it can't be made.

    Args:
        run: The run.
        sim: The curve engine.
        steps: The plan's steps (from combinations).
    """
    deck = run.deck
    lands, tapped = deck["lands"], deck["tapped"]
    curve = dict(run.spell_curve or {})
    ramp, draw = run.ramp_counts(sim), run.draw_counts(sim)
    for step in steps:
        cut, add, count = step["cut"], step["add"], step["count"]
        if cut["what"] == "tapped":
            # A tapped land swapped for an untapped one.
            tapped -= count
            continue
        if cut["what"] == "land":
            lands -= count
        elif cut["what"] == "ramp":
            ramp[cut["kind"]] -= count
        else:
            curve[cut["cost"]] = curve.get(cut["cost"], 0) - count
        if add == "lands":
            lands += count
        elif add in ("spell", "big"):
            cost = BIG if add == "big" else 2
            curve[cost] = curve.get(cost, 0) + count
        elif add in ramp:
            ramp[add] += count
        else:
            draw[add] += count
    too_few = (
        min([*curve.values(), *ramp.values(), 0]) < 0
        or tapped < 0
        or lands < tapped + deck["fetches"]
    )
    if too_few:
        return None
    return {
        "lands": lands,
        "tapped": tapped,
        "curve": curve,
        "ramp": ramp,
        "draw": draw,
    }


def combinations(possible: list[Move]) -> list[list[sim_rows.Step]]:
    """Returns every plan to try: each move alone, and every two together."""
    plans = [[_step(move, size)] for move in possible for size in PLAN_SIZES]
    for first, second in itertools.combinations(possible, 2):
        # Cutting a land to add a land undoes itself, and so does cutting big
        # spells to add big ones.
        undoes = (
            (first[1] == "lands" and second[0]["what"] == "land")
            or (second[1] == "lands" and first[0]["what"] == "land")
            or {first[1], second[1]} == {"spell", "big"}
        )
        if not undoes:
            plans.append([_step(first, PLAN_PAIR), _step(second, PLAN_PAIR)])
    return plans


def _step(move: Move, count: int) -> sim_rows.Step:
    """Returns a move made with this many cards."""
    return {"cut": move[0], "add": move[1], "count": count}


def _run_plan(run: sim_run.SimRun) -> None:
    """The few changes that bring the deck's vital signs closest to healthy.

    Every plan from combinations() is played whole, same shuffles as your
    deck, and judged by health.shortfall against the videos' typical deck
    with your commander. The value is how much of the shortfall the best
    plan closes; like best-change, picking the best of many adds a little
    luck to it.

    A plan that adds big spells must also spend at least as much mana by
    turn 8 as your deck does: a hand that's never empty because you can't
    cast what's in it isn't an improvement.
    """
    sim = run.load("curve", "curve")
    standard = whole_deck.play_typical(run, sim)
    yours = whole_deck.play(run, sim)
    shortfall = health.shortfall(yours, standard)
    tried: list[sim_rows.Plan] = []
    stuck = 0
    for steps in combinations(moves(run, sim)):
        changed = changes(run, sim, steps)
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
                "shortfall": health.shortfall(result, standard),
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
    best = tried[:SHOWN_PLANS]
    gain = shortfall - best[0]["shortfall"] if best else 0.0
    healthy = sum(
        health.status(sign, yours[sign.key], standard[sign.key])
        == health.HEALTHY
        for sign in health.SIGNS
    )
    answer = (
        f"your deck: {healthy} of {len(health.SIGNS)} vital signs healthy "
        f"(shortfall {shortfall:.2f}); "
        + "; ".join(
            " and ".join(
                f"cut {step['count']} {cut_name(step['cut'])} for {step['add']}"
                for step in plan["steps"]
            )
            + f": shortfall {plan['shortfall']:.2f}"
            for plan in best
        )
        + f" ({len(tried) + stuck} plans tried)"
    )
    run.add_row(
        "plan",
        "What few changes make your deck healthiest (its vital signs next "
        "to the videos' typical deck)?",
        answer,
        gain,
        value_label="shortfall from healthy, your deck minus the best plan",
        details=sim_rows.PlanDetails(
            standard=standard,
            yours=yours,
            shortfall=shortfall,
            worth=PLAN_WORTH,
            most_cards=max(*PLAN_SIZES, 2 * PLAN_PAIR),
            plans=best,
            tried=len(tried) + stuck,
        ),
    )


def gets_stuck(
    steps: list[sim_rows.Step],
    result: sim_rows.GameStats,
    yours: sim_rows.GameStats,
) -> bool:
    """Says whether a plan's big spells sit in hand, too pricey to cast."""
    return (
        any(step["add"] == "big" for step in steps)
        and result["spent_t1_t8"] < yours["spent_t1_t8"]
    )


def cut_name(cut: sim_rows.Cut) -> str:
    """Names a plan's cut in the text report: "land", "rock", "3-drop"."""
    if cut["what"] == "spell":
        return f"{cut['cost']}-drop"
    if cut["what"] == "ramp":
        return str(cut["kind"])
    return "tapped land" if cut["what"] == "tapped" else "land"


PLAN = sim_run.Question(
    "plan",
    "What few changes make your deck healthiest?",
    _run_plan,
    share=SHARE,
)
