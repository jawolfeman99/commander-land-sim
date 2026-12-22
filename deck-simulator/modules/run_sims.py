"""Runs a deck through every sim, each asking its question.

The deck comes as a profile: counts of lands, ramp, draw and a spell curve
(see classify.profile). Each question turns it into its sim's settings and
the sim's answer into one row of the report. This module lists the questions
and plays them; they're written in whole_deck.py, plans.py, trade_offs.py,
video_decks.py and video_hands.py (sim_run.py holds what they share).

Batches and the margin of error: each sim's games are split into batches
(10 by default) with their own seeds, 1, 2, 3 and so on, and every batch of
every sim runs on its own processor core. The answer is worked out from the
batches' averaged results; how much the batches disagree gives the margin
of error (95%) on the row's value. One batch is the single run the videos
made (seed 1). With until_sure, batches are added until the margin is under
a tenth of the value, so a clear answer stops early.

Typical use:

    rows = run_sims.run_all(profile, games=20000)
    rows[0]["question"], rows[0]["answer"], rows[0]["margin"]

Adding a question: write its runner and its Question next to the others (see
sim_run.py), the shape of its details in sim_rows.py, and add it to
QUESTIONS here.
"""

import concurrent.futures
import concurrent.futures.process
import dataclasses
import traceback
from collections.abc import Callable, Iterable
from typing import Any, NamedTuple

from modules import (
    batch_math,
    classify,
    plans,
    scryfall,
    sim_rows,
    sim_run,
    trade_offs,
    video_decks,
    video_hands,
    whole_deck,
)

# Every question by its folder, in the report's order.
QUESTIONS: dict[str, sim_run.Question] = {
    question.folder: question
    for question in (
        whole_deck.YOUR_DECK,
        whole_deck.LAND_SWEEP,
        whole_deck.BEST_CHANGE,
        plans.PLAN,
        trade_offs.TRADE_OFFS,
        video_decks.LANDSIM,
        video_hands.TWO_LAND_HAND,
        video_decks.RAMP,
        video_decks.CARD_DRAW,
        video_decks.CURVE,
        video_hands.SLOW_HAND,
        video_hands.SOL_RING,
        video_decks.TAPPED,
        video_hands.FIVE_LANDS,
        video_decks.COMMANDER_TURN,
        video_decks.THINNING,
        video_hands.MISSING_COLOR,
        video_decks.FIXING,
    )
}
SIMS = list(QUESTIONS)
# With until_sure: stop once the margin is this share of the value or less.
SURE = 0.1
# With until_sure, games are played in small batches so a clear answer can
# stop after a few thousand: each batch is a fortieth of the games but at
# least 100, and each round plays 2 to 8 batches (2 is the fewest that gives
# a margin of error).
SURE_SHARE = 40
SURE_MIN_BATCH = 100
SURE_ROUND = (2, 8)
# A batch to play: (folder, deck, games, the batch's games, its seed or None
# for the single run).
Job = tuple[str, classify.Profile, int, int, int | None]


class Failure(NamedTuple):
    """Why a sim couldn't play a deck.

    Attributes:
        reason: In a few words, for its row.
        trace: The full error, for whoever fixes it; "" if there isn't one.
    """

    reason: str
    trace: str = ""


