"""Checks the program as a whole: it runs, and it fails cleanly.

It has to go from a decklist to a report, do the same on every machine, and
say what's wrong when something is.
"""

import contextlib
import dataclasses
import io
import json
import multiprocessing
import os
import pathlib
import shutil
import subprocess
import sys
import tempfile
import threading
import time
import types
import urllib.request
import webbrowser
from collections.abc import Callable, Iterator, Sequence
from typing import Any
from unittest import mock

import analyze
import modules
from modules import (
    abilities,
    browser,
    console,
    deck_results,
    decklinks,
    legality,
    options,
    questions,
    result_pages,
    results,
    run_sims,
    safe_write,
    scryfall,
    sim_loader,
    sim_run,
    staging,
)
from tests.checks import support

# What a check leaves in its results folder: without the sims, and with them.
SORTED_FILES = {
    result_pages.REPORT,
    result_pages.DECKLIST,
    result_pages.LIST_FILE,
    result_pages.TEXT_FILE,
    f"{results.DATA}/{results.DECK}",
    f"{results.DATA}/{results.CLASSIFICATION}",
}
EVERY_FILE = SORTED_FILES | {
    result_pages.SIMS,
    f"{results.DATA}/{results.SIMS}",
    f"{results.DATA}/{results.SIMS_TABLE}",
}
ERRORS = f"{results.DATA}/{results.ERRORS}"
PLAYED = ["your-deck", "landsim"]
ONLY_CAST = {"partner": {"cost": 3}}
# A few words from each part of what's printed, in order.
PRINTED = (
    "legal in Commander",
    "Follows Commander's deck-building rules",
    "HOW THE SIMS COUNT YOUR DECK",
    "WHAT EACH SIM FOUND",
    "[your-deck]",
    "[landsim]",
)


# The deck check_run checks.
DECK_FILE = "bumbleflower.txt"


def check_console() -> int:
    """Checks a card name prints on a Windows code page.

    Windows sends output that isn't going to a console window (a file, a
    pipe, an IDE) through cp1252, which has no star: "46\u2605" in a
    Moxfield line used to stop a whole run.
    """
    raw = io.BytesIO()
    stream = io.TextIOWrapper(raw, encoding="cp1252")
    saved = sys.stdout
    sys.stdout = stream
    try:
        console.utf8_output()
        print("Welcoming Vampire (PVOW) 46\u2605")
        stream.flush()
    except UnicodeEncodeError as error:
        sys.stdout = saved
        print(f"FAIL console: {error}")
        return 1
    finally:
        sys.stdout = saved
    if "\u2605" not in raw.getvalue().decode("utf-8"):
        print("FAIL console: the star didn't come out as UTF-8")
        return 1
    print("console: a star prints on a cp1252 stream")
    return 0


def check_browser() -> int:
    """Checks a report opens in the web browser, not in what .html opens in.

    A computer whose .html files opened in Notepad showed the page's code.
    """
    results = support.Results("browser")
    # The BROWSER setting, the browser found, whether it starts, and what
    # should open the page.
    cases = (
        ("", "browser.exe", True, ["browser.exe"]),
        ("", "browser.exe", False, ["browser.exe", "the computer's choice"]),
        ("", None, True, ["the computer's choice"]),
        # Python goes by the setting.
        ("mine.exe", "browser.exe", True, ["the computer's choice"]),
    )
    address = pathlib.Path("report.html").resolve().as_uri()
    for setting, found, starts, expected in cases:
        opened: list[tuple[str, str]] = []

        def start(
            program: webbrowser.BackgroundBrowser,
            url: str,
            opened: list[tuple[str, str]] = opened,
            starts: bool = starts,
        ) -> bool:
            opened.append((program.name, url))
            return starts

        def fall_back(url: str, opened: list[tuple[str, str]] = opened) -> bool:
            opened.append(("the computer's choice", url))
            return True

        with (
            mock.patch.dict(os.environ, {"BROWSER": setting}),
            mock.patch.object(
                browser, "web_browser", lambda found=found: found
            ),
            mock.patch.object(webbrowser.BackgroundBrowser, "open", start),
            mock.patch.object(webbrowser, "open", fall_back),
        ):
            worked = browser.open_page("report.html")
        if not worked or opened != [(name, address) for name in expected]:
            results.fail(f"found {found}, starts {starts}: opened {opened}")
    # The real lookup, on whatever computer this is.
    program = browser.web_browser()
    if program is not None and not os.path.isfile(program):
        results.fail(f"no such browser: {program}")
    return results.finish(len(cases) + 1)


