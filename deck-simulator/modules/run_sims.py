"""Runs a deck through every earlier sim, each asking its video's question.

The deck comes as a profile: counts of lands, ramp, draw and a spell curve
(see classify.profile). Each folder's sim is loaded from its own file, the
way it runs on its own, and has a runner here that turns the deck into that
sim's settings and its answer into one row of the report.

Batches and the margin of error: each sim's games are split into batches
(10 by default) with their own seeds, 1, 2, 3 and so on, and every batch of
every sim runs on its own processor core. The answer is worked out from the
batches' averaged results; how much the batches disagree gives the margin
of error (95%) on the row's value. One batch is the single run the videos
made (seed 1). With until_sure, batches are added until the margin is under
a tenth of the value, so a clear answer stops early.

How a runner's games are split without changing the runner: run.load()
hands it a stand-in for the sim module that plays each batch and records the
results (_Plays). The runner then replays the recorded results, once
averaged for the answer and once per batch for the margin, which costs
nothing because no games are played again.

Typical use:

    rows = run_sims.run_all(profile, games=20000)
    rows[0]["question"], rows[0]["answer"], rows[0]["margin"]

Adding a sim: write a runner (a function taking a SimRun) that loads its sim
with run.load(), add it to RUNNERS and its folder to SIMS and QUESTIONS.
"""

import concurrent.futures
import dataclasses
import functools
import importlib.util
import itertools
import math
import os
import statistics
import sys
import types
from collections.abc import Callable, Iterable, Iterator
from typing import Any

import modules
from modules import abilities, classify, health, scryfall

