#!/usr/bin/env python3
"""Checks check-decks as people use it, from its menu to an open report.

    python tests/launcher.py                       # well under a minute
    python tests/launcher.py --folder "My Decks"   # in a folder named this

It copies the project into a new folder with an awkward name (spaces, an
accent, brackets, an apostrophe, an "&"), as someone might unzip it. There it
starts the launcher for this computer (check-decks.bat, or check-decks.command
on Mac and Linux) once for each way to check a deck, and types the answers.
Each time, the report has to be there, be that deck's, and be what the browser
is told to open. A stand-in for the browser writes down what that is, so no
window opens.

The menu's decks are too small for the sims, to be quick. The last run gives
the launcher a whole deck and a few games, so the sims play there too.

Needs no internet: the cards come from tests/cards.json, and the simulator is
kept from going online for more.
"""

import argparse
import dataclasses
import datetime
import html
import json
import os
import pathlib
import shutil
import subprocess
import sys
import tempfile
import urllib.parse
import urllib.request

HERE = pathlib.Path(__file__).resolve().parent
# The simulator's folder, so "from modules import ..." works.
sys.path.insert(0, str(HERE.parent))
from modules import console, result_pages  # noqa: E402

# The project folder, holding the episode folders the simulator plays.
ROOT = HERE.parent.parent
AWKWARD = "José's Decks (new) & more"
SMALL_DECK = HERE / "decks" / "companion_arena.txt"
SMALL_COMMANDER = "Kenrith, the Returned King"
PASTED_DECK = HERE / "decks" / "commander_vehicle.txt"
PASTED_COMMANDER = "Esika's Chariot"
WHOLE_DECK = HERE / "decks" / "jasper_flint.txt"
WHOLE_COMMANDER = "Jasper Flint"
FEW_GAMES = ["--games", "60", "--batches", "2", "--workers", "2"]
# What the list is called in a folder of its own.
LIST = "My deck & more.txt"
# Seconds one run may take before it's stuck.
TIMEOUT = 180
# A port nothing listens on: going online fails at once.
NOWHERE = "http://127.0.0.1:9"
# Stands in for the browser: writes down the address it's given.
BROWSER = """\
import sys
with open(sys.argv[1], "a", encoding="utf-8") as opened:
    opened.write(sys.argv[2] + "\\n")
"""


@dataclasses.dataclass(frozen=True)
class Run:
    """One way to check a deck with the launcher.

    Attributes:
        name: What it's called in the results.
        commander: Whose deck the report should be about.
        among: The folder its results should be in, and no other run's are.
        pick: What's picked in the menu.
        typed: What's typed after that.
        options: Options given to the launcher, which skip the menu.
        page: A page that should be next to the report.
    """

    name: str
    commander: str
    among: pathlib.Path
    pick: str = ""
    typed: str = ""
    options: tuple[str, ...] = ()
    page: str = result_pages.DECKLIST


def copy_project(folder: pathlib.Path) -> pathlib.Path:
    """Copies the project's files, and only those; returns the simulator's.

    Your own decks, results and saved cards aren't part of the project.
    """
    listed = subprocess.run(
        ["git", "ls-files", "-z", "-c", "-o", "--exclude-standard"],  # noqa: S607
        cwd=ROOT, capture_output=True, check=True,
    ).stdout.decode()  # fmt: skip
    for name in filter(None, listed.split("\0")):
        if (ROOT / name).is_file():
            (folder / name).parent.mkdir(parents=True, exist_ok=True)
            shutil.copy(ROOT / name, folder / name)
    return folder / HERE.parent.name


def save_cards(simulator: pathlib.Path) -> None:
    """Saves the tests' cards there as if they were looked up today."""
    now = datetime.datetime.now(datetime.timezone.utc)
    cards = json.loads((HERE / "cards.json").read_text(encoding="utf-8"))
    today = datetime.date.today().isoformat()
    for card in cards.values():
        card["fetched_at"] = today
    lists = json.loads((HERE / "card_lists.json").read_text(encoding="utf-8"))
    lists["fetched"] = now.isoformat()
    (simulator / "cache").mkdir()
    for name, saved in (("card_cache", cards), ("card_lists", lists)):
        (simulator / "cache" / f"{name}.json").write_text(
            json.dumps(saved), encoding="utf-8"
        )


def own_window() -> int:
    """Asks for a console of the launcher's own, unseen, as a double-click does.

    The one this runs in may read letters another way (GitHub's does), and
    then "José" isn't what's typed.
    """
    if sys.platform == "win32":
        return subprocess.CREATE_NO_WINDOW
    return 0