def check_run() -> int:
    """Checks analyze.py from a decklist to its report, as you'd run it.

    The numbers and the pages have checks of their own. This one is that each
    step gets what it needs from the one before: the options and fixes reach
    the sorting and the sims, the files are all there, --redraw draws the same
    pages, a sim that fails is named and its error kept, and --sort-only
    leaves no old numbers behind.
    """
    deck = os.path.join(support.DECKS, DECK_FILE)
    pair = os.path.join(support.DECKS, "haldan_pako_partners.txt")
    banned = os.path.join(support.DECKS, "banned_and_game_changers.txt")
    with (
        tempfile.TemporaryDirectory() as folder,
        _saved_cards(folder),
        # As if the whole project were in your home folder, as it often is.
        mock.patch.object(
            os.path, "expanduser", return_value=modules.PROJECT_ROOT
        ),
    ):
        fixes = os.path.join(folder, "fixes.txt")
        results.write_text(fixes, "Abzan Falconer = engine\n")
        out = os.path.join(folder, "results")
        # On every run, so a check that fails doesn't play for minutes.
        quick = ["--offline", "--workers", "1", "--batches", "2", "--games"]
        quick += ["60", "--out", out, "--sims", "landsim"]
        said = _run(
            deck, "--as", "Sol Ring=rock", "--overrides", fixes, *quick,
            "your-deck",
        )  # fmt: skip
        files, pages, found = _files(out), _pages(out), results.load(out)
        named = _names_folders(out)
        redrawn = _run("--redraw", out)
        checks = [
            ("every file is there", files == EVERY_FILE),
            ("--sims plays just those", _played(found) == PLAYED),
            ("--as fixes a card", _kind(found, "Sol Ring") == "rock"),
            ("--overrides too", _kind(found, "Abzan Falconer") == "engine"),
            ("the commander draws", _ability(found) == {"draws": 1}),
            ("every part is printed, in order", _in_order(said, PRINTED)),
            ("report.txt has what was printed", _was_printed(out, said)),
            ("the page is this deck's", found.title in pages[0]),
            (f"no file says which folder the deck is in: {named}", not named),
            ("but the report names the file", found.source == DECK_FILE),
            ("--redraw says so", "Drew report.html" in redrawn),
            ("--redraw draws the same pages", _pages(out) == pages),
        ]
        landsim = questions.QUESTIONS["landsim"]
        broken = dataclasses.replace(landsim, ask=_breaks)
        with mock.patch.dict(questions.QUESTIONS, {"landsim": broken}):
            said = _run(
                pair, *quick, "your-deck", "--no-commander-ability",
                "--batches", "1",
            )  # fmt: skip
        again = results.load(out)
        named = _names_folders(out)
        checks += [
            (f"nor does an error: {named}", not named),
            ("a failed sim is named", "Couldn't run on this deck: l" in said),
            ("its error is kept", _files(out) == EVERY_FILE | {ERRORS}),
            # Haldan and Pako draw together: now they're only cast.
            ("--no-commander-ability", _ability(again) == ONLY_CAST),
            ("two commanders", "3 and 5, cast one at a time" in _flat(said)),
            # One batch has nothing to compare with, so no margin of error.
            ("--batches", _has_margin(found) and not _has_margin(again)),
        ]
        said = _run(banned, "--sort-only", *quick)
        checks += [
            ("--sort-only leaves no old numbers", _files(out) == SORTED_FILES),
            ("a deck that isn't legal is told", "isn't legal in" in said),
        ]
        said = _run(deck, *quick, "--until-sure")
        sure = "60 games per sim at most, stopping once sure.\n" in said
        checks.append(("--until-sure", sure and _has_margin(results.load(out))))
        said = _run("--explain", "Sol Ring", "--offline")
        checks.append(("--explain explains", "Sol Ring" in said))
    return support.tally("a whole run", checks)


@contextlib.contextmanager
def _saved_cards(folder: str) -> Iterator[None]:
    """Has copies of the tests' cards and banned list stand in for yours."""
    with (
        mock.patch.object(
            scryfall, "CACHE", shutil.copy(support.CARDS, folder)
        ),
        mock.patch.object(
            legality, "LISTS", shutil.copy(support.LISTS, folder)
        ),
    ):
        yield