SIMS = [
    "your-deck",
    "land-sweep",
    "best-change",
    "plan",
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
    "your-deck": "Your whole deck, next to the videos' typical deck",
    "land-sweep": "Your deck with 3 fewer to 3 more lands",
    "best-change": "What one card swap helps your deck most?",
    "plan": "What few changes make your deck healthiest?",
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
# The sim functions that play games: their games are split into batches.
PLAYS = {"simulate", "deck_test", "hand_test"}
# With until_sure: stop once the margin is this share of the value or less.
SURE = 0.1
# With until_sure, games are played in small batches so a clear answer can
# stop after a few thousand: each batch is a fortieth of the games but at
# least 100, and each round plays 2 to 8 batches (2 is the fewest that gives
# a margin of error).
SURE_SHARE = 40
SURE_MIN_BATCH = 100
SURE_ROUND = (2, 8)
# Two-sided 95% t values by degrees of freedom (batches minus one); a
# handful of batches needs a wider margin than the normal 1.96.
T_95 = {
    1: 12.706, 2: 4.303, 3: 3.182, 4: 2.776, 5: 2.571, 6: 2.447, 7: 2.365,
    8: 2.306, 9: 2.262, 10: 2.228, 11: 2.201, 12: 2.179, 13: 2.160,
    14: 2.145, 15: 2.131, 16: 2.120, 17: 2.110, 18: 2.101, 19: 2.093,
    20: 2.086, 25: 2.060, 30: 2.042, 40: 2.021, 60: 2.000, 120: 1.980,
}  # fmt: skip
# Anything run.load() returns: a sim module or its stand-in.
SimModule = Any
# The videos' typical deck that your-deck plays yours against: lands, ramp
# and draw (the videos' mix of each, and their curve).
TYPICAL_LANDS, TYPICAL_RAMP, TYPICAL_DRAW = 36, 8, 10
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
# The plan tries each change with this many cards, and two changes of
# PLAN_PAIR cards each together; it lists this many plans, and calls one
# worth making when it closes this much of the shortfall (health.shortfall).
PLAN_SIZES = (2, 4)
PLAN_PAIR = 2
SHOWN_PLANS = 3
PLAN_WORTH = 0.3
# Sims that play a share of the games: the plan plays dozens of whole decks,
# and plans that close to each other count as a tie anyway.
SHARES = {"plan": 4}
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
        folder: The episode folder, relative to the project folder.
        module_name: The sim's file name without ".py".

    Returns:
        The module.

    Raises:
        ImportError: There's no such file, or a different module of that
            name is already loaded (such as the curve/ folder itself, which
            a plain "import curve" from the project folder finds).
    """
    path = os.path.join(modules.PROJECT_ROOT, folder, module_name + ".py")
    loaded = sys.modules.get(module_name)
    if loaded is not None:
        where = getattr(loaded, "__file__", None)
        if where and _same_file(where, path):
            return loaded
        raise ImportError(
            f"a different '{module_name}' is already loaded "
            f"({where or 'a folder, not a file'}), not {folder}/"
            f"{module_name}.py"
        )
    sys.path.insert(0, os.path.join(modules.PROJECT_ROOT, folder))
    spec = importlib.util.spec_from_file_location(module_name, path)
    if spec is None or spec.loader is None:
        raise ImportError(f"no sim at {folder}/{module_name}.py")
    module = importlib.util.module_from_spec(spec)
    sys.modules[module_name] = module
    try:
        spec.loader.exec_module(module)
    except BaseException:
        # A half-run module would be handed to every later batch.
        del sys.modules[module_name]
        raise
    return module


def _same_file(first: str, second: str) -> bool:
    """Says whether two paths name the same file, however they're written."""
    return os.path.normcase(os.path.realpath(first)) == os.path.normcase(
        os.path.realpath(second)
    )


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
        f"average mana value {deck['avg']:.2f}. "
        + (
            f"Commanders: {commander} (mana values {classify.costs_text(deck)}"
            f", cast one at a time)."
            if classify.is_pair(deck)
            else f"Commander: {commander} (mana value {deck['commander']}"
            f"{assumed})."
        )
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
    if folder == "land-sweep" and not deck["curve"]:
        return "your deck has no spells besides ramp and draw to swap for lands"
    if folder == "two-land-hand" and not deck["ramp"]:
        return "the hand needs a mana rock and your deck has no ramp"
    if folder == "missing-color":
        if len(deck.get("colors", "")) < 2:
            return (
                "your commander has fewer than two colors, so no color can "
                "be missing"
            )
        needed = HANDS["missing-color"][0]
        if missing_color_deck(deck)["main_lands"] < needed:
            return (
                f"your deck has fewer than {needed} lands that make only your "
                f"main color"
            )
    return ""


def missing_color_deck(deck: classify.Profile) -> dict[str, Any]:
    """Describes the deck's lands in the missing color sim's terms.

    One string per land of the colors it makes (land_cards.land_colors), scaled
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
            (abilities.commander_ability): a card a turn, mana a turn, a card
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
    cmdr_ability: abilities.CommanderAbility | None
    mix_ramp: int
    mix_draw: int
    rows: list[dict[str, Any]] = dataclasses.field(default_factory=list)
    # Batch play (see the module docstring): the batch's games and seed (None
    # for the single run), the results recorded, and the results to replay.
    batch_games: int = 0
    batch_seed: int | None = None
    calls: list[Any] = dataclasses.field(default_factory=list)
    replay: Iterator[Any] | None = None
    # For the row being replayed: its margin of error and games played.
    margin: float | None = None
    games_played: int | None = None

    def load(self, folder: str, module_name: str) -> SimModule:
        """Loads a sim (see load) behind a stand-in that batches its games."""
        return _Plays(load(folder, module_name), self)

    def add_row(
        self,
        folder: str,
        question: str,
        answer: str,
        value: object = "",
        value_label: str = "",
        details: dict[str, Any] | None = None,
    ) -> None:
        """Adds one sim's answer to the report and logs it.

        Args:
            folder: The sim's folder (see SIMS).
            question: The question it answers for this deck.
            answer: The answer, in words and numbers.
            value: The one number the answer turns on, for the CSV.
            value_label: What value measures, in words.
            details: The numbers behind the answer, for report.html's
                charts and advice (not written to sims.csv).
        """
        margin = self.margin if value_label else None
        self.rows.append(
            {
                "folder": folder,
                "question": question,
                "answer": answer,
                "value": round(value, 4) if isinstance(value, float) else value,
                "value_label": value_label,
                "margin": "" if margin is None else round(margin, 4),
                "games": (self.games_played or "") if value_label else "",
                "details": details or {},
            }
        )
        self.log(f"[{folder}] {question}\n    {answer}")
        # The row's rounded numbers, so the report and the CSV agree.
        row = self.rows[-1]
        if margin is not None and isinstance(value, (int, float)):
            self.log(
                f"    {value_label}: {row['value']:.3g} \u00b1 "
                f"{row['margin']:.2g} (95% margin of error, "
                f"{self.games_played:,} games)"
            )

    def ramp_counts(self, sim: SimModule) -> dict[Any, int]:
        """Returns the deck's ramp in the sim's own card kinds."""
        deck = self.deck
        return {
            sim.SOL: deck["sol"],
            sim.ROCK: deck["rocks"],
            sim.DORK: deck["dorks"],
            sim.GROWTH: deck["growth"],
            sim.CULT: deck["cult"],
        }

    def draw_counts(self, sim: SimModule) -> dict[Any, int]:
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


class _Plays:
    """Stands in for a sim module: plays, records or replays its games.

    Every attribute is the module's own, except the functions in PLAYS. A
    call to one plays the run's batch (its games and seed) and records the
    result, or, while the run replays, returns the next recorded result.
    """

    def __init__(self, module: types.ModuleType, run: SimRun) -> None:
        """Wraps a sim module for one run."""
        self._module, self._run = module, run

    def __getattr__(self, name: str) -> Any:
        """Returns the module's attribute, wrapping the game-playing ones."""
        value = getattr(self._module, name)
        if name in PLAYS and callable(value):
            return functools.partial(self._play, value)
        return value

    def _play(
        self, function: Callable[..., Any], *args: Any, **settings: Any
    ) -> Any:
        """Plays (or replays) one call of a game-playing function."""
        run = self._run
        if run.replay is not None:
            return next(run.replay)
        if run.batch_seed is not None:
            settings.update(games=run.batch_games, seed=run.batch_seed)
        result = function(*args, **settings)
        run.calls.append(result)
        return result


def new_run(deck: classify.Profile, games: int, log: scryfall.Log) -> SimRun:
    """Makes the SimRun every runner of this deck shares."""
    curve = load("curve", "curve")
    # A deck with more ramp or draw than the typical mix holds (Ovika's 32
    # mana rocks) plays 24 there.
    return SimRun(
        deck=deck,
        games=games,
        log=log,
        spell_curve=dict(deck["curve"]) or None,
        cmdr_ability=deck.get("commander_ability") or None,
        mix_ramp=min(deck["ramp"], len(curve.RAMP_ORDER)),
        mix_draw=min(deck["draw"], len(curve.DRAW_ORDER)),
    )


def _play_batch(
    job: tuple[str, classify.Profile, int, int, int | None],
) -> list[Any] | str:
    """Plays one batch of one sim (in a worker process).

    Args:
        job: (folder, deck, games, the batch's games, its seed or None for
            the single run).

    Returns:
        The results of every game-playing call, in order, or the error that
        stopped the runner.
    """
    folder, deck, games, batch_games, seed = job
    share = SHARES.get(folder, 1)
    run = new_run(deck, max(1, games // share), log=lambda _: None)
    run.batch_games, run.batch_seed = max(1, batch_games // share), seed
    try:
        RUNNERS[folder](run)
    except Exception as error:
        # One odd deck shouldn't stop the other sims.
        return f"{type(error).__name__}: {error}"
    return run.calls


def _average(results: list[Any]) -> Any:
    """Averages the batches' results, number by number.

    Dicts are averaged key by key and lists item by item; a value that isn't
    a number (a name, None) is the first batch's.
    """
    first = results[0]
    if isinstance(first, dict):
        return {
            key: _average([result[key] for result in results if key in result])
            for key in first
        }
    if isinstance(first, (list, tuple)) and all(
        isinstance(result, (list, tuple)) and len(result) == len(first)
        for result in results
    ):
        return type(first)(
            _average(list(items)) for items in zip(*results, strict=True)
        )
    numbers = [
        result
        for result in results
        if isinstance(result, (int, float)) and not isinstance(result, bool)
    ]
    if not numbers or isinstance(first, (bool, str)):
        return first
    return sum(numbers) / len(numbers)


def _replayed_value(run: SimRun, folder: str, calls: list[Any]) -> Any:
    """Replays recorded results through a runner and returns its value."""
    scratch = dataclasses.replace(
        run, log=lambda _: None, rows=[], replay=iter(calls), calls=[]
    )
    RUNNERS[folder](scratch)
    return scratch.rows[-1]["value"] if scratch.rows else ""


def _margin(values: list[Any]) -> float | None:
    """Returns the 95% margin of error of the batches' mean value."""
    numbers = [value for value in values if isinstance(value, (int, float))]
    if len(numbers) < 2 or len(numbers) != len(values):
        return None
    degrees = len(numbers) - 1
    t_value = next((T_95[df] for df in sorted(T_95) if df >= degrees), 1.96)
    return t_value * statistics.stdev(numbers) / math.sqrt(len(numbers))


def _is_sure(run: SimRun, folder: str, batches: list[list[Any]]) -> bool:
    """Says whether a sim's margin is already under SURE of its value.

    A runner that can't read the averaged results counts as sure: playing
    more won't help, and _report says what went wrong.
    """
    try:
        value = _replayed_value(run, folder, _combine(batches))
        margin = _margin([_replayed_value(run, folder, b) for b in batches])
    except Exception:
        return True
    if margin is None or not isinstance(value, (int, float)):
        return True
    return margin <= SURE * abs(value)


def _combine(batches: list[list[Any]]) -> list[Any]:
    """Averages each game-playing call's results across the batches."""
    if len(batches) == 1:
        return batches[0]
    return [
        _average([batch[i] for batch in batches])
        for i in range(len(batches[0]))
    ]


def _report(
    run: SimRun, folder: str, batches: list[list[Any]], batch_games: int
) -> None:
    """Adds a sim's row: its answer from the averaged batches, and margin.

    The runner reads the averaged results, which no batch produced itself; if
    it fails on them, the sim gets a "couldn't run" row like any other error,
    and the other sims are still reported.
    """
    rows_before = len(run.rows)
    try:
        run.margin = None
        if len(batches) > 1:
            run.margin = _margin(
                [_replayed_value(run, folder, batch) for batch in batches]
            )
        share = SHARES.get(folder, 1)
        run.games_played = (
            max(1, batch_games // share) * len(batches)
            if len(batches) > 1
            else None
        )
        run.replay = iter(_combine(batches))
        RUNNERS[folder](run)
    except Exception as error:
        # One odd deck shouldn't stop the other sims.
        del run.rows[rows_before:]
        run.add_row(
            folder,
            QUESTIONS[folder],
            f"couldn't run on this deck ({type(error).__name__}: {error})",
        )
    finally:
        run.replay, run.margin, run.games_played = None, None, None


# A batch to play: (folder, deck, games, the batch's games, its seed or None).
Job = tuple[str, classify.Profile, int, int, int | None]


class _Schedule:
    """Hands out each sim's batches and reports each sim once it's done.

    Batches finish in any order (on several cores); results wait here until
    every sim before them in SIMS order is reported, so rows come out in
    order. With until_sure, a sim whose answer isn't clear yet gets another
    round of batches.

    Attributes:
        run: The run rows are added to.
        order: The sims asked for, in SIMS order.
        results: Each playable sim's batch results so far, by seed.
        errors: The first error each failing sim hit.
        waiting: Batches handed out and not yet back, per sim.
        played: Batches back so far, from every sim.
    """

    def __init__(
        self,
        run: SimRun,
        order: list[str],
        sizes: tuple[int, int],
        seeded: bool,
        until_sure: bool,
        progress: Callable[[int, int], object] | None,
    ) -> None:
        """Starts with no batch handed out.

        Args:
            run: The run rows are added to.
            order: The sims asked for, in SIMS order.
            sizes: (batches per round, games per batch).
            seeded: Whether each batch gets its own seed (1, 2, ...); if
                not, the one batch is the single seed-1 run.
            until_sure: Whether to add rounds until each sim is sure.
            progress: Called with (batches played, batches so far).
        """
        self.run = run
        self.order = order
        self.batches, self.batch_games = sizes
        self.seeded = seeded
        self.until_sure = until_sure
        self.progress = progress
        playable = [f for f in order if not cannot_run(f, run.deck)]
        self.results: dict[str, dict[int, list[Any]]] = {
            f: {} for f in playable
        }
        self.errors: dict[str, str] = {}
        self.next_seed = dict.fromkeys(playable, 1)
        self.waiting = dict.fromkeys(playable, 0)
        self.reported = 0
        self.played = 0

    def first_jobs(self) -> list[Job]:
        """Makes every playable sim's first round of batches."""
        return [
            job
            for folder in self.results
            for job in self._jobs_for(folder, self.batches)
        ]

    def _jobs_for(self, folder: str, count: int) -> list[Job]:
        """Makes the next count batches of a sim, each with a new seed."""
        jobs: list[Job] = []
        for _ in range(count):
            seed = self.next_seed[folder] if self.seeded else None
            self.next_seed[folder] += 1
            jobs.append(
                (folder, self.run.deck, self.run.games, self.batch_games, seed)
            )
        self.waiting[folder] += count
        return jobs

    def _finished(self, folder: str) -> bool:
        """Says whether a sim needs no more batches."""
        played = len(self.results[folder]) * self.batch_games
        return (
            folder in self.errors
            or not self.until_sure
            or played + self.batch_games > self.run.games
            or _is_sure(self.run, folder, self.in_seed_order(folder))
        )

    def in_seed_order(self, folder: str) -> list[list[Any]]:
        """Returns a sim's batch results by seed, not by when they finished.

        Batches finish in a different order on every machine, and adding
        decimals in another order can change the last digit (on Python
        before 3.12), so averages always take them in seed order.
        """
        return [self.results[folder][s] for s in sorted(self.results[folder])]

    def take(self, job: Job, outcome: list[Any] | str) -> list[Job]:
        """Stores one batch's outcome.

        Args:
            job: The batch played.
            outcome: Its results, or the error that stopped it.

        Returns:
            The sim's next round of batches, if it needs one.
        """
        folder, seed = job[0], job[4]
        self.played += 1
        self.waiting[folder] -= 1
        if isinstance(outcome, str):
            self.errors.setdefault(folder, outcome)
        else:
            # A single unseeded batch is the only one, so 0 is free.
            self.results[folder][seed or 0] = outcome
        more = (
            []
            if self.waiting[folder] or self._finished(folder)
            else self._jobs_for(folder, self.batches)
        )
        if self.progress:
            self.progress(self.played, self.played + sum(self.waiting.values()))
        return more

    def report_ready(self) -> None:
        """Adds the row of every finished sim whose turn it is."""
        while self.reported < len(self.order):
            folder = self.order[self.reported]
            reason = cannot_run(folder, self.run.deck)
            if reason:
                self.run.add_row(
                    folder, QUESTIONS[folder], f"skipped: {reason}"
                )
            elif self.waiting[folder]:
                return
            elif folder in self.errors:
                self.run.add_row(
                    folder,
                    QUESTIONS[folder],
                    f"couldn't run on this deck ({self.errors[folder]})",
                )
            else:
                _report(
                    self.run,
                    folder,
                    self.in_seed_order(folder),
                    self.batch_games,
                )
            self.reported += 1


def _batch_sizes(games: int, batches: int, until_sure: bool) -> tuple[int, int]:
    """Works out (batches per round, games per batch)."""
    if until_sure:
        fewest, most = SURE_ROUND
        return (
            max(fewest, min(most, games // SURE_MIN_BATCH)),
            max(SURE_MIN_BATCH, games // SURE_SHARE),
        )
    batches = max(1, min(batches, games))
    return batches, games // batches


def _play_all(schedule: _Schedule, workers: int | None) -> None:
    """Plays every batch the schedule hands out, until none are left.

    Args:
        schedule: Hands out the batches and takes their results.
        workers: Processes to play in; 1 (or a single batch) plays in this
            process.
    """
    pending = schedule.first_jobs()
    if workers == 1 or len(pending) <= 1:
        while pending:
            job = pending.pop(0)
            pending += schedule.take(job, _play_batch(job))
            schedule.report_ready()
        return
    with concurrent.futures.ProcessPoolExecutor(workers) as pool:
        running = {pool.submit(_play_batch, job): job for job in pending}
        while running:
            done, _ = concurrent.futures.wait(
                running, return_when=concurrent.futures.FIRST_COMPLETED
            )
            for future in done:
                played = running.pop(future)
                for job in schedule.take(played, future.result()):
                    running[pool.submit(_play_batch, job)] = job
            schedule.report_ready()


def run_all(
    deck: classify.Profile,
    games: int = 20000,
    which: Iterable[str] | None = None,
    log: scryfall.Log = print,
    batches: int = 10,
    workers: int | None = None,
    until_sure: bool = False,
    progress: Callable[[int, int], object] | None = None,
) -> list[dict[str, Any]]:
    """Runs the deck through every sim (or the ones named).

    A sim the deck can't feed (no lands, too few for its sample hand) is
    skipped with a reason, and one that errors is reported on its row instead
    of stopping the run. Rows are logged in SIMS order as they finish.

    Args:
        deck: A profile from classify.profile.
        games: Games per sim (the most, with until_sure).
        which: Folders to run (see SIMS); all if not given.
        log: Where each answer is written as it comes.
        batches: Batches each sim's games are split into; 1 is the single
            seed-1 run the videos made, with no margin of error.
        workers: Processes to play batches in; None for one per core, 1 to
            play everything in this process.
        until_sure: Play rounds of batches until each sim's margin is under
            a tenth of its value (or games run out).
        progress: Called with (batches played, batches so far) after each
            batch, for a progress line; with until_sure the total grows.

    Returns:
        One row per sim, in SIMS order: {"folder", "question", "answer",
        "value", "value_label", "margin", "games"}.

    Raises:
        SystemExit: which names a sim that doesn't exist.
    """
    chosen = set(which or SIMS)
    unknown = chosen - set(SIMS)
    if unknown:
        raise SystemExit(
            f"Unknown sims {sorted(unknown)}. Choose from: {', '.join(SIMS)}"
        )
    sizes = _batch_sizes(games, batches, until_sure)
    run = new_run(deck, games, log)
    _note_mix(run)
    schedule = _Schedule(
        run,
        [folder for folder in SIMS if folder in chosen],
        sizes,
        seeded=sizes[0] > 1 or until_sure,
        until_sure=until_sure,
        progress=progress,
    )
    _play_all(schedule, workers)
    schedule.report_ready()
    return run.rows


def _note_mix(run: SimRun) -> None:
    """Notes when the mix sims play less ramp or draw than the deck has."""
    deck = run.deck
    if (run.mix_ramp, run.mix_draw) == (deck["ramp"], deck["draw"]):
        return
    curve = load("curve", "curve")
    run.log(
        f"Note: slow-hand, solring, tapped, five-lands and missing-color "
        f"play at most {len(curve.RAMP_ORDER)} ramp and "
        f"{len(curve.DRAW_ORDER)} draw cards; your deck has "
        f"{deck['ramp']} and {deck['draw']}, so they play {run.mix_ramp} "
        f"and {run.mix_draw}."
    )


# The runners, one per episode folder. Land ramp (Rampant Growth, Cultivate)
# takes a random land from the library, not the next one down:
# random_search=True in every sim that has it. The videos' published numbers
# used the old "next land" search (see random_search_check.md); five-lands
# and bonus-04 search at random already.


# What report.html's charts read from a game summary (curve.Tally.result):
# one number per game, and the per-turn ones.
GAME_STATS = [
    "cmdr_turn",
    "idle_t2_t4",
    "no_spell_t1_t4",
    "stuck_t4",
    "missed_t1_t6",
    "spent_t1_t6",
    "spent_t1_t8",
    "spent_t1_t10",
    "spent_t1_t12",
    "wasted_t1_t8",
    "empty_t8",
    "mulls",
]
SPENT_BY_TURN = [f"spent_t{turn}" for turn in range(1, 13)]
EMPTY_BY_TURN = [f"empty_t{turn}" for turn in range(1, 13)]


def _pick(result: dict[str, Any], keys: list[str]) -> dict[str, Any]:
    """Returns the keys a game summary has, for a row's details."""
    return {key: result[key] for key in keys if key in result}


def _keep_or_mulligan(
    keep: float, mulligan: float, stuck: tuple[float, float] | None = None
) -> dict[str, Any]:
    """Returns a hand sim's details: mana spent T1-8 each way, and more.

    Args:
        keep: Mana spent T1-8 keeping the hand.
        mulligan: The same, after a mulligan.
        stuck: The chance of being stuck on 2 lands on turn 4, keep and
            mulligan, where the sim counts it.
    """
    details: dict[str, Any] = {"keep": keep, "mulligan": mulligan}
    if stuck is not None:
        details["stuck_t4"] = stuck
    return details


def _run_landsim(run: SimRun) -> None:
    """Video 1: how often your mana keeps up with the turn number."""
    deck = run.deck
    sim = run.load(".", "landsim")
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
        value_label="chance your mana is at least the turn number on turn 4",
        details={
            "on_curve": list(result["p_on_curve"]),
            "all_drops": list(result["p_all_land_drops"]),
        },
    )


def _run_two_land_hand(run: SimRun) -> None:
    """Video 2: two lands and a rock, keep or mulligan."""
    deck = run.deck
    sim = run.load("two-land-hand", "twoland")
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
        value_label="mana spent T1-8, keep minus mulligan",
        details=_keep_or_mulligan(
            keep["mana_spent_t1_t8"],
            mulligan["mana_spent_t1_t8"],
            stuck=(keep["p_stuck_on_2_t4"], mulligan["p_stuck_on_2_t4"]),
        ),
    )


def _run_ramp(run: SimRun) -> None:
    """Video 3: your ramp against half as much."""
    deck = run.deck
    sim = run.load("ramp", "ramp")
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
        f"Is {deck['ramp']} ramp right for "
        + (
            f"commanders costing {classify.costs_text(deck)}?"
            if classify.is_pair(deck)
            else f"a {deck['commander']}-mana commander?"
        ),
        f"{deck['ramp']} ramp: commander turn {yours['cmdr_turn']:.2f}, 5 "
        f"mana on T4 {yours['p_5_mana_t4']:.0%}, mana spent T1-8 "
        f"{yours['spent_t1_t8']:.1f}, T1-10 {yours['spent_t1_t10']:.1f}. Half "
        f"the ramp: {half['cmdr_turn']:.2f}, {half['p_5_mana_t4']:.0%}, "
        f"{half['spent_t1_t8']:.1f}, {half['spent_t1_t10']:.1f}",
        yours["spent_t1_t8"] - half["spent_t1_t8"],
        value_label="mana spent T1-8, your ramp minus half of it",
        details={
            "ramp": deck["ramp"],
            "half": sum(count // 2 for count in ramp.values()),
            "yours": _pick(yours, GAME_STATS),
            "with_half": _pick(half, GAME_STATS),
        },
    )


def _run_card_draw(run: SimRun) -> None:
    """Video 4: your draw against none."""
    deck = run.deck
    sim = run.load("card-draw", "draw")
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
        value_label="chance of an empty hand by turn 8",
        details={
            "draw": deck["draw"],
            "with_draw": _pick(with_draw, GAME_STATS + EMPTY_BY_TURN),
            "no_draw": _pick(no_draw, GAME_STATS + EMPTY_BY_TURN),
        },
    )


def _run_curve(run: SimRun) -> None:
    """Video 5: your land count against one more and one fewer."""
    deck = run.deck
    sim = run.load("curve", "curve")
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
        value_label="mana spent T1-8, one land fewer minus your count",
        details={
            "lands": deck["lands"],
            "by_lands": {
                land_count: _pick(result, GAME_STATS)
                for land_count, result in by_land_count.items()
            },
        },
    )


def _whole_deck(run: SimRun, sim: SimModule, **settings: Any) -> Any:
    """Plays the deck itself on the curve engine, tapped lands and all.

    Args:
        run: The run.
        sim: The curve engine (run.load("curve", "curve")).
        **settings: Changes to the deck: lands, curve.

    Returns:
        curve.deck_test's averages.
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
    }
    options.update(settings)
    return _with_idle(sim.deck_test(**options))


def _with_idle(result: dict[str, Any]) -> dict[str, Any]:
    """Adds idle_t2_t4: the share of turns 2-4 in which nothing is cast.

    Ramp, card draw and the commander count, unlike no_spell_t1_t4, which
    counts only the deck's other spells.
    """
    turns = [result[f"idle_t{turn}"] for turn in (2, 3, 4)]
    return {**result, "idle_t2_t4": sum(turns) / len(turns)}


def _standard(run: SimRun, sim: SimModule) -> dict[str, Any]:
    """Plays the videos' typical deck with your commander, same shuffles."""
    return _with_idle(
        sim.deck_test(
            lands=TYPICAL_LANDS,
            ramp=sim.ramp_mix(TYPICAL_RAMP),
            draw=sim.draw_mix(TYPICAL_DRAW),
            commander=run.deck["commander"],
            games=run.games,
            random_search=True,
            cmdr_ability=run.cmdr_ability,
        )
    )


def _run_your_deck(run: SimRun) -> None:
    """Your whole deck against the videos' typical deck, same shuffles."""
    sim = run.load("curve", "curve")
    yours = _whole_deck(run, sim)
    typical = _standard(run, sim)
    stats = [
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
        f"({TYPICAL_LANDS} lands, {TYPICAL_RAMP} ramp, {TYPICAL_DRAW} draw)",
        "yours / typical: "
        + "; ".join(
            f"{label} {spec.format(yours[key])} / {spec.format(typical[key])}"
            for label, key, spec in stats
        ),
        yours["spent_t1_t8"] - typical["spent_t1_t8"],
        value_label="mana spent T1-8, your deck minus the typical deck",
        details={
            "yours": _pick(yours, GAME_STATS + SPENT_BY_TURN + EMPTY_BY_TURN),
            "typical": _pick(
                typical, GAME_STATS + SPENT_BY_TURN + EMPTY_BY_TURN
            ),
            "typical_deck": {
                "lands": TYPICAL_LANDS,
                "ramp": TYPICAL_RAMP,
                "draw": TYPICAL_DRAW,
            },
        },
    )


def _run_land_sweep(run: SimRun) -> None:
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
        by_land_count[deck["lands"] + change] = _whole_deck(
            run, sim, lands=deck["lands"] + change, curve=changed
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
        details={
            "lands": deck["lands"],
            "best": best,
            "cost": cost,
            "by_lands": {
                lands: _pick(result, GAME_STATS)
                for lands, result in by_land_count.items()
            },
        },
    )


def _cuts(run: SimRun) -> list[tuple[str, str, int]]:
    """Returns the cards best-change may cut: (label, "land" or "spell", cost).

    A basic land (if the deck has one that isn't tapped or a fetch), the
    priciest spell, and a spell of the most common cost (the cheapest, on a
    tie) if that's a different cost.
    """
    deck = run.deck
    cuts = []
    if deck["lands"] > deck["tapped"] + deck["fetches"]:
        cuts.append(("a land", "land", 0))
    curve = run.spell_curve or {}
    spells = {cost: count for cost, count in curve.items() if count}
    if spells:
        priciest = max(spells)
        common = max(spells, key=lambda mv: (spells[mv], -mv))
        cuts.append(
            (f"your priciest spell ({priciest} mana)", "spell", priciest)
        )
        if common != priciest:
            cuts.append((f"a {common}-drop", "spell", common))
    return cuts


def _swapped(
    run: SimRun, sim: SimModule, cut: tuple[str, str, int], add: str
) -> dict[str, Any] | None:
    """Returns _whole_deck's changes for one swap, or None if it's no change.

    Args:
        run: The run.
        sim: The curve engine.
        cut: From _cuts.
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


def _run_best_change(run: SimRun) -> None:
    """The one-card swap that spends the most mana by turn 8.

    Every cut in _cuts against every add in ADDS, each played whole (tapped
    lands and all) with the same seed as your deck. The value is the best
    swap's gain; picking the best of many adds a little luck to it, so a
    gain inside its margin of error isn't one to act on.
    """
    sim = run.load("curve", "curve")
    yours = _whole_deck(run, sim)
    gains = []
    for cut in _cuts(run):
        for label, add in ADDS:
            changes = _swapped(run, sim, cut, add)
            if changes is None:
                continue
            result = _whole_deck(run, sim, **changes)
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
        details={
            "yours": yours["spent_t1_t8"],
            "smallest_gain": SMALLEST_GAIN,
            "swaps": [
                {"swap": swap, "t8": t8, "t12": t12} for t8, t12, swap in gains
            ],
        },
    )


def _plan_moves(run: SimRun, sim: SimModule) -> list[dict[str, Any]]:
    """Returns the changes the plan may make, each one card at a time.

    Each is {"cut": what goes (see health.cut_words), "add": the kind that
    comes in: "lands", "spell" (a 2-mana spell) or a ramp or draw kind}.
    Only changes the deck can make are listed: a cut the deck has cards
    for, green ramp in a green deck.
    """
    deck = run.deck
    spells = {cost: n for cost, n in (run.spell_curve or {}).items() if n}
    ramp = {kind: n for kind, n in run.ramp_counts(sim).items() if n}
    ramp.pop(sim.SOL, None)
    cuts: dict[str, dict[str, Any]] = {}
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
        common = max(spells, key=lambda mv: (spells[mv], -mv))
        cuts["common"] = {"what": "spell", "cost": common}
        priciest = max(spells)
        if priciest >= 5:
            cuts["priciest"] = {"what": "spell", "cost": priciest}
    green = "G" in (deck.get("colors") or "")
    pairs = [
        ("land", "draw2"),
        ("land", "engine"),
        ("ramp", "engine"),
        ("common", "engine"),
        ("priciest", "spell"),
        ("tapped", "lands"),
        ("common", "lands"),
        ("common", "rock"),
        ("common", "dork" if green else ""),
    ]
    return [
        {"cut": cuts[cut], "add": add}
        for cut, add in pairs
        if cut in cuts and add
    ]


def _planned(
    run: SimRun, sim: SimModule, steps: list[tuple[dict[str, Any], int]]
) -> dict[str, Any] | None:
    """Returns _whole_deck's changes for a plan, or None if it can't be made.

    Args:
        run: The run.
        sim: The curve engine.
        steps: (move from _plan_moves, how many cards) pairs.
    """
    deck = run.deck
    lands, tapped = deck["lands"], deck["tapped"]
    curve = dict(run.spell_curve or {})
    ramp, draw = run.ramp_counts(sim), run.draw_counts(sim)
    for move, count in steps:
        cut, add = move["cut"], move["add"]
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
        elif add == "spell":
            curve[2] = curve.get(2, 0) + count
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


def _plans(
    moves: list[dict[str, Any]],
) -> list[list[tuple[dict[str, Any], int]]]:
    """Returns every plan to try: each move alone, and every two together."""
    plans = [[(move, size)] for move in moves for size in PLAN_SIZES]
    for first, second in itertools.combinations(moves, 2):
        # Cutting a land to add a land undoes itself.
        undoes = (
            first["add"] == "lands" and second["cut"]["what"] == "land"
        ) or (second["add"] == "lands" and first["cut"]["what"] == "land")
        if not undoes:
            plans.append([(first, PLAN_PAIR), (second, PLAN_PAIR)])
    return plans


def _run_plan(run: SimRun) -> None:
    """The few changes that bring the deck's vital signs closest to healthy.

    Every plan from _plans is played whole, same shuffles as your deck, and
    judged by health.shortfall against the videos' typical deck with your
    commander. The value is how much of the shortfall the best plan closes;
    like best-change, picking the best of many adds a little luck to it.
    """
    sim = run.load("curve", "curve")
    standard = _standard(run, sim)
    yours = _whole_deck(run, sim)
    shortfall = health.shortfall(yours, standard)
    tried: list[dict[str, Any]] = []
    for plan in _plans(_plan_moves(run, sim)):
        changes = _planned(run, sim, plan)
        if changes is None:
            continue
        result = _whole_deck(run, sim, **changes)
        tried.append(
            {
                "steps": [
                    {"cut": move["cut"], "add": move["add"], "count": count}
                    for move, count in plan
                ],
                "cards": sum(count for _, count in plan),
                "shortfall": health.shortfall(result, standard),
                "result": _pick(result, GAME_STATS),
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
                f"cut {step['count']} {_cut_name(step['cut'])} for "
                f"{step['add']}"
                for step in plan["steps"]
            )
            + f": shortfall {plan['shortfall']:.2f}"
            for plan in best
        )
        + f" ({len(tried)} plans tried)"
    )
    run.add_row(
        "plan",
        "What few changes make your deck healthiest (its vital signs next "
        "to the videos' typical deck)?",
        answer,
        gain,
        value_label="shortfall from healthy, your deck minus the best plan",
        details={
            "standard": _pick(standard, GAME_STATS),
            "yours": _pick(yours, GAME_STATS),
            "shortfall": shortfall,
            "worth": PLAN_WORTH,
            "most_cards": max(*PLAN_SIZES, 2 * PLAN_PAIR),
            "plans": best,
            "tried": len(tried),
        },
    )


def _cut_name(cut: dict[str, Any]) -> str:
    """Names a plan's cut in the text report: "land", "rock", "3-drop"."""
    if cut["what"] == "spell":
        return f"{cut['cost']}-drop"
    if cut["what"] == "ramp":
        return str(cut["kind"])
    return "tapped land" if cut["what"] == "tapped" else "land"


def _run_slow_hand(run: SimRun) -> None:
    """Video 6: three lands and nothing to cast before turn 4."""
    sim = run.load("slow-hand", "slowhand")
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
        value_label="mana spent T1-8, keep minus mulligan",
        details=_keep_or_mulligan(
            result["keep"]["spent_t1_t8"], result["mulligan"]["spent_t1_t8"]
        ),
    )


def _run_solring(run: SimRun) -> None:
    """Video 7: one land and Sol Ring."""
    sim = run.load("solring", "solring")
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
        value_label="mana spent T1-8, keep minus mulligan",
        details=_keep_or_mulligan(
            keep["spent_t1_t8"],
            mulligan["spent_t1_t8"],
            stuck=(keep["stuck_t4"], mulligan["stuck_t4"]),
        ),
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
    sim = run.load("tapped", "tapped")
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
        value_label="mana spent T1-6, your lands minus all untapped",
        details={
            "tapped": deck["tapped"],
            "with_tapped": _pick(with_tapped, GAME_STATS),
            "all_untapped": _pick(all_untapped, GAME_STATS),
        },
    )


def _run_five_lands(run: SimRun) -> None:
    """Video 9: five lands and two spells."""
    sim = run.load("five-lands", "fivelands")
    result = sim.hand_test(lands=5, **run.mix_settings())
    run.add_row(
        "five-lands",
        "Five lands and two spells: keep?",
        f"keep: spent T1-8 {result['keep']['spent_t1_t8']:.1f}; mulligan: "
        f"{result['mulligan']['spent_t1_t8']:.1f}",
        result["keep"]["spent_t1_t8"] - result["mulligan"]["spent_t1_t8"],
        value_label="mana spent T1-8, keep minus mulligan",
        details=_keep_or_mulligan(
            result["keep"]["spent_t1_t8"], result["mulligan"]["spent_t1_t8"]
        ),
    )


def _run_bonus_01(run: SimRun) -> None:
    """Bonus 1: the turn your commander comes down, colors counted."""
    deck = run.deck
    sim = run.load("bonus-01-turn3-commander", "t3cmdr")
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
        # Two commanders are cast one at a time; abilities aren't in it.
        cmdr_ability=(
            {"partner": run.cmdr_ability["partner"]}
            if run.cmdr_ability and "partner" in run.cmdr_ability
            else None
        ),
    )
    by_turn = "  ".join(
        f"by T{turn}: {result[f'cmdr_by_t{turn}']:.0%}" for turn in (3, 4, 5, 6)
    )
    run.add_row(
        "bonus-01",
        (
            f"When are both your commanders ({classify.costs_text(deck)} "
            "mana) out (colors counted)?"
            if classify.is_pair(deck)
            else f"When does your {deck['commander']}-mana commander come "
            "down (colors counted)?"
        ),
        f"{by_turn}; average turn {result['cmdr_turn']:.2f}",
        result["cmdr_turn"],
        value_label="average turn your commander comes down",
        details={
            "commander": deck["commander"],
            "turn": result["cmdr_turn"],
            "by_turn": {
                turn: result[f"cmdr_by_t{turn}"] for turn in (3, 4, 5, 6)
            },
        },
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
    sim = run.load("bonus-04-deck-thinning", "thin")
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
        value_label="spells drawn T1-8, with your fetch lands minus without",
        details={
            "fetches": deck["fetches"],
            "with": with_fetches["spell_draws_t1_t8"],
            "without": no_fetches["spell_draws_t1_t8"],
        },
    )


def _run_missing_color(run: SimRun) -> None:
    """Video 10: three lands of one color and none of your other.

    Real colored mana, with your lands' real colors: three lands that make
    only your main color and four random spells. It plays the typical ramp
    and draw mix (as slow-hand does) and colored pips spread like the video's
    deck; your commander's ability isn't in it. Two commanders are cast one
    at a time, each paying one pip of each of its own colors.
    """
    deck = run.deck
    sim = run.load("missing-color", "missingcolor")
    setup = missing_color_deck(deck)
    colors, main = setup["colors"], setup["main"]
    missing = "".join(color for color in colors if color != main)
    pair: dict[str, Any] = {}
    if classify.is_pair(deck) and deck.get("commander_colors"):
        first_colors, second_colors = deck["commander_colors"]
        pair = {
            "cmdr_colors": first_colors,
            "partner": (min(deck["commander_costs"]), second_colors),
        }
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
        **pair,
    )
    keep, mulligan = result["keep"], result["mulligan"]
    run.add_row(
        "missing-color",
        f"Three {main} lands, no {missing} ({setup['duals']} of your lands "
        f"make every color): keep?",
        f"keep: all colors by T4 {keep['colors_by_t4']:.0%}, "
        f"{'both commanders out' if pair else 'commander'} turn "
        f"{keep['cmdr_turn']:.2f}, spent T1-8 {keep['spent_t1_t8']:.1f}; "
        f"mulligan: {mulligan['colors_by_t4']:.0%}, "
        f"{mulligan['cmdr_turn']:.2f}, {mulligan['spent_t1_t8']:.1f}",
        keep["spent_t1_t8"] - mulligan["spent_t1_t8"],
        value_label="mana spent T1-8, keep minus mulligan",
        details=dict(
            _keep_or_mulligan(keep["spent_t1_t8"], mulligan["spent_t1_t8"]),
            main=main,
            missing=missing,
            colors_by_t4=(keep["colors_by_t4"], mulligan["colors_by_t4"]),
        ),
    )


RUNNERS: dict[str, Callable[[SimRun], None]] = {
    "your-deck": _run_your_deck,
    "land-sweep": _run_land_sweep,
    "best-change": _run_best_change,
    "plan": _run_plan,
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
