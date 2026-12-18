"""Runs a deck through every earlier sim, each asking its video's question.

The deck comes as a profile: counts of lands, ramp, draw and a spell curve
(see classify.profile). Each folder's sim is loaded from its own file, the
way it runs on its own, and has a runner here that turns the deck into that
sim's settings and its answer into one row of the report.

Typical use:

    rows = run_sims.run_all(profile, games=20000)
    rows[0]["question"], rows[0]["answer"]

Adding a sim: write a runner (a function taking a SimRun), add it to RUNNERS
and its folder to SIMS and QUESTIONS.
"""

import dataclasses
import importlib.util
import os
import sys
import types
from collections.abc import Callable, Iterable
from typing import Any

from tools import classify, scryfall

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
SIMS = [
    "landsim",
    "two-land-hand",
    "ramp",
    "card-draw",
    "curve",
    "slow-hand",
    "solring",
    "tapped",
    "five-lands",
    "bonus-01",
    "bonus-04",
    "missing-color",
]
# Each sim's question, for rows that are skipped or fail.
QUESTIONS = {
    "landsim": "How often is your mana at least the turn number?",
    "two-land-hand": "Two lands and a rock: keep or mulligan?",
    "ramp": "Is your ramp right for your commander?",
    "card-draw": "What are your draw cards worth?",
    "curve": "Your curve: one land more or less?",
    "slow-hand": "Three lands and nothing to cast before turn 4: keep?",
    "solring": "One land and Sol Ring: keep?",
    "tapped": "What do your tapped lands cost?",
    "five-lands": "Five lands and two spells: keep?",
    "bonus-01": "When does your commander come down (colors counted)?",
    "bonus-04": "Do your land-fetching lands thin the deck enough to matter?",
    "missing-color": "Three lands of one color, none of your other: keep?",
}
# The sample hand each hand sim deals: (lands, other cards) it takes from the
# deck.
HANDS = {
    "two-land-hand": (2, 5),
    "slow-hand": (3, 4),
    "solring": (1, 6),
    "five-lands": (5, 2),
    "missing-color": (3, 4),
}


def load(folder: str, module_name: str) -> types.ModuleType:
    """Imports <folder>/<module_name>.py once, with its folder on the path.

    Args:
        folder: The episode folder, relative to the project root.
        module_name: The sim's file name without ".py".

    Returns:
        The module.
    """
    if module_name in sys.modules:
        return sys.modules[module_name]
    sys.path.insert(0, os.path.join(ROOT, folder))
    spec = importlib.util.spec_from_file_location(
        module_name, os.path.join(ROOT, folder, module_name + ".py")
    )
    if spec is None or spec.loader is None:
        raise ImportError(f"no sim at {folder}/{module_name}.py")
    module = importlib.util.module_from_spec(spec)
    sys.modules[module_name] = module
    spec.loader.exec_module(module)
    return module


def describe(deck: classify.Profile) -> str:
    """Returns one paragraph: the deck as the earlier sims see it."""
    commander = (
        ", ".join(deck.get("commander_names") or []) or "no commander found"
    )
    other_spells = deck["cards"] - deck["lands"] - deck["ramp"] - deck["draw"]
    assumed = "" if deck.get("commander_known", True) else ", assumed"
    return (
        f"{deck['lands']} lands ({deck['tapped']} enter tapped, "
        f"{deck['fetches']} fetch a land), {deck['ramp']} ramp (Sol Ring "
        f"{deck['sol']}, rocks {deck['rocks']}, dorks {deck['dorks']}, land "
        f"ramp {deck['growth']}, Cultivates {deck['cult']}), {deck['draw']} "
        f"draw (cantrips {deck['cantrip']}, draw-twos {deck['draw2']}, "
        f"draw-threes {deck['draw3']}, engines {deck['engine']}, value "
        f"creatures {deck['value']}), {other_spells} other spells, nonland "
        f"average mana value {deck['avg']:.2f}. Commander: {commander} "
        f"(mana value {deck['commander']}{assumed})."
    )


