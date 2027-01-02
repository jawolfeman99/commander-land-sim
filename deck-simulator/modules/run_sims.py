"""Asks every question about a deck, and says how sure each answer is.

The deck comes as a profile: counts of lands, ramp, draw and a spell curve
(see classify.profile). Each question (questions/) plays it in a sim, and its
answer becomes one row of the report. This module hands out the games and
makes the rows; what's asked, and how, is in the questions' own files.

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
"""

import concurrent.futures
import concurrent.futures.process
import contextlib
import dataclasses
import multiprocessing
import os
import signal
import threading
import traceback
from collections.abc import Callable, Iterable, Iterator
from typing import Any, NamedTuple

from modules import (
    batch_math,
    classify,
    question,
    questions,
    sim_loader,
    sim_rows,
    sim_run,
    wording,
)

# Every question's folder, in the order they run and print.
SIMS = list(questions.QUESTIONS)
# With until_sure: stop once the margin is this share of the value or less.
SURE = 0.1
# With until_sure, games are played in small batches so a clear answer can
# stop after a few thousand: each batch is a fortieth of the games but at
# least 100, and each round plays 2 to 8 batches (2 is the fewest that gives
# a margin of error).
SURE_SHARE = 40
SURE_MIN_BATCH = 100
SURE_ROUND = (2, 8)
# The most processes Windows lets a program wait on at once, which is the most
# ProcessPoolExecutor takes there.
MOST_WORKERS = 61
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


def _failure(error: Exception) -> Failure:
    """Keeps an error's name and the lines of code that led to it."""
    return Failure(
        wording.without_home(f"{type(error).__name__}: {error}"),
        wording.without_home("".join(traceback.format_exception(error))),
    )


def _play_batch(job: Job) -> Outcome:
    """Plays one batch of one sim (in a worker process).

    Args:
        job: The batch.

    Returns:
        The results of every game-playing call, in order, or the error that
        stopped the question.
    """
    folder, deck, games, batch_games, seed = job
    run = sim_run.new_run(deck, games)
    run.batch_games = batch_games
    run.batch_seed = seed
    try:
        questions.QUESTIONS[folder].ask(run)
    except Exception as error:
        # One odd deck shouldn't stop the other sims.
        return _failure(error)
    return run.calls


def _replayed(
    run: sim_run.SimRun, folder: str, calls: list[Any]
) -> question.Answer[Any]:
    """Asks a question again with recorded results, in place of playing."""
    replay = dataclasses.replace(run, replay=iter(calls), calls=[])
    return questions.QUESTIONS[folder].ask(replay)


def _value(answer: question.Answer[Any]) -> float | str:
    """Returns the number an answer turns on, as its row has it."""
    value = answer.value
    return round(value, 4) if isinstance(value, float) else value


def _margin(
    run: sim_run.SimRun, folder: str, played: list[list[Any]]
) -> float | None:
    """Returns the margin of error of a sim's value, or None with one batch."""
    if len(played) < 2:
        return None
    return batch_math.margin(
        [_value(_replayed(run, folder, batch)) for batch in played]
    )


def _is_sure(run: sim_run.SimRun, folder: str, played: list[list[Any]]) -> bool:
    """Says whether a sim's margin is already under SURE of its value.

    A question that can't read the averaged results counts as sure: playing
    more won't help, and _answered says what went wrong.
    """
    try:
        value = _value(_replayed(run, folder, batch_math.combine(played)))
        margin = _margin(run, folder, played)
    except Exception:
        return True
    if margin is None or not isinstance(value, (int, float)):
        return True
    return margin <= SURE * abs(value)


def _no_answer(folder: str, why: str, trace: str = "") -> sim_rows.Row:
    """Returns the row of a sim that wasn't played, or failed.

    Args:
        folder: The sim.
        why: What its row says instead of an answer.
        trace: The full error, if there was one.
    """
    row: sim_rows.Row = {
        "folder": folder,
        "question": questions.QUESTIONS[folder].text,
        "answer": why,
        "value": "",
        "value_label": "",
        "margin": "",
        "games": "",
        "details": None,
    }
    if trace:
        row["error"] = trace
    return row