# What a batch gives: every game-playing call's result, or its error.
Outcome = list[Any] | Failure
# A batch being played in another process.
Played = concurrent.futures.Future[Outcome]
# When the computer stops a process that plays a sim.
STOPPED = Failure(
    "the computer stopped a process playing it, maybe for lack of memory; "
    "try again with --workers 1"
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


def _failure(error: Exception) -> Failure:
    """Keeps an error's name and the lines of code that led to it."""
    return Failure(
        f"{type(error).__name__}: {error}",
        "".join(traceback.format_exception(error)),
    )


def _add_failure(run: sim_run.SimRun, folder: str, failure: Failure) -> None:
    """Adds the row of a sim that couldn't run."""
    run.add_row(
        folder,
        QUESTIONS[folder].text,
        f"couldn't run on this deck ({failure.reason})",
        error=failure.trace,
    )


def _play_batch(job: Job) -> Outcome:
    """Plays one batch of one sim (in a worker process).

    Args:
        job: The batch.

    Returns:
        The results of every game-playing call, in order, or the error that
        stopped the runner.
    """
    folder, deck, games, batch_games, seed = job
    question = QUESTIONS[folder]
    run = sim_run.new_run(
        deck, max(1, games // question.share), log=lambda _: None
    )
    run.batch_games = max(1, batch_games // question.share)
    run.batch_seed = seed
    try:
        question.runner(run)
    except Exception as error:
        # One odd deck shouldn't stop the other sims.
        return _failure(error)
    return run.calls


def _replayed_value(run: sim_run.SimRun, folder: str, calls: list[Any]) -> Any:
    """Replays recorded results through a runner and returns its value."""
    scratch = dataclasses.replace(
        run, log=lambda _: None, rows=[], replay=iter(calls), calls=[]
    )
    QUESTIONS[folder].runner(scratch)
    return scratch.rows[-1]["value"] if scratch.rows else ""


def _is_sure(run: sim_run.SimRun, folder: str, played: list[list[Any]]) -> bool:
    """Says whether a sim's margin is already under SURE of its value.

    A runner that can't read the averaged results counts as sure: playing
    more won't help, and _report says what went wrong.
    """
    try:
        value = _replayed_value(run, folder, batch_math.combine(played))
        margin = batch_math.margin(
            [_replayed_value(run, folder, batch) for batch in played]
        )
    except Exception:
        return True
    if margin is None or not isinstance(value, (int, float)):
        return True
    return margin <= SURE * abs(value)


def _report(
    run: sim_run.SimRun, folder: str, played: list[list[Any]], batch_games: int
) -> None:
    """Adds a sim's row: its answer from the averaged batches, and margin.

    The runner reads the averaged results, which no batch produced itself; if
    it fails on them, the sim gets a "couldn't run" row like any other error,
    and the other sims are still reported.
    """
    question = QUESTIONS[folder]
    rows_before = len(run.rows)
    try:
        run.margin = None
        if len(played) > 1:
            run.margin = batch_math.margin(
                [_replayed_value(run, folder, batch) for batch in played]
            )
        run.games_played = (
            max(1, batch_games // question.share) * len(played)
            if len(played) > 1
            else None
        )
        run.replay = iter(batch_math.combine(played))
        question.runner(run)
    except Exception as error:
        # One odd deck shouldn't stop the other sims.
        del run.rows[rows_before:]
        _add_failure(run, folder, _failure(error))
    finally:
        run.replay, run.margin, run.games_played = None, None, None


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
        run: sim_run.SimRun,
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
        playable = [f for f in order if not QUESTIONS[f].cannot_run(run.deck)]
        self.results: dict[str, dict[int, list[Any]]] = {
            f: {} for f in playable
        }
        self.errors: dict[str, Failure] = {}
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

    def take(self, job: Job, outcome: Outcome) -> list[Job]:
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
        if isinstance(outcome, Failure):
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
            question = QUESTIONS[folder]
            reason = question.cannot_run(self.run.deck)
            if reason:
                self.run.add_row(folder, question.text, f"skipped: {reason}")
            elif self.waiting[folder]:
                return
            elif folder in self.errors:
                _add_failure(self.run, folder, self.errors[folder])
            else:
                _report(
                    self.run,
                    folder,
                    self.in_seed_order(folder),
                    self.batch_games,
                )
            self.reported += 1


def _batch_sizes(games: int, count: int, until_sure: bool) -> tuple[int, int]:
    """Works out (batches per round, games per batch)."""
    if until_sure:
        fewest, most = SURE_ROUND
        return (
            max(fewest, min(most, games // SURE_MIN_BATCH)),
            max(SURE_MIN_BATCH, games // SURE_SHARE),
        )
    count = max(1, min(count, games))
    return count, games // count


def _start(pool: concurrent.futures.Executor, job: Job) -> Played:
    """Gives a batch to one of the pool's processes to play."""
    try:
        return pool.submit(_play_batch, job)
    except concurrent.futures.process.BrokenProcessPool as error:
        failed: Played = concurrent.futures.Future()
        failed.set_exception(error)
        return failed


def _outcome(played: Played) -> Outcome:
    """Returns a batch's results, or the error that stopped it."""
    try:
        return played.result()
    except concurrent.futures.process.BrokenProcessPool:
        return STOPPED


def _play_all(schedule: _Schedule, workers: int | None) -> None:
    """Plays every batch the schedule hands out, until none are left.

    If the computer stops one of the processes, none of them can go on: the
    sims already done keep their answers, and the others' rows say why not.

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
        running = {_start(pool, job): job for job in pending}
        while running:
            done, _ = concurrent.futures.wait(
                running, return_when=concurrent.futures.FIRST_COMPLETED
            )
            for future in done:
                played = running.pop(future)
                for job in schedule.take(played, _outcome(future)):
                    running[_start(pool, job)] = job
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
) -> list[sim_rows.Row]:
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
        One row per sim, in SIMS order.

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
    run = sim_run.new_run(deck, games, log)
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


def _note_mix(run: sim_run.SimRun) -> None:
    """Notes when the mix sims play less ramp or draw than the deck has."""
    deck = run.deck
    if (run.mix_ramp, run.mix_draw) == (deck["ramp"], deck["draw"]):
        return
    curve = sim_run.load("curve", "curve")
    run.log(
        f"Note: slow-hand, solring, tapped, five-lands, missing-color and "
        f"colors play at most {len(curve.RAMP_ORDER)} ramp and "
        f"{len(curve.DRAW_ORDER)} draw cards; your deck has "
        f"{deck['ramp']} and {deck['draw']}, so they play {run.mix_ramp} "
        f"and {run.mix_draw}."
    )
