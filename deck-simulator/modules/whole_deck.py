"""The questions that play your whole deck as it is, on the curve engine.

your-deck plays it next to the videos' typical deck, land-sweep with 3 fewer
to 3 more lands, and best-change with every one-card swap in ADDS. plans.py
plays bigger changes the same way.

Typical use:

    sim = run.load("curve", "curve")
    yours = whole_deck.play(run, sim)
    one_more_land = whole_deck.play(run, sim, {"lands": 38})
"""

from typing import Any, TypedDict

from modules import classify, sim_rows, sim_run

# The videos' typical deck that your-deck plays yours against: lands, ramp
# and draw (the videos' mix of each, and their curve), and what that makes its
# spells cost on average.
TYPICAL: sim_rows.TypicalDeck = {
    "lands": 36,
    "ramp": 8,
    "draw": 10,
    "avg": 3.17,
}
# land-sweep tries this many lands fewer and more than the deck has.
SWEEP = 3
# best-change swaps one card out for one in. Cuts: a basic land, your
# priciest spell or a spell of your most common cost. Adds: (label, what it
# does to the deck: "lands", or a ramp or draw kind of curve.py).
ADDS = [
    ("a land", "lands"),
    ("a 2-mana rock", "rock"),
    ("a 1-mana mana creature", "dork"),
    ("a land ramp spell (Rampant Growth)", "growth"),
    ("a draw-two spell", "draw2"),
    ("a draw engine", "engine"),
]
# best-change lists this many of the best swaps, each gaining at least this
# much mana by turn 8 (less shows as +0.0).
SHOWN_CHANGES = 3
SMALLEST_GAIN = 0.05


class Changes(TypedDict, total=False):
    """What a changed deck plays instead of your deck's own.

    Attributes:
        lands: Its land count.
        tapped: How many of them enter tapped.
        curve: Its other spells, {mana value: count}.
        ramp: Its ramp, {the engine's kind: count}.
        draw: Its draw, the same way.
    """

    lands: int
    tapped: int
    curve: dict[int, int]
    ramp: dict[Any, int]
    draw: dict[Any, int]


def play(
    run: sim_run.SimRun, sim: sim_run.SimModule, changes: Changes | None = None
) -> sim_rows.GameStats:
    """Plays the deck itself on the curve engine, tapped lands and all.

    Args:
        run: The run.
        sim: The curve engine (run.load("curve", "curve")).
        changes: What to play instead of the deck's own cards.

    Returns:
        How the deck plays.
    """
    deck = run.deck
    options: dict[str, Any] = {
        "lands": deck["lands"],
        "ramp": run.ramp_counts(sim),
        "draw": run.draw_counts(sim),
        "curve": run.spell_curve,
        "commander": deck["commander"],
        "games": run.games,
        "tapped": deck["tapped"],
        "fetches": deck["fetches"],
        "random_search": True,
        "cmdr_ability": run.cmdr_ability,
        "mana_budget": True,
    }
    options.update(changes or {})
    return _stats(sim.deck_test(**options))


def _stats(result: dict[str, Any]) -> sim_rows.GameStats:
    """Reads a game summary, and adds up idle_t2_t4 from its turns.

    That's the share of turns 2-4 in which nothing is cast. Ramp, card
    draw and the commander count, unlike no_spell_t1_t4, which
    counts only the deck's other spells.
    """
    turns = [result[f"idle_t{turn}"] for turn in (2, 3, 4)]
    return sim_rows.game_stats(
        {**result, "idle_t2_t4": sum(turns) / len(turns)}
    )


def play_typical(
    run: sim_run.SimRun, sim: sim_run.SimModule
) -> sim_rows.GameStats:
    """Plays the videos' typical deck with your commander, same shuffles."""
    return _stats(
        sim.deck_test(
            lands=TYPICAL["lands"],
            ramp=sim.ramp_mix(TYPICAL["ramp"]),
            draw=sim.draw_mix(TYPICAL["draw"]),
            commander=run.deck["commander"],
            games=run.games,
            random_search=True,
            cmdr_ability=run.cmdr_ability,
            mana_budget=True,
        )
    )