def cannot_run(folder: str, deck: classify.Profile) -> str:
    """Says why a sim can't play this deck, or "" if it can."""
    lands, spells = deck["lands"], deck["cards"] - deck["lands"]
    if not lands:
        return "your deck has no lands"
    if not spells:
        return "your deck is all lands"
    if folder in HANDS:
        hand_lands, hand_spells = HANDS[folder]
        if lands < hand_lands:
            return (
                f"the hand needs {hand_lands} lands and your deck has {lands}"
            )
        if spells < hand_spells:
            return (
                f"the hand needs {hand_spells} nonland cards and your deck "
                f"has {spells}"
            )
    if folder == "two-land-hand" and not deck["ramp"]:
        return "the hand needs a mana rock and your deck has no ramp"
    if folder == "missing-color":
        if len(deck.get("colors", "")) < 2:
            return (
                "your commander has fewer than two colors, so no color can "
                "be missing"
            )
        if missing_color_deck(deck)["main_lands"] < 3:
            return (
                "your deck has fewer than 3 lands that make only your main "
                "color"
            )
    return ""


def missing_color_deck(deck: classify.Profile) -> dict[str, Any]:
    """Describes the deck's lands in the missing color sim's terms.

    One string per land of the colors it makes (classify.land_colors), scaled
    to the deck's land count (the sims play 99 cards). The main color is the
    one the most lands make; the spells' colors are split the same way.

    Returns:
        {"colors", "land_list", "main", "main_lands", "duals" (lands that
        make every color), "split" (each color's share of the spells)}.
    """
    colors, counts = deck["colors"], deck.get("land_colors") or {}
    listed = sum(counts.values()) or 1
    exact = {
        made: count * deck["lands"] / listed for made, count in counts.items()
    }
    scaled = {made: int(share) for made, share in exact.items()}
    # The largest remainders round up.
    by_remainder = sorted(exact, key=lambda made: scaled[made] - exact[made])
    for made in by_remainder[: deck["lands"] - sum(scaled.values())]:
        scaled[made] += 1
    land_list = [
        made for made, count in sorted(scaled.items()) for _ in range(count)
    ]
    weight = {
        color: sum(count for made, count in scaled.items() if color in made)
        for color in colors
    }
    main = max(colors, key=lambda color: weight[color])
    return {
        "colors": colors,
        "land_list": land_list,
        "main": main,
        "main_lands": scaled.get(main, 0),
        "duals": scaled.get(colors, 0),
        "split": [max(weight[color], 0.01) for color in colors],
    }


@dataclasses.dataclass
class SimRun:
    """What every runner needs: the deck, the settings and the report so far.

    Attributes:
        deck: The deck's profile (classify.profile).
        games: Games per sim run.
        log: Where each row is written as it's added.
        spell_curve: The deck's other spells by mana value. Sims given it
            build their library from it instead of their typical curve (they
            stretch or shrink it to fit); None if the deck has none.
        cmdr_ability: What the commander does once cast
            (classify.commander_ability): a card a turn, mana a turn, a card
            when cast. Every sim with a commander that keeps playing after
            it's cast counts it; landsim and two-land-hand have no commander,
            and bonus-01 only asks when it's cast.
        mix_ramp: Ramp count for the sims that play the videos' typical mix
            (slow-hand, solring, tapped, five-lands, missing-color), which
            goes up to 24 of each (curve.RAMP_ORDER).
        mix_draw: Draw count for those sims, capped the same way.
        rows: The report: {"folder", "question", "answer", "value"} rows.
    """

    deck: classify.Profile
    games: int
    log: scryfall.Log
    spell_curve: dict[int, int] | None
    cmdr_ability: dict[str, int] | None
    mix_ramp: int
    mix_draw: int
    rows: list[dict[str, Any]] = dataclasses.field(default_factory=list)

    def add_row(
        self, folder: str, question: str, answer: str, value: object = ""
    ) -> None:
        """Adds one sim's answer to the report and logs it."""
        self.rows.append(
            {
                "folder": folder,
                "question": question,
                "answer": answer,
                "value": round(value, 4) if isinstance(value, float) else value,
            }
        )
        self.log(f"[{folder}] {question}\n    {answer}")

    def ramp_counts(self, sim: types.ModuleType) -> dict[Any, int]:
        """Returns the deck's ramp in the sim's own card kinds."""
        deck = self.deck
        return {
            sim.SOL: deck["sol"],
            sim.ROCK: deck["rocks"],
            sim.DORK: deck["dorks"],
            sim.GROWTH: deck["growth"],
            sim.CULT: deck["cult"],
        }

    def draw_counts(self, sim: types.ModuleType) -> dict[Any, int]:
        """Returns the deck's draw in the sim's own card kinds."""
        deck = self.deck
        return {
            sim.ENGINE: deck["engine"],
            sim.DRAW2: deck["draw2"],
            sim.DRAW3: deck["draw3"],
            sim.CANTRIP: deck["cantrip"],
            sim.VALUE: deck["value"],
        }

    def mix_settings(self) -> dict[str, Any]:
        """Returns the settings shared by the sims that play the typical mix."""
        return {
            "deck_lands": self.deck["lands"],
            "ramp": self.mix_ramp,
            "draw": self.mix_draw,
            "avg": self.deck["avg"],
            "commander": self.deck["commander"],
            "games": self.games,
            "cmdr_ability": self.cmdr_ability,
        }