def _failed(folder: str, failure: Failure) -> sim_rows.Row:
    """Returns the row of a sim that couldn't run."""
    return _no_answer(
        folder, f"couldn't run on this deck ({failure.reason})", failure.trace
    )


def _answered(
    run: sim_run.SimRun, folder: str, played: list[list[Any]], batch_games: int
) -> sim_rows.Row:
    """Returns a sim's row: its answer from the averaged batches, and margin.

    The question reads the averaged results, which no batch produced itself;
    if it fails on them, the sim gets a "couldn't run" row like any other
    error, and the other sims are still reported.
    """
    asked = questions.QUESTIONS[folder]
    try:
        margin = _margin(run, folder, played)
        answer = _replayed(run, folder, batch_math.combine(played))
    except Exception as error:
        # One odd deck shouldn't stop the other sims.
        return _failed(folder, _failure(error))
    # Only a number with a name has a margin; a single run has none.
    measured = bool(answer.value_label) and len(played) > 1
    return {
        "folder": folder,
        "question": answer.question or asked.text,
        "answer": answer.text,
        "value": _value(answer),
        "value_label": answer.value_label,
        "margin": round(margin, 4) if measured and margin is not None else "",
        "games": batch_games * len(played) if measured else "",
        "details": answer.details,
    }


class _Schedule:
    """Hands out each sim's batches, and gives its row once it's done.

    Batches finish in any order (on several cores); results wait here until
    every sim before them in SIMS order has its row, so rows come out in
    order. With until_sure, a sim whose answer isn't clear yet gets another
    round of batches.

    Attributes:
        run: The deck and its settings.
        order: The sims asked for, in SIMS order.
        results: Each playable sim's batch results so far, by seed.
        errors: The first error each failing sim hit.
        waiting: Batches handed out and not yet back, per sim.
        played: Batches back so far, from every sim.
        ready: How many of the sims have given their row.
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
            run: The deck and its settings.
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
        playable = [
            folder
            for folder in order
            if not questions.QUESTIONS[folder].cannot_run(run.deck)
        ]
        self.results: dict[str, dict[int, list[Any]]] = {
            f: {} for f in playable
        }
        self.errors: dict[str, Failure] = {}
        self.next_seed = dict.fromkeys(playable, 1)
        self.waiting = dict.fromkeys(playable, 0)
        self.ready = 0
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

    def rows(self) -> Iterator[sim_rows.Row]:
        """Yields the row of every finished sim whose turn it is."""
        while self.ready < len(self.order):
            folder = self.order[self.ready]
            if self.waiting.get(folder):
                return
            self.ready += 1
            yield self._row(folder)

    def _row(self, folder: str) -> sim_rows.Row:
        """Returns a finished sim's row, or why it has no answer."""
        reason = questions.QUESTIONS[folder].cannot_run(self.run.deck)
        if reason:
            return _no_answer(folder, f"skipped: {reason}")
        if folder in self.errors:
            return _failed(folder, self.errors[folder])
        return _answered(
            self.run, folder, self.in_seed_order(folder), self.batch_games
        )