def _run(*words: str) -> str:
    """Runs analyze.py with these words after it; returns what it printed."""
    output = io.StringIO()
    with (
        mock.patch.object(sys, "argv", ["analyze.py", *words]),
        contextlib.redirect_stdout(output),
        contextlib.redirect_stderr(io.StringIO()),
    ):
        analyze.main()
    return output.getvalue()


def _breaks(run: sim_run.SimRun) -> Any:
    """Stands in for a question with a bug in it."""
    raise KeyError(f"a bug, at {run}")


def _files(folder: str) -> set[str]:
    """Lists the files in a results folder, as "data/deck.json"."""
    return {
        os.path.relpath(os.path.join(where, name), folder).replace(os.sep, "/")
        for where, _, names in os.walk(folder)
        for name in names
    }


def _names_folders(folder: str) -> list[str]:
    """Lists the files that say where the project is on this computer."""
    # JSON doubles a path's backslashes.
    where = modules.PROJECT_ROOT, json.dumps(modules.PROJECT_ROOT)[1:-1]
    return [
        name
        for name in sorted(_files(folder))
        if any(path in _read(os.path.join(folder, name)) for path in where)
    ]


def _pages(folder: str) -> list[str]:
    """Returns the text of a results folder's three pages."""
    return [
        _read(os.path.join(folder, name))
        for name in (
            result_pages.REPORT,
            result_pages.DECKLIST,
            result_pages.SIMS,
        )
    ]


def _read(path: str) -> str:
    """Returns a file's text."""
    with open(path, encoding="utf-8") as text_file:
        return text_file.read()


def _played(found: deck_results.DeckResults) -> list[str]:
    """Lists the questions a check asked."""
    return [row["folder"] for row in found.rows or []]


def _ability(found: deck_results.DeckResults) -> abilities.CommanderAbility:
    """Returns what the sims played the commander as doing."""
    return found.profile["commander_ability"]


def _kind(found: deck_results.DeckResults, name: str) -> str:
    """Returns what a card was sorted as."""
    return str(next(e["kind"] for e in found.entries if e["name"] == name))


def _has_margin(found: deck_results.DeckResults) -> bool:
    """Says whether the first question's answer has a margin of error."""
    return found.rows is not None and found.rows[0]["margin"] != ""


def _flat(said: str) -> str:
    """Puts what was printed on one line, so where it wrapped won't matter."""
    return " ".join(said.split())


def _in_order(said: str, parts: Sequence[str]) -> bool:
    """Says whether every part is in what was printed, in this order."""
    places = [said.find(part) for part in parts]
    return -1 not in places and places == sorted(places)


def _was_printed(folder: str, said: str) -> bool:
    """Says whether report.txt is what was printed, under its heading."""
    text = _read(os.path.join(folder, result_pages.TEXT_FILE))
    return text.split("\n\n", 1)[1].strip() in said