def _run_your_deck(run: sim_run.SimRun) -> None:
    """Your whole deck against the videos' typical deck, same shuffles."""
    sim = run.load("curve", "curve")
    yours = play(run, sim)
    typical = play_typical(run, sim)
    stats: list[tuple[str, sim_rows.StatKey, str]] = [
        ("commander on turn", "cmdr_turn", "{:.2f}"),
        ("no spell T1-4", "no_spell_t1_t4", "{:.0%}"),
        ("on 2 lands T4", "stuck_t4", "{:.0%}"),
        ("missed land drops T1-6", "missed_t1_t6", "{:.2f}"),
        ("mana spent T1-8", "spent_t1_t8", "{:.1f}"),
        ("T1-12", "spent_t1_t12", "{:.1f}"),
        ("mana unused T1-8", "wasted_t1_t8", "{:.1f}"),
        ("empty hand T8", "empty_t8", "{:.0%}"),
        ("mulligans", "mulls", "{:.2f}"),
    ]
    run.add_row(
        "your-deck",
        f"Your whole deck, next to the videos' typical deck "
        f"({TYPICAL['lands']} lands, {TYPICAL['ramp']} ramp, "
        f"{TYPICAL['draw']} draw)",
        "yours / typical: "
        + "; ".join(
            f"{label} {spec.format(yours[key])} / {spec.format(typical[key])}"
            for label, key, spec in stats
        ),
        yours["spent_t1_t8"] - typical["spent_t1_t8"],
        value_label="mana spent T1-8, your deck minus the typical deck",
        details=sim_rows.YourDeckDetails(
            yours=yours, typical=typical, typical_deck=TYPICAL
        ),
    )


YOUR_DECK = sim_run.Question(
    "your-deck",
    "Your whole deck, next to the videos' typical deck",
    _run_your_deck,
)


def _run_land_sweep(run: sim_run.SimRun) -> None:
    """Your deck with 3 fewer to 3 more lands, swapped for spells.

    Lands are swapped for spells of the deck's most common cost (the
    cheapest, on a tie). A change that would leave fewer spells of that cost
    than none, or fewer lands than its tapped lands and fetches, is skipped.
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
        by_land_count[deck["lands"] + change] = play(
            run, sim, {"lands": deck["lands"] + change, "curve": changed}
        )
    best = max(
        by_land_count, key=lambda lands: by_land_count[lands]["spent_t1_t8"]
    )
    run.add_row(
        "land-sweep",
        f"Your deck with {SWEEP} fewer to {SWEEP} more lands (swapped for "
        f"{cost}-drops)",
        "  ".join(
            f"{lands}{'*' if lands == deck['lands'] else ''} lands: spent "
            f"T1-8 {result['spent_t1_t8']:.1f}, T1-12 "
            f"{result['spent_t1_t12']:.1f}, on 2 lands T4 "
            f"{result['stuck_t4']:.0%}, missed drops T1-6 "
            f"{result['missed_t1_t6']:.2f};"
            for lands, result in sorted(by_land_count.items())
        )
        + f" (* your deck; most mana by turn 8: {best} lands)",
        by_land_count[best]["spent_t1_t8"]
        - by_land_count[deck["lands"]]["spent_t1_t8"],
        value_label="mana spent T1-8, the best land count minus yours",
        details=sim_rows.LandSweepDetails(
            lands=deck["lands"],
            best=best,
            cost=cost,
            by_lands=by_land_count,
        ),
    )


def _needs_spells(deck: classify.Profile) -> str:
    """Says why the land sweep can't run: it swaps spells for lands."""
    if deck["curve"]:
        return ""
    return "your deck has no spells besides ramp and draw to swap for lands"


LAND_SWEEP = sim_run.Question(
    "land-sweep",
    "Your deck with 3 fewer to 3 more lands",
    _run_land_sweep,
    needs=_needs_spells,
)


def cuts(run: sim_run.SimRun) -> list[tuple[str, str, int]]:
    """Returns the cards best-change may cut: (label, "land" or "spell", cost).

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
) -> Changes | None:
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


def _run_best_change(run: sim_run.SimRun) -> None:
    """The one-card swap that spends the most mana by turn 8.

    Every cut in cuts() against every add in ADDS, each played whole (tapped
    lands and all) with the same seed as your deck. The value is the best
    swap's gain; picking the best of many adds a little luck to it, so a
    gain inside its margin of error isn't one to act on.
    """
    sim = run.load("curve", "curve")
    yours = play(run, sim)
    gains = []
    for cut in cuts(run):
        for label, add in ADDS:
            changes = _swapped(run, sim, cut, add)
            if changes is None:
                continue
            result = play(run, sim, changes)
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
    run.add_row(
        "best-change",
        "What one card swap helps your deck most (mana spent by turn 8)?",
        answer,
        gains[0][0] if gains else 0.0,
        value_label="mana spent T1-8, the best swap minus your deck",
        details=sim_rows.BestChangeDetails(
            yours=yours["spent_t1_t8"],
            smallest_gain=SMALLEST_GAIN,
            swaps=[
                {"swap": swap, "t8": t8, "t12": t12} for t8, t12, swap in gains
            ],
        ),
    )


BEST_CHANGE = sim_run.Question(
    "best-change",
    "What one card swap helps your deck most?",
    _run_best_change,
)
