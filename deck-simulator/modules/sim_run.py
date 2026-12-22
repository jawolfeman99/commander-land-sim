"""What every question the sims answer is built from.

A Question is one row of the report: its name, what it asks, and a function
that plays the deck and adds the answer (its runner). A runner gets a SimRun:
the deck, the settings, and load(), which gives it a video's sim. The
questions themselves are in whole_deck.py and plans.py (your deck as it is)
and video_decks.py and video_hands.py (each video's own question);
run_sims.py lists them and plays them.

How a runner's games are split into batches without changing the runner:
SimRun.load() hands it a stand-in for the sim module that plays each batch
and records the results (Plays). The runner then replays the recorded
results, once averaged for the answer and once per batch for the margin of
error, which costs nothing because no games are played again. So a runner
must make the same calls whatever their results are.

Typical use:

    def _run_mine(run: sim_run.SimRun) -> None:
        sim = run.load("my-video", "mysim")
        result = sim.deck_test(lands=run.deck["lands"], games=run.games)
        run.add_row("my-video", "What I ask", "The answer", result["value"])

    MINE = sim_run.Question("my-video", "What I ask", _run_mine)
"""

import dataclasses
import functools
import importlib.util
import os
import sys
import types
from collections.abc import Callable, Iterator
from typing import Any

import modules
from modules import abilities, classify, scryfall, sim_rows

# The sim functions that play games: their games are split into batches.
PLAYS = {"simulate", "deck_test", "hand_test"}
# Anything SimRun.load() returns: a sim module or its stand-in.
SimModule = Any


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
            (slow-hand, solring, tapped, five-lands, missing-color, colors),
            which goes up to 24 of each (curve.RAMP_ORDER).
        mix_draw: Draw count for those sims, capped the same way.
        rows: The report so far.
    """

    deck: classify.Profile
    games: int
    log: scryfall.Log
    spell_curve: dict[int, int] | None
    cmdr_ability: abilities.CommanderAbility | None
    mix_ramp: int
    mix_draw: int
    rows: list[sim_rows.Row] = dataclasses.field(default_factory=list)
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
        return Plays(load(folder, module_name), self)

    def add_row(
        self,
        folder: str,
        question: str,
        answer: str,
        value: float | str = "",
        value_label: str = "",
        details: sim_rows.Details | None = None,
    ) -> None:
        """Adds one sim's answer to the report and logs it.

        Args:
            folder: The question's folder (Question.folder).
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
                "details": details,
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


class Plays:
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


@dataclasses.dataclass(frozen=True)
class Question:
    """One question the sims answer about a deck: a row of the report.

    Attributes:
        folder: Its name: the video's folder, or a name of its own for the
            questions about your deck as it is ("your-deck").
        text: What it asks, for a row that's skipped or fails (a row that
            runs may name the deck's own numbers instead).
        runner: Plays the deck and adds the row.
        hand: The sample hand it deals: (lands, other cards) it takes from
            the deck. None if it plays whole games.
        share: It plays one game for this many of the games asked for. The
            plan plays dozens of whole decks, and plans that close to each
            other count as a tie anyway.
        needs: Says why it can't play a deck, or "" if it can, past what
            cannot_run checks for every question.
    """

    folder: str
    text: str
    runner: Callable[[SimRun], None]
    hand: tuple[int, int] | None = None
    share: int = 1
    needs: Callable[[classify.Profile], str] | None = None

    def cannot_run(self, deck: classify.Profile) -> str:
        """Says why this question can't be asked of a deck, or ""."""
        lands, spells = deck["lands"], deck["cards"] - deck["lands"]
        if not lands:
            return "your deck has no lands"
        if not spells:
            return "your deck is all lands"
        if self.hand:
            hand_lands, hand_spells = self.hand
            if lands < hand_lands:
                return (
                    f"the hand needs {hand_lands} lands and your deck has "
                    f"{lands}"
                )
            if spells < hand_spells:
                return (
                    f"the hand needs {hand_spells} nonland cards and your "
                    f"deck has {spells}"
                )
        return self.needs(deck) if self.needs else ""