def check_failure_paths() -> int:
    """Checks the ways a run fails cleanly.

    A sim file that errors while loading isn't kept half-loaded; an
    Archidekt reply of the wrong shape gives a message, not a traceback;
    one deck that hits a bug is skipped and the next one still checked;
    --commander and --as are refused with several decks. And options.py's
    list of options has every one, with the name the code reads it by.
    """
    checks = []
    with tempfile.TemporaryDirectory() as folder:
        with open(os.path.join(folder, "broken_sim.py"), "w") as sim_file:
            sim_file.write("raise RuntimeError('half-written sim')\n")
        with contextlib.suppress(RuntimeError):
            sim_loader.load(folder, "broken_sim")
        checks.append(("broken sim unloaded", "broken_sim" not in sys.modules))

    def odd_reply(*_: Any, **__: Any) -> io.BytesIO:
        """Stands in for Archidekt answering with a list, not a deck."""
        return io.BytesIO(b"[1, 2]")

    try:
        sim_loader.load("no-such-folder", "no_such_sim")
        message = ""
    except SystemExit as error:
        message = str(error.code)
    checks.append(
        ("only the simulator's folder copied", "whole project" in message)
    )
    checks += _unusable_files()

    saved_urlopen = urllib.request.urlopen
    urllib.request.urlopen = odd_reply
    try:
        decklinks.fetch("https://archidekt.com/decks/1/x")
        message = ""
    except ValueError as error:
        message = str(error)
    finally:
        urllib.request.urlopen = saved_urlopen
    checks.append(("odd Archidekt reply", "export the deck as text" in message))

    checked: list[str] = []

    def check_deck(deck: staging.Deck, args: options.Options) -> None:
        """Hits a bug on the first deck, checks the second."""
        del args
        if not checked:
            checked.append(deck.source)
            raise KeyError("a bug")
        checked.append(deck.source)

    plain = options.read(None, [])
    decks = [staging.Deck("a.txt", "a"), staging.Deck("b.txt", "b")]
    output = io.StringIO()
    code: str | int | None = 0
    with (
        mock.patch.object(options, "read", return_value=plain),
        mock.patch.object(staging, "decks_to_check", return_value=decks),
        mock.patch.object(analyze, "check_deck", check_deck),
        contextlib.redirect_stdout(output),
    ):
        try:
            analyze.main()
        except SystemExit as error:
            code = error.code
    checks.append(
        (
            "bug skips one deck",
            checked == ["a.txt", "b.txt"]
            and code == 1
            and "Checked 1 of 2" in output.getvalue(),
        )
    )
    for option in (["--commander", "Atraxa"], ["--as", "Sol Ring=rock"]):
        args = options.read(None, option)
        try:
            options.check(args, 2)
            refused = False
        except SystemExit:
            refused = True
        options.check(args, 1)
        checks.append((f"{option[0]} with two decks", refused))
    for words, why in (
        ("--games 0", "1 or more"),
        ("--games -5", "1 or more"),
        ("--batches 0", "1 or more"),
        ("--workers 0", "1 or more"),
        ("--workers many", "invalid whole number value"),
        ("--out ", "needs a folder"),
    ):
        said = io.StringIO()
        with contextlib.redirect_stderr(said):
            try:
                options.check(options.read(None, words.split(" ")), 1)
            except SystemExit as error:
                print(error.code, file=said)
        checks.append((f"{words}: refused, saying why", why in said.getvalue()))
    for games in (1, 60, 150, 200, 20000):
        count, size = run_sims._batch_sizes(games, 10, until_sure=True)
        checks.append(
            (f"--until-sure plays {games} at most", 0 < count * size <= games)
        )
    checks.append(
        (
            "every option has its line in Options",
            vars(plain).keys() == options.Options.__annotations__.keys(),
        )
    )
    return support.tally("failure paths", checks)


def _unusable_files() -> list[tuple[str, bool]]:
    """Checks a file or folder that can't be used is named, with no error."""
    deck = os.path.join(support.DECKS, "companion_arena.txt")
    saved = os.path.join(results.DATA, results.CLASSIFICATION)
    checks = []
    with tempfile.TemporaryDirectory() as folder, _saved_cards(folder):
        a_file = os.path.join(folder, "taken")
        results.write_text(a_file, "mine")

        def said(out: str) -> str:
            """Returns what stops a check whose results go here."""
            try:
                _run(deck, "--offline", "--sort-only", "--out", out)
            except SystemExit as error:
                return str(error.code)
            return ""

        checks.append(("--out is a file", a_file in said(a_file)))
        # As Excel does: it lets nobody else write a file it has open.
        real = open

        def locked(path: Any, mode: str = "r", **how: Any) -> Any:
            """Opens any file but the one Excel has open."""
            if str(path).endswith(saved) and "w" in mode:
                raise PermissionError(13, "Permission denied", path)
            return real(path, mode, **how)

        with mock.patch("builtins.open", locked):
            stopped = said(os.path.join(folder, "out"))
        checks.append(
            (
                "a table open in Excel",
                saved in stopped and "close it" in stopped,
            )
        )
    return checks


