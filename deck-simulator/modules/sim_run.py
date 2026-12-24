"""What a question plays with: the deck, its settings and the videos' sims.

A question's ask function (question.Question.ask) gets a SimRun: the deck, the
settings, and load(), which hands it a video's sim.

How its games are split into batches without changing the question: load()
gives it a stand-in for the sim module that plays each batch and records the
results (Plays). The question is then asked again with the recorded results,
once averaged for the answer and once per batch for the margin of error, which
costs nothing because no games are played again. So a question must make the
same calls whatever their results are.

Typical use:

    run = sim_run.new_run(profile, games=20000)
    sim = run.load("tapped", "tapped")
    sim.deck_test(tapped=run.deck["tapped"], **run.deck_settings())
"""

import dataclasses
import functools
import types
from collections.abc import Callable, Iterator
from typing import Any

from modules import abilities, classify, sim_loader

# The sim functions that play games: their games are split into batches.
PLAYS = {"simulate", "deck_test", "hand_test"}
# Anything SimRun.load() returns: a sim module or its stand-in.
SimModule = Any


@dataclasses.dataclass
class SimRun:
    """What a question needs to play a deck.

    Attributes:
        deck: The deck's profile (classify.profile).
        games: Games per sim run.
        spell_curve: The deck's other spells by mana value. Sims given it
            build their library from it instead of their typical curve (they
            stretch or shrink it to fit); None if the deck has none.
        cmdr_ability: What the commander does once cast
            (abilities.commander_ability): a card a turn, mana a turn, a card
            when cast. Every sim with a commander that keeps playing after
            it's cast counts it; landsim and two-land-hand have no commander,
            and bonus-01 only asks when it's cast.
        mix_ramp: Ramp count for the sims that play the videos' typical mix
            (mix_settings), which goes up to 24 of each (curve.RAMP_ORDER).
        mix_draw: Draw count for those sims, capped the same way.
        batch_games: The games of the batch being played.
        batch_seed: Its seed, or None for the single run.
        calls: The results recorded so far, one for each call into a sim.
        replay: Recorded results to answer from, in place of playing.
    """

    deck: classify.Profile
    games: int
    spell_curve: dict[int, int] | None
    cmdr_ability: abilities.CommanderAbility | None
    mix_ramp: int
    mix_draw: int
    batch_games: int = 0
    batch_seed: int | None = None
    calls: list[Any] = dataclasses.field(default_factory=list)
    replay: Iterator[Any] | None = None

    def load(self, folder: str, module_name: str) -> SimModule:
        """Loads a sim behind a stand-in that batches its games."""
        return Plays(sim_loader.load(folder, module_name), self)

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

    def deck_settings(self) -> dict[str, Any]:
        """Returns the settings shared by the sims that play your own deck.

        A question adds your ramp and draw the way its sim takes them: by
        kind (ramp_counts, draw_counts), or just how many.
        """
        return {
            "lands": self.deck["lands"],
            "curve": self.spell_curve,
            "commander": self.deck["commander"],
            "games": self.games,
            # A search finds a random land, as in a real game. The older
            # videos' sims take the next one in the library unless told.
            "random_search": True,
            "cmdr_ability": self.cmdr_ability,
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


def new_run(deck: classify.Profile, games: int) -> SimRun:
    """Makes the SimRun a deck's questions are asked with."""
    curve = sim_loader.load("curve", "curve")
    # A deck with more ramp or draw than the typical mix holds (Ovika's 32
    # mana rocks) plays 24 there.
    return SimRun(
        deck=deck,
        games=games,
        spell_curve=dict(deck["curve"]) or None,
        cmdr_ability=deck.get("commander_ability") or None,
        mix_ramp=min(deck["ramp"], len(curve.RAMP_ORDER)),
        mix_draw=min(deck["draw"], len(curve.DRAW_ORDER)),
    )