def start(
    simulator: pathlib.Path, run: Run, aside: pathlib.Path
) -> tuple[str, list[str]]:
    """Starts the launcher, types a run's answers and waits for it to end.

    Args:
        simulator: The copy's simulator folder.
        run: What to do there.
        aside: A folder with a plain name, for the stand-in browser.

    Returns:
        What it printed, and the addresses the browser was told to open.
    """
    opened, typed = aside / "opened.txt", aside / "typed.txt"
    opened.write_text("", encoding="utf-8")
    script = aside / "browser.py"
    script.write_text(BROWSER, encoding="utf-8")
    # From a file, not a pipe: Windows' "set /p" throws away the rest of a
    # pipe. In the letters a Windows console uses.
    windows = sys.platform == "win32"
    # Its menu takes one key, with no Enter: an Enter would answer the next
    # question.
    picked = run.pick if windows else f"{run.pick}\n"
    typed.write_text(picked + run.typed, encoding="oem" if windows else "utf-8")
    command: list[str] | str
    if windows:
        # As a double-click starts it.
        words = [str(simulator / "check-decks.bat"), *run.options]
        quoted = " ".join(f'"{word}"' for word in words)
        command = f'cmd /d /c "{quoted}"'
    else:
        command = [str(simulator / "check-decks.command"), *run.options]
    stand_in = " ".join(
        f'"{pathlib.Path(part).as_posix()}"'
        for part in (sys.executable, script, opened)
    )
    settings = os.environ | {
        "BROWSER": f"{stand_in} %s",
        "HTTPS_PROXY": NOWHERE,
        # Not to wait for a key once it's done.
        "CI": "true",
    }
    with typed.open("rb") as answers:
        ended = subprocess.run(  # noqa: S603 (the project's own launcher)
            command, stdin=answers, stdout=subprocess.PIPE,
            stderr=subprocess.STDOUT, env=settings, cwd=aside,
            creationflags=own_window(),
            timeout=TIMEOUT, check=False,
        )  # fmt: skip
    said = ended.stdout.decode("utf-8", "replace")
    if ended.returncode:
        said += f"\n(it ended with exit code {ended.returncode})"
    return said, opened.read_text(encoding="utf-8").split()


def alone(simulator: pathlib.Path, aside: pathlib.Path) -> str:
    """Says what's wrong with the launcher by itself, or "".

    Windows takes just the one file out when it's double-clicked inside the
    .zip. It should say to extract the rest.
    """
    folder = aside / "alone"
    folder.mkdir()
    for name in ("check-decks.bat", "check-decks.command"):
        shutil.copy(simulator / name, folder)
    said, _ = start(folder, Run("alone", "", folder, "4"), aside)
    return "" if "other files aren't here" in said else f"it printed:\n{said}"


def problem(run: Run, said: str, addresses: list[str]) -> str:
    """Says what's wrong with what a run did, or "".

    Args:
        run: What was done.
        said: What it printed.
        addresses: What the browser was told to open.
    """
    if "Couldn't run on this deck" in said:
        return "a sim failed"
    if len(addresses) != 1:
        return f"the browser was opened {len(addresses)} times, not once"
    path = urllib.parse.urlsplit(addresses[0]).path
    report = pathlib.Path(urllib.request.url2pathname(path))
    if report.name != result_pages.REPORT or not report.is_file():
        return f"the browser was told to open {addresses[0]}"
    if run.among.resolve() != report.resolve().parent.parent:
        return f"the report is in {report.parent}, not in {run.among}"
    page = report.read_text(encoding="utf-8")
    if html.escape(run.commander) not in page:
        return f"the report isn't about {run.commander}"
    if not (report.parent / run.page).is_file():
        return f"there's no {run.page} next to the report"
    return ""


def main() -> None:
    """Checks each way to check a deck; exits 1 if one doesn't work."""
    console.utf8_output()
    parser = argparse.ArgumentParser(
        description=__doc__,
        formatter_class=argparse.RawDescriptionHelpFormatter,
    )
    parser.add_argument(
        "--folder", default=AWKWARD, help="the folder's name (%(default)s)"
    )
    folder_name = parser.parse_args().folder
    failed = 0
    with (
        tempfile.TemporaryDirectory() as temporary,
        tempfile.TemporaryDirectory() as aside,
    ):
        folder = pathlib.Path(temporary) / folder_name
        simulator = copy_project(folder)
        save_cards(simulator)
        shutil.copy(SMALL_DECK, simulator / "decks")
        # A folder for each, so a report shows which run made it.
        typed, dragged, given = (
            folder / f"{name} by Zoë (v2)"
            for name in ("Typed", "Dragged", "Given")
        )
        for each, deck in (
            (typed, SMALL_DECK),
            (dragged, SMALL_DECK),
            (given, WHOLE_DECK),
        ):
            each.mkdir()
            shutil.copy(deck, each / LIST)
        results = simulator / "results"
        listing = PASTED_DECK.read_text(encoding="utf-8")
        runs = (
            Run("1, the decks folder", SMALL_COMMANDER, results, "1"),
            Run(
                "2, one file", SMALL_COMMANDER, typed, "2", f"{typed / LIST}\n"
            ),
            Run(
                "2, a file dragged in",
                SMALL_COMMANDER,
                dragged,
                "2",
                f'"{dragged / LIST}"\n',
            ),
            Run("3, a paste", PASTED_COMMANDER, results, "3", listing),
            Run(
                "options, and the sims",
                WHOLE_COMMANDER,
                given,
                options=(str(given / LIST), *FEW_GAMES),
                page=result_pages.SIMS,
            ),
        )
        for run in runs:
            said, addresses = start(simulator, run, pathlib.Path(aside))
            if wrong := problem(run, said, addresses):
                failed += 1
                print(f"FAIL {run.name}: {wrong}. It printed:\n{said}")
        lone = alone(simulator, pathlib.Path(aside))
        if lone:
            print(f"FAIL the launcher by itself: {lone}")
    print(
        f"launcher: {len(runs) - failed} of {len(runs)} ways to check a deck "
        f"work from a folder named {folder_name!r}"
    )
    sys.exit(bool(failed or lone))


if __name__ == "__main__":
    main()