def run_all(
    deck: classify.Profile,
    games: int = 20000,
    which: Iterable[str] | None = None,
    log: scryfall.Log = print,
) -> list[dict[str, Any]]:
    """Runs the deck through every sim (or the ones named).

    A sim the deck can't feed (no lands, too few for its sample hand) is
    skipped with a reason, and one that errors is reported on its row instead
    of stopping the run.

    Args:
        deck: A profile from classify.profile.
        games: Games per sim run.
        which: Folders to run (see SIMS); all if not given.
        log: Where each answer is written as it comes.

    Returns:
        One {"folder", "question", "answer", "value"} row per sim, in SIMS
        order.

    Raises:
        SystemExit: which names a sim that doesn't exist.
    """
    chosen = set(which or SIMS)
    unknown = chosen - set(SIMS)
    if unknown:
        raise SystemExit(
            f"Unknown sims {sorted(unknown)}. Choose from: {', '.join(SIMS)}"
        )
    # Land ramp (Rampant Growth, Cultivate) takes a random land from the
    # library, not the next one down: random_search=True in every sim that
    # has it. The videos' published numbers used the old "next land" search
    # (see random_search_check.md); five-lands and bonus-04 search at random
    # already.
    curve = load("curve", "curve")
    # A deck with more ramp or draw than the typical mix holds (Ovika's 32
    # mana rocks) plays 24 there.
    run = SimRun(
        deck=deck,
        games=games,
        log=log,
        spell_curve=dict(deck["curve"]) or None,
        cmdr_ability=deck.get("commander_ability") or None,
        mix_ramp=min(deck["ramp"], len(curve.RAMP_ORDER)),
        mix_draw=min(deck["draw"], len(curve.DRAW_ORDER)),
    )
    if (run.mix_ramp, run.mix_draw) != (deck["ramp"], deck["draw"]):
        log(
            f"Note: slow-hand, solring, tapped, five-lands and missing-color "
            f"play at most {len(curve.RAMP_ORDER)} ramp and "
            f"{len(curve.DRAW_ORDER)} draw cards; your deck has "
            f"{deck['ramp']} and {deck['draw']}, so they play {run.mix_ramp} "
            f"and {run.mix_draw}."
        )
    for folder in SIMS:
        if folder not in chosen:
            continue
        reason = cannot_run(folder, deck)
        if reason:
            run.add_row(folder, QUESTIONS[folder], f"skipped: {reason}")
            continue
        try:
            RUNNERS[folder](run)
        except Exception as error:
            # One odd deck shouldn't stop the other sims.
            run.add_row(
                folder,
                QUESTIONS[folder],
                f"couldn't run on this deck ({type(error).__name__}: {error})",
            )
    return run.rows


def _run_landsim(run: SimRun) -> None:
    """Video 1: how often your mana keeps up with the turn number."""
    deck = run.deck
    sim = load(".", "landsim")
    # This sim's only ramp is a 2-mana rock that adds 1 mana. Sol Ring, dorks
    # and land ramp (Rampant Growth, Cultivate) all add mana that stays, so
    # they count as rocks here, as in the two-land-hand sim.
    result = sim.simulate(
        deck["lands"], rocks=deck["ramp"], draw=deck["draw2"], games=run.games
    )
    on_curve = "  ".join(
        f"T{turn}: {result['p_on_curve'][turn - 1]:.0%}"
        for turn in (2, 3, 4, 5, 6)
    )
    all_drops = result["p_all_land_drops"][3]
    run.add_row(
        "landsim",
        "How often is your mana at least the turn number?",
        f"{on_curve}; every land drop through T4: {all_drops:.0%}",
        result["p_on_curve"][3],
    )


