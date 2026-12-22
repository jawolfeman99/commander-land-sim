"""Checks the program fails cleanly and does the same on every machine."""

import argparse
import contextlib
import io
import os
import sys
import tempfile
import threading
import types
import urllib.request
from typing import Any

import analyze
from modules import console, decklinks, run_sims, safe_write, sim_run
from tests.checks import support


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


def check_failure_paths() -> int:
    """Checks the ways a run fails cleanly.

    A sim file that errors while loading isn't kept half-loaded; an
    Archidekt reply of the wrong shape gives a message, not a traceback;
    one deck that hits a bug is skipped and the next one still checked;
    --commander and --as are refused with several decks.
    """
    checks = []
    with tempfile.TemporaryDirectory() as folder:
        with open(os.path.join(folder, "broken_sim.py"), "w") as sim_file:
            sim_file.write("raise RuntimeError('half-written sim')\n")
        with contextlib.suppress(RuntimeError):
            sim_run.load(folder, "broken_sim")
        checks.append(("broken sim unloaded", "broken_sim" not in sys.modules))

    def odd_reply(*_: Any, **__: Any) -> io.BytesIO:
        """Stands in for Archidekt answering with a list, not a deck."""
        return io.BytesIO(b"[1, 2]")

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

    def plan_decks(args: argparse.Namespace) -> list[analyze.Deck]:
        """Gives two decks whatever was asked."""
        del args
        return [analyze.Deck("a.txt", "a"), analyze.Deck("b.txt", "b")]

    def check_deck(deck: analyze.Deck, args: argparse.Namespace) -> None:
        """Hits a bug on the first deck, checks the second."""
        del args
        if not checked:
            checked.append(deck.source)
            raise KeyError("a bug")
        checked.append(deck.source)

    saved = analyze.parse_args, analyze.plan_decks, analyze.check_deck
    analyze.parse_args = lambda: argparse.Namespace(explain=[], redraw=[])
    analyze.plan_decks = plan_decks
    analyze.check_deck = check_deck
    output = io.StringIO()
    code: str | int | None = 0
    try:
        with contextlib.redirect_stdout(output):
            analyze.main()
    except SystemExit as error:
        code = error.code
    finally:
        analyze.parse_args, analyze.plan_decks, analyze.check_deck = saved
    checks.append(
        (
            "bug skips one deck",
            checked == ["a.txt", "b.txt"]
            and code == 1
            and "Checked 1 of 2" in output.getvalue(),
        )
    )
    for option, settings in (
        ("--commander", {"commander": ["Atraxa"], "as_": []}),
        ("--as", {"commander": None, "as_": ["Sol Ring=rock"]}),
    ):
        options = argparse.Namespace(overrides=None, **settings)
        try:
            analyze.check_options(options, 2)
            refused = False
        except SystemExit:
            refused = True
        analyze.check_options(options, 1)
        checks.append((f"{option} with two decks", refused))
    return support.tally("failure paths", checks)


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
                safe_write.read_json(path, {}) == {"new": 1},
            )
        )
    run = sim_run.new_run(support.deck_profile(), 300, lambda _: None)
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
    curve = sim_run.load("curve", "curve")
    checks.append(("same sim twice", sim_run.load("curve", "curve") is curve))
    sys.modules["landsim"], saved = (
        types.ModuleType("landsim"),
        sys.modules.get("landsim"),
    )
    try:
        sim_run.load(".", "landsim")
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
