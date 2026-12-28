"""Plays your whole deck as it is, on the curve engine.

The questions about your deck itself all play it here: as it is, with a few
cards changed, or next to the videos' typical deck, which the report calls the
benchmark deck. Every deck plays the same shuffles, so your deck has the same
numbers in each.

Typical use:

    sim = run.load("curve", "curve")
    yours = whole_deck.play(run, sim)
    typical = whole_deck.play_typical(run, sim)
    one_more_land = whole_deck.play(run, sim, {"lands": 38})
"""

from typing import Any, TypedDict

from modules import batch_math, deckfile, sim_loader, sim_rows, sim_run


class TypicalDeck(TypedDict):
    """What the videos' typical deck (the benchmark deck) is made of.

    Attributes:
        lands: How many lands.
        ramp: How many ramp cards.
        draw: How many card draw spells.
        avg: What its cards that aren't lands cost on average.
    """

    lands: int
    ramp: int
    draw: int
    avg: float


def _typical_deck(lands: int, ramp: int, draw: int) -> TypicalDeck:
    """Describes a deck of the videos' mix of ramp and draw, and their curve."""
    engine = sim_loader.load("curve", "curve")
    cards = engine.build_deck(
        lands, engine.ramp_mix(ramp), engine.draw_mix(draw)
    )
    return TypicalDeck(
        lands=lands,
        ramp=ramp,
        draw=draw,
        avg=round(engine.avg_mv(cards), 2),
    )


# The videos' typical deck.
TYPICAL = _typical_deck(lands=36, ramp=8, draw=10)


def card_counts(deck: TypicalDeck) -> list[int]:
    """Counts a typical deck's lands, ramp, card draw and other spells."""
    counts = [deck["lands"], deck["ramp"], deck["draw"]]
    return [*counts, deckfile.SIM_LIBRARY - sum(counts)]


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
    settings = run.deck_settings() | {
        "ramp": run.ramp_counts(sim),
        "draw": run.draw_counts(sim),
        "tapped": deck["tapped"],
        "fetches": deck["untapped_fetches"],
        "mana_budget": True,
        "partners": deck.get("partners", []),
    }
    return _play(run, sim, settings | (changes or {}))


def _play(
    run: sim_run.SimRun, sim: sim_run.SimModule, settings: dict[str, Any]
) -> sim_rows.GameStats:
    """Plays a deck, counting the mana your commander's ability could use."""
    sink = run.deck.get("commander_sink", 0)
    return _stats(sim.deck_test(**settings, spare=sink), sink)


def _stats(result: dict[str, Any], sink: int) -> sim_rows.GameStats:
    """Reads a game summary, each batch's too, and adds up idle_t2_t4.

    That's the share of turns 2-4 in which nothing is cast. Ramp, card draw
    and the commander count, unlike in no_spell_t1_t4, which counts only the
    deck's other spells.
    """
    turns = [result[f"idle_t{turn}"] for turn in (2, 3, 4)]
    stats = sim_rows.game_stats(
        {**result, "idle_t2_t4": sum(turns) / len(turns)}, sink
    )
    batches = [
        _stats(batch, sink) for batch in result.get(batch_math.BATCHES, [])
    ]
    if batches:
        stats["by_batch"] = {
            key: [batch[key] for batch in batches] for key in sim_rows.STAT_KEYS
        }
    return stats


def play_typical(
    run: sim_run.SimRun, sim: sim_run.SimModule
) -> sim_rows.GameStats:
    """Plays the videos' typical deck with your commander, same shuffles."""
    settings = run.deck_settings() | {
        "lands": TYPICAL["lands"],
        "ramp": sim.ramp_mix(TYPICAL["ramp"]),
        "draw": sim.draw_mix(TYPICAL["draw"]),
        # The videos' own spells, not yours.
        "curve": None,
        "mana_budget": True,
    }
    return _play(run, sim, settings)