def check_same_everywhere() -> int:
    """Checks what could differ between machines.

    A save waits out a file another program has open (Windows refuses to
    replace it; an antivirus scan or a second run can hold it); batches are
    averaged in seed order whichever finishes first; a sim is only taken
    from sys.modules if it's the right file.
    """
    checks = []
    with tempfile.TemporaryDirectory() as folder:
        path = os.path.join(folder, "cache.json")
        safe_write.json_file(path, {"old": 1})
        with open(path, encoding="utf-8") as held:
            threading.Timer(0.3, held.close).start()
            with contextlib.suppress(PermissionError):
                safe_write.json_file(path, {"new": 1})
        checks.append(
            (
                "save waits out an open file",
                safe_write.read_json(path, {}, dict[str, int]) == {"new": 1},
            )
        )
    run = sim_run.new_run(support.deck_profile(), 300)
    schedule = run_sims._Schedule(
        run, ["landsim"], (3, 100), seeded=True, until_sure=False,
        progress=None,
    )  # fmt: skip
    jobs = schedule.first_jobs()
    for job in reversed(jobs):
        schedule.take(job, [job[4]])
    checks.append(
        (
            "batches in seed order",
            schedule.in_seed_order("landsim") == [[1], [2], [3]],
        )
    )
    curve = sim_loader.load("curve", "curve")
    checks.append(
        ("same sim twice", sim_loader.load("curve", "curve") is curve)
    )
    sys.modules["landsim"], saved = (
        types.ModuleType("landsim"),
        sys.modules.get("landsim"),
    )
    try:
        sim_loader.load(".", "landsim")
        refused = False
    except ImportError:
        refused = True
    finally:
        if saved is None:
            del sys.modules["landsim"]
        else:
            sys.modules["landsim"] = saved
    checks.append(("a different module of the name refused", refused))
    return support.tally("same everywhere", checks)


# Where _tick writes, in the workers too: they get the main program's settings.
TICKS = "CHECK_STOPPING_TICKS"
TICKS_A_BATCH = 20


def _tick(job: run_sims.Job) -> run_sims.Outcome:
    """Stands in for playing a batch: marks a file every 0.1 seconds."""
    del job
    for _ in range(TICKS_A_BATCH):
        with open(os.environ[TICKS], "a", encoding="utf-8") as ticks:
            ticks.write(".")
        time.sleep(0.1)
    return []


def _ticks_on(path: str) -> bool:
    """Says whether a batch is still being played, a moment from now."""
    time.sleep(0.5)
    before = os.path.getsize(path)
    time.sleep(1)
    return os.path.getsize(path) > before


def play_until(stop: Callable[[int, int], object]) -> None:
    """Plays 10 batches that only tick, in two workers."""
    with mock.patch.object(run_sims, "_play_batch", _tick):
        run_sims.run_all(
            support.deck_profile(), 1000, ["landsim"], workers=2, progress=stop
        )


def close_while_playing() -> None:
    """Ends this program as closing its window does, after one batch."""
    play_until(lambda played, total: os._exit(0))


def _interrupt(played: int, total: int) -> None:
    """Stands in for Ctrl+C after the first batch."""
    raise KeyboardInterrupt


def check_stopping() -> int:
    """Checks stopping a check stops its worker processes, and starting none.

    Ctrl+C used to wait for every batch, and a closed window left the workers
    there for good. A computer that can't start any plays in one process.
    """
    checks = []
    with tempfile.TemporaryDirectory() as folder:
        ticks = os.path.join(folder, "ticks")
        with mock.patch.dict(os.environ, {TICKS: ticks}):
            with contextlib.suppress(KeyboardInterrupt):
                play_until(_interrupt)
            checks += [
                ("Ctrl+C: the workers stop", not _ticks_on(ticks)),
                (
                    "Ctrl+C: before they've played the rest",
                    os.path.getsize(ticks) < 5 * TICKS_A_BATCH,
                ),
                ("Ctrl+C: none left", not multiprocessing.active_children()),
            ]
            subprocess.run(  # noqa: S603 (this Python, this file)
                [
                    sys.executable,
                    "-c",
                    f"import {__name__} as it; it.close_while_playing()",
                ],
                cwd=modules.SIM_ROOT,
                check=True,
            )
            checks.append(
                ("a closed window: the workers end", not _ticks_on(ticks))
            )

    def no_memory(*_: Any) -> None:
        """Stands in for Windows refusing to start another process."""
        raise OSError("The paging file is too small")

    def play(workers: int) -> Any:
        """Returns landsim's row, played in this many processes."""
        deck = support.deck_profile()
        return run_sims.run_all(deck, 60, ["landsim"], 2, workers)

    alone = play(1)
    with mock.patch.object(multiprocessing.Process, "start", no_memory):
        checks.append(("no worker starts: played here", play(2) == alone))
    with mock.patch.object(analyze, "run", side_effect=KeyboardInterrupt):
        try:
            analyze.main()
            said = ""
        except SystemExit as error:
            said = str(error.code)
    checks.append(("Ctrl+C: it says so, with no error", "Stopped" in said))
    return support.tally("stopping", checks)