def _run_two_land_hand(run: SimRun) -> None:
    """Video 2: two lands and a rock, keep or mulligan."""
    deck = run.deck
    sim = load("two-land-hand", "twoland")
    result = sim.hand_test(
        lands=2,
        rocks=1,
        deck_lands=deck["lands"],
        deck_rocks=deck["ramp"],
        deck_draw=deck["draw"],
        games=run.games,
    )
    keep, mulligan = result["keep"], result["mulligan"]
    run.add_row(
        "two-land-hand",
        "Two lands and a rock: keep or mulligan?",
        f"keep: mana spent T1-8 {keep['mana_spent_t1_t8']:.1f}, stuck on 2 "
        f"lands T4 {keep['p_stuck_on_2_t4']:.0%}; mulligan: "
        f"{mulligan['mana_spent_t1_t8']:.1f}, "
        f"{mulligan['p_stuck_on_2_t4']:.0%}",
        keep["mana_spent_t1_t8"] - mulligan["mana_spent_t1_t8"],
    )


def _run_ramp(run: SimRun) -> None:
    """Video 3: your ramp against half as much."""
    deck = run.deck
    sim = load("ramp", "ramp")
    ramp = run.ramp_counts(sim)
    settings = {
        "lands": deck["lands"],
        "draw": deck["draw"],
        "commander": deck["commander"],
        "games": run.games,
        "random_search": True,
        "curve": run.spell_curve,
        "cmdr_ability": run.cmdr_ability,
    }
    yours = sim.deck_test(ramp=ramp, **settings)
    half = sim.deck_test(
        ramp={kind: count // 2 for kind, count in ramp.items()}, **settings
    )
    run.add_row(
        "ramp",
        f"Is {deck['ramp']} ramp right for a {deck['commander']}-mana "
        f"commander?",
        f"{deck['ramp']} ramp: commander turn {yours['cmdr_turn']:.2f}, 5 "
        f"mana on T4 {yours['p_5_mana_t4']:.0%}, mana spent T1-8 "
        f"{yours['spent_t1_t8']:.1f}, T1-10 {yours['spent_t1_t10']:.1f}. Half "
        f"the ramp: {half['cmdr_turn']:.2f}, {half['p_5_mana_t4']:.0%}, "
        f"{half['spent_t1_t8']:.1f}, {half['spent_t1_t10']:.1f}",
        yours["spent_t1_t8"] - half["spent_t1_t8"],
    )


def _run_card_draw(run: SimRun) -> None:
    """Video 4: your draw against none."""
    deck = run.deck
    sim = load("card-draw", "draw")
    draw = run.draw_counts(sim)
    settings = {
        "lands": deck["lands"],
        "ramp": run.ramp_counts(sim),
        "commander": deck["commander"],
        "games": run.games,
        "curve": run.spell_curve,
        "random_search": True,
        "cmdr_ability": run.cmdr_ability,
    }
    with_draw = sim.deck_test(draw=draw, **settings)
    # The draw cards' slots go to more of your other spells, not blanks.
    no_draw = sim.deck_test(draw=dict.fromkeys(draw, 0), **settings)
    run.add_row(
        "card-draw",
        f"What are your {deck['draw']} draw cards worth?",
        f"empty hand by T8: {with_draw['empty_t8']:.0%} (with no draw: "
        f"{no_draw['empty_t8']:.0%}); mana spent T1-10 "
        f"{with_draw['spent_t1_t10']:.1f} vs {no_draw['spent_t1_t10']:.1f}",
        with_draw["empty_t8"],
    )


def _run_curve(run: SimRun) -> None:
    """Video 5: your land count against one more and one fewer."""
    deck = run.deck
    sim = load("curve", "curve")
    by_land_count = {}
    for land_count in (deck["lands"] - 1, deck["lands"], deck["lands"] + 1):
        curve = dict(deck["curve"]) or {3: 1}
        if land_count < deck["lands"]:
            # The cut land becomes a 3-drop.
            curve[3] = curve.get(3, 0) + 1
        elif land_count > deck["lands"]:
            # The new land replaces your priciest spell.
            priciest = max(cost for cost, count in curve.items() if count)
            curve[priciest] -= 1
        by_land_count[land_count] = sim.deck_test(
            lands=land_count,
            ramp=run.ramp_counts(sim),
            draw=run.draw_counts(sim),
            commander=deck["commander"],
            games=run.games,
            curve=curve,
            random_search=True,
            cmdr_ability=run.cmdr_ability,
        )
    run.add_row(
        "curve",
        f"Your curve (average {deck['avg']:.2f}): one land more or less?",
        "  ".join(
            f"{land_count} lands: spent T1-8 "
            f"{by_land_count[land_count]['spent_t1_t8']:.1f}, missed drops "
            f"T1-6 {by_land_count[land_count]['missed_t1_t6']:.2f};"
            for land_count in sorted(by_land_count)
        ),
        by_land_count[deck["lands"] - 1]["spent_t1_t8"]
        - by_land_count[deck["lands"]]["spent_t1_t8"],
    )


def _run_slow_hand(run: SimRun) -> None:
    """Video 6: three lands and nothing to cast before turn 4."""
    sim = load("slow-hand", "slowhand")
    hand = [sim.parse_card(cost) for cost in ("4", "5", "6", "7")]
    result = sim.hand_test(
        lands=3, cards=hand, random_search=True, **run.mix_settings()
    )
    run.add_row(
        "slow-hand",
        "Three lands and nothing to cast before turn 4: keep?",
        f"keep: spent T1-8 {result['keep']['spent_t1_t8']:.1f}; mulligan: "
        f"{result['mulligan']['spent_t1_t8']:.1f}",
        result["keep"]["spent_t1_t8"] - result["mulligan"]["spent_t1_t8"],
    )


def _run_solring(run: SimRun) -> None:
    """Video 7: one land and Sol Ring."""
    sim = load("solring", "solring")
    result = sim.hand_test(
        lands=1,
        colors=True,
        pips=run.deck["pips"],
        random_search=True,
        **run.mix_settings(),
    )
    keep, mulligan = result["keep"], result["mulligan"]
    run.add_row(
        "solring",
        "One land and Sol Ring: keep?",
        f"keep: spent T1-8 {keep['spent_t1_t8']:.1f}, stuck T4 "
        f"{keep['stuck_t4']:.0%}; mulligan: {mulligan['spent_t1_t8']:.1f}, "
        f"{mulligan['stuck_t4']:.0%}",
        keep["spent_t1_t8"] - mulligan["spent_t1_t8"],
    )


def _run_tapped(run: SimRun) -> None:
    """Video 8: your tapped lands against all untapped."""
    deck = run.deck
    if not deck["tapped"]:
        run.add_row(
            "tapped",
            "What do your tapped lands cost?",
            "none of your lands enter tapped: nothing to measure",
        )
        return
    sim = load("tapped", "tapped")
    settings = {
        "lands": deck["lands"],
        "ramp": run.mix_ramp,
        "draw": run.mix_draw,
        "avg": deck["avg"],
        "curve": run.spell_curve,
        "commander": deck["commander"],
        "games": run.games,
        "random_search": True,
        "cmdr_ability": run.cmdr_ability,
    }
    with_tapped = sim.deck_test(
        tapped=min(deck["tapped"], deck["lands"]), **settings
    )
    all_untapped = sim.deck_test(tapped=0, **settings)
    run.add_row(
        "tapped",
        f"What do your {deck['tapped']} tapped lands cost?",
        f"mana spent T1-6 {with_tapped['spent_t1_t6']:.1f} vs "
        f"{all_untapped['spent_t1_t6']:.1f} all untapped; commander turn "
        f"{with_tapped['cmdr_turn']:.2f} vs {all_untapped['cmdr_turn']:.2f}",
        with_tapped["spent_t1_t6"] - all_untapped["spent_t1_t6"],
    )


def _run_five_lands(run: SimRun) -> None:
    """Video 9: five lands and two spells."""
    sim = load("five-lands", "fivelands")
    result = sim.hand_test(lands=5, **run.mix_settings())
    run.add_row(
        "five-lands",
        "Five lands and two spells: keep?",
        f"keep: spent T1-8 {result['keep']['spent_t1_t8']:.1f}; mulligan: "
        f"{result['mulligan']['spent_t1_t8']:.1f}",
        result["keep"]["spent_t1_t8"] - result["mulligan"]["spent_t1_t8"],
    )


def _run_bonus_01(run: SimRun) -> None:
    """Bonus 1: the turn your commander comes down, colors counted."""
    deck = run.deck
    sim = load("bonus-01-turn3-commander", "t3cmdr")
    ramp = sim.ramp_custom(
        sol=deck["sol"],
        dorks=deck["dorks"],
        rocks=deck["rocks"],
        growth=deck["growth"],
        cult=deck["cult"],
    )
    result = sim.deck_test(
        lands=deck["lands"],
        ramp=ramp,
        draw=deck["draw"],
        commander=deck["commander"],
        pips=deck["pips"],
        colors=True,
        games=run.games,
        curve=run.spell_curve,
        random_search=True,
    )
    by_turn = "  ".join(
        f"by T{turn}: {result[f'cmdr_by_t{turn}']:.0%}" for turn in (3, 4, 5, 6)
    )
    run.add_row(
        "bonus-01",
        f"When does your {deck['commander']}-mana commander come down "
        f"(colors counted)?",
        f"{by_turn}; average turn {result['cmdr_turn']:.2f}",
        result["cmdr_turn"],
    )


def _run_bonus_04(run: SimRun) -> None:
    """Bonus 4: whether your land-fetching lands thin the deck."""
    deck = run.deck
    if not deck["fetches"]:
        run.add_row(
            "bonus-04",
            "Do your land-fetching lands thin the deck enough to matter?",
            "you have no lands that fetch a land: nothing to measure",
        )
        return
    sim = load("bonus-04-deck-thinning", "thin")
    ramp = sim.ramp_custom(
        sol=deck["sol"],
        rocks=deck["rocks"],
        dorks=deck["dorks"],
        growth=deck["growth"],
        cult=deck["cult"],
    )
    settings = {
        "lands": deck["lands"],
        "ramp": ramp,
        "draw": deck["draw"],
        "commander": deck["commander"],
        "games": run.games,
        "curve": run.spell_curve,
        "cmdr_ability": run.cmdr_ability,
    }
    with_fetches = sim.deck_test(
        fetches=min(deck["fetches"], deck["lands"]), **settings
    )
    no_fetches = sim.deck_test(fetches=0, **settings)
    run.add_row(
        "bonus-04",
        f"Do your {deck['fetches']} land-fetching lands thin the deck enough "
        f"to matter?",
        f"spells drawn T1-8 {with_fetches['spell_draws_t1_t8']:.2f} vs "
        f"{no_fetches['spell_draws_t1_t8']:.2f} without them",
        with_fetches["spell_draws_t1_t8"] - no_fetches["spell_draws_t1_t8"],
    )


def _run_missing_color(run: SimRun) -> None:
    """Video 10: three lands of one color and none of your other.

    Real colored mana, with your lands' real colors: three lands that make
    only your main color and four random spells. It plays the typical ramp
    and draw mix (as slow-hand does) and colored pips spread like the video's
    deck; your commander's ability isn't in it.
    """
    deck = run.deck
    sim = load("missing-color", "missingcolor")
    setup = missing_color_deck(deck)
    colors, main = setup["colors"], setup["main"]
    missing = "".join(color for color in colors if color != main)
    result = sim.hand_test(
        lands=(main,) * 3,
        deck_lands=deck["lands"],
        ramp=run.mix_ramp,
        draw=run.mix_draw,
        avg=deck["avg"],
        commander=deck["commander"],
        colors=colors,
        duals=0,
        split=setup["split"],
        land_list=setup["land_list"],
        games=run.games,
    )
    keep, mulligan = result["keep"], result["mulligan"]
    run.add_row(
        "missing-color",
        f"Three {main} lands, no {missing} ({setup['duals']} of your lands "
        f"make every color): keep?",
        f"keep: all colors by T4 {keep['colors_by_t4']:.0%}, commander turn "
        f"{keep['cmdr_turn']:.2f}, spent T1-8 {keep['spent_t1_t8']:.1f}; "
        f"mulligan: {mulligan['colors_by_t4']:.0%}, "
        f"{mulligan['cmdr_turn']:.2f}, {mulligan['spent_t1_t8']:.1f}",
        keep["spent_t1_t8"] - mulligan["spent_t1_t8"],
    )


RUNNERS: dict[str, Callable[[SimRun], None]] = {
    "landsim": _run_landsim,
    "two-land-hand": _run_two_land_hand,
    "ramp": _run_ramp,
    "card-draw": _run_card_draw,
    "curve": _run_curve,
    "slow-hand": _run_slow_hand,
    "solring": _run_solring,
    "tapped": _run_tapped,
    "five-lands": _run_five_lands,
    "bonus-01": _run_bonus_01,
    "bonus-04": _run_bonus_04,
    "missing-color": _run_missing_color,
}