def _batch_sizes(games: int, count: int, until_sure: bool) -> tuple[int, int]:
    """Works out (batches per round, games per batch)."""
    if until_sure:
        fewest, most = SURE_ROUND
        count = max(min(fewest, games), min(most, games // SURE_MIN_BATCH))
        # Never more games than asked for.
        size = max(SURE_MIN_BATCH, games // SURE_SHARE)
        return count, min(size, games // count)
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


def _follow_main() -> None:
    """Has a worker process end when the main program does.

    Ctrl+C reaches every process in the window. Only the main program should
    act on it: it stops the workers itself (_worker_pool). If it's closed or
    killed there's no time for that, and workers left alone would wait for
    batches, and hold their memory, until the computer restarts.
    """
    signal.signal(signal.SIGINT, signal.SIG_IGN)
    main = multiprocessing.parent_process()
    if main:

        def end_with_it() -> None:
            main.join()
            os._exit(1)

        threading.Thread(target=end_with_it, daemon=True).start()


@contextlib.contextmanager
def _worker_pool(
    workers: int | None,
) -> Iterator[concurrent.futures.Executor]:
    """Starts processes to play in, and ends them at once if it's stopped.

    The pool alone would play every batch it was given first, which can take
    minutes after Ctrl+C.
    """
    others = multiprocessing.active_children()
    with concurrent.futures.ProcessPoolExecutor(
        workers and min(workers, MOST_WORKERS), initializer=_follow_main
    ) as pool:
        try:
            yield pool
        except BaseException:
            for process in multiprocessing.active_children():
                if process not in others:
                    process.terminate()
            raise


def _play_here(
    schedule: _Schedule, pending: list[Job]
) -> Iterator[sim_rows.Row]:
    """Plays the batches one after another in this process."""
    while pending:
        job = pending.pop(0)
        pending += schedule.take(job, _play_batch(job))
        yield from schedule.rows()


def _play_all(
    schedule: _Schedule, workers: int | None
) -> Iterator[sim_rows.Row]:
    """Plays every batch the schedule hands out, until none are left.

    If the computer stops one of the processes, none of them can go on: the
    sims already done keep their answers, and the others' rows say why not.
    If it can't start them at all (it's out of memory), the batches are
    played in this process.

    Args:
        schedule: Hands out the batches and takes their results.
        workers: Processes to play in; 1 (or a single batch) plays in this
            process.

    Yields:
        Each sim's row, in SIMS order, as soon as it's done.
    """
    pending = schedule.first_jobs()
    if workers == 1 or len(pending) <= 1:
        yield from _play_here(schedule, pending)
    else:
        started = False
        try:
            with _worker_pool(workers) as pool:
                running = {_start(pool, job): job for job in pending}
                started = True
                while running:
                    done, _ = concurrent.futures.wait(
                        running, return_when=concurrent.futures.FIRST_COMPLETED
                    )
                    for future in done:
                        played = running.pop(future)
                        for job in schedule.take(played, _outcome(future)):
                            running[_start(pool, job)] = job
                    yield from schedule.rows()
        # Linux without shared memory says NotImplementedError.
        except (OSError, NotImplementedError):
            if started:
                raise
            yield from _play_here(schedule, pending)
    # The rows of any sims skipped at the end, which no batch leads to.
    yield from schedule.rows()


def run_all(
    deck: classify.Profile,
    games: int = 20000,
    which: Iterable[str] | None = None,
    batches: int = 10,
    workers: int | None = None,
    until_sure: bool = False,
    progress: Callable[[int, int], object] | None = None,
) -> list[sim_rows.Row]:
    """Runs the deck through every sim (or the ones named).

    A sim the deck can't feed (no lands, too few for its sample hand) is
    skipped with a reason, and one that errors is reported on its row instead
    of stopping the run.

    Args:
        deck: A profile from classify.profile.
        games: Games per sim (the most, with until_sure).
        which: Folders to run (see SIMS); all if not given.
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
    run = sim_run.new_run(deck, games)
    schedule = _Schedule(
        run,
        [folder for folder in SIMS if folder in chosen],
        sizes,
        seeded=sizes[0] > 1 or until_sure,
        until_sure=until_sure,
        progress=progress,
    )
    rows: sim_rows.Rows = {}
    for row in _play_all(schedule, workers):
        rows[row["folder"]] = row
    return list(rows.values())


def mix_note(deck: classify.Profile) -> str:
    """Says so when the mix sims play less ramp or draw than the deck has.

    Args:
        deck: The profile to be played. No game is, for this.

    Returns:
        A note for the report, or "" if they play all of it.
    """
    run = sim_run.new_run(deck, games=0)
    if (run.mix_ramp, run.mix_draw) == (deck["ramp"], deck["draw"]):
        return ""
    curve = sim_loader.load("curve", "curve")
    return (
        f"Note: the opening hands played with the videos' typical ramp and "
        f"draw have at most {len(curve.RAMP_ORDER)} ramp and "
        f"{len(curve.DRAW_ORDER)} draw cards; your deck has "
        f"{deck['ramp']} and {deck['draw']}, so they play {run.mix_ramp} "
        f"and {run.mix_draw}."
    )
