"""Finds the decks analyze.py checks and names the folders their results go in.

A deck can come from the staging folder (decks/: every decklist file in it,
checked one after another), from a file or link given on the command line,
or from a list pasted into the terminal.

Typical use:

    paths = staging.staged(staging.DECKS)
    text = staging.read_paste(staging.until_quiet(sys.stdin))
    names = staging.folder_names(["decks/Atraxa.txt", "-"])
"""

import datetime
import os
import queue
import re
import threading
from collections.abc import Iterable, Iterator
from typing import TextIO

import tools
from tools import decklinks

# Drop decklists here; python analyze.py with no deck checks them all.
DECKS = os.path.join(tools.ROOT, "decks")
# Where results go for staged, linked and pasted decks.
RESULTS = os.path.join(tools.ROOT, "results")
# Decklist files the staging folder holds: text exports, MTGO's .dek and
# CSV exports.
EXTENSIONS = (".txt", ".dek", ".csv")
# On the command line, "-" means "read a pasted list".
PASTE = "-"
# More lines than any decklist has, so a runaway paste or pipe stops.
MAX_PASTE_LINES = 5000
# Blank lines in a row that end a paste (one can sit between sections).
PASTE_END = 2
# A list pasted into a terminal arrives as a burst of lines. Once this many
# seconds pass with no new line, the paste is over, so pasting and pressing
# Enter (which sends the last line) is enough. Someone typing a list by hand
# is slower, so the quiet ending waits for this many card lines first.
PASTE_QUIET = 1.0
QUIET_MIN_LINES = 5
# The longest results folder name: long enough for any deck name, short
# enough to stay well inside Windows' 260-character path limit.
MAX_NAME = 80


def staged(folder: str) -> list[str]:
    """Returns the decklist files in the staging folder, A to Z.

    Only files with a decklist extension (EXTENSIONS) count; folders, a
    README and anything else in it are left alone.

    Args:
        folder: The staging folder.

    Returns:
        Their full paths, or [] if the folder is missing or holds none.
    """
    if not os.path.isdir(folder):
        return []
    paths = [
        os.path.join(folder, name)
        for name in os.listdir(folder)
        if name.lower().endswith(EXTENSIONS)
        and not name.lower().startswith("readme")
        and os.path.isfile(os.path.join(folder, name))
    ]
    return sorted(paths, key=lambda path: os.path.basename(path).lower())


def until_quiet(
    stream: TextIO,
    quiet: float = PASTE_QUIET,
    min_lines: int = QUIET_MIN_LINES,
) -> Iterator[str]:
    """Yields a stream's lines until it ends or goes quiet.

    A thread reads the lines (a console can't be waited on with a time limit
    on Windows); once min_lines lines with text have come, a wait of more
    than quiet seconds for the next one ends it. The thread is left waiting
    on the stream, which nothing reads afterwards.

    Args:
        stream: A terminal's input, such as sys.stdin.
        quiet: Seconds without a new line that end the paste.
        min_lines: Lines with text before quiet can end it.
    """
    lines: queue.Queue[str | None] = queue.Queue()

    def read() -> None:
        """Passes each line on, then None at the end of the stream."""
        for line in iter(stream.readline, ""):
            lines.put(line)
        lines.put(None)

    threading.Thread(target=read, daemon=True).start()
    seen = 0
    while True:
        try:
            line = lines.get(timeout=quiet if seen >= min_lines else None)
        except queue.Empty:
            return
        if line is None:
            return
        seen += bool(line.strip())
        yield line


def read_paste(lines: Iterable[str]) -> str:
    """Reads a pasted decklist, line by line, until it ends.

    It ends at two blank lines in a row, when lines stop coming (see
    until_quiet, for a terminal), at the end of the input (Ctrl+Z then
    Enter on Windows, Ctrl+D on a Mac or Linux, or the end of a piped
    file), or after MAX_PASTE_LINES lines. One blank line doesn't end it:
    decklists use them between the commander and the deck.

    Args:
        lines: The input, such as sys.stdin.

    Returns:
        The list as text, or "" if nothing was pasted.
    """
    kept: list[str] = []
    blanks = 0
    for count, raw_line in enumerate(lines):
        if count >= MAX_PASTE_LINES:
            break
        line = raw_line.rstrip("\r\n")
        if line.strip():
            blanks = 0
        elif kept:
            blanks += 1
            if blanks >= PASTE_END:
                break
        else:
            # Blank lines before the list starts.
            continue
        kept.append(line)
    return "\n".join(kept).strip() + "\n" if kept else ""


def folder_names(
    sources: list[str], now: datetime.datetime | None = None
) -> list[str]:
    """Names each deck's results folder, with no two the same.

    A file's folder is named after the file (Atraxa.txt: Atraxa), an
    Archidekt link's after the deck number (archidekt_123456), and a pasted
    list after the time it was pasted (pasted_2026-12-18_1405). A name used
    twice in one run gets _2, _3, ... added. Names are cut to MAX_NAME
    characters.

    Args:
        sources: Files, links, or PASTE for a pasted list.
        now: The time, for a pasted list's name; now if not given.

    Returns:
        One folder name per source, in the same order.
    """
    now = now or datetime.datetime.now()
    names = []
    seen: dict[str, int] = {}
    for source in sources:
        if source == PASTE:
            name = "pasted_" + now.strftime("%Y-%m-%d_%H%M")
        elif decklinks.is_link(source):
            deck_id = decklinks.archidekt_id(source)
            name = f"archidekt_{deck_id}" if deck_id is not None else "link"
        else:
            # The file name is at the end; no path is longer than this.
            name = os.path.splitext(os.path.basename(source[-1000:]))[0]
        # Only characters every system allows in a folder name.
        name = re.sub(r'[<>:"/\\|?*\x00-\x1f]', "_", name[:MAX_NAME])
        name = name.strip(" .") or "deck"
        seen[name.lower()] = seen.get(name.lower(), 0) + 1
        if seen[name.lower()] > 1:
            name += f"_{seen[name.lower()]}"
        names.append(name)
    return names
