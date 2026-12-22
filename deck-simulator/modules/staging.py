"""Finds the decks analyze.py checks and names the folders their results go in.

A deck can come from the staging folder (decks/: every decklist file in it,
checked one after another), from a file or link given on the command line,
or from a list pasted into the terminal.

Typical use:

    paths = staging.staged(staging.DECKS)
    text = staging.read_paste(staging.until_enter(sys.stdin))
    names = staging.folder_names(["decks/Atraxa.txt", "-"])
    name = staging.titled(names[1], "Captain Benjamin Sisko")
"""

import contextlib
import datetime
import os
import queue
import re
import threading
import time
from collections.abc import Callable, Iterable, Iterator
from typing import TextIO

import modules
from modules import decklinks

# Drop decklists here; python analyze.py with no deck checks them all.
DECKS = os.path.join(modules.SIM_ROOT, "decks")
# Where results go for staged, linked and pasted decks.
RESULTS = os.path.join(modules.SIM_ROOT, "results")
# Decklist files the staging folder holds: text exports, MTGO's .dek and
# CSV exports.
EXTENSIONS = (".txt", ".dek", ".csv")
# A pasted list's source: analyze.py --paste, or "-" on the command line.
PASTE = "-"
# More lines than any decklist has, so a runaway paste or pipe stops.
MAX_PASTE_LINES = 5000
# Blank lines in a row that end a paste (one can sit between sections).
PASTE_END = 2
# A list pasted into a terminal arrives as a burst of lines, each one a
# moment after the last. The Enter pressed after it sends a line (the last
# card, if the paste didn't end with a newline, or an empty one) after a
# pause, and that ends the list. A pause this long, in seconds, is an Enter:
ENTER_PAUSE = 0.3
# Lines with text that must come in a burst before it counts as a paste.
# Someone typing a list by hand pauses at every line, so for them only two
# empty lines (or Ctrl+Z, Ctrl+D) end it.
PASTE_MIN_LINES = 5
# Seconds of quiet after a paste before reminding to press Enter. The paste
# can't just end then: a last line with no newline is still in the
# terminal, unseen, until Enter sends it.
PASTE_HINT = 1.0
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


def until_enter(
    stream: TextIO,
    hint: Callable[[], None] | None = None,
    enter_pause: float = ENTER_PAUSE,
    min_lines: int = PASTE_MIN_LINES,
    quiet: float = PASTE_HINT,
) -> Iterator[str]:
    """Yields a terminal's lines until the Enter pressed after a paste.

    A thread reads the lines (a console can't be waited on with a time limit
    on Windows) and notes when each comes. Once min_lines lines with text
    have come each within enter_pause of the last (a paste), a line that
    comes after a longer pause is the Enter: it's yielded, and that's the
    end. The thread is left waiting on the stream, which nothing reads
    afterwards.

    Args:
        stream: A terminal's input, such as sys.stdin.
        hint: Called once if quiet seconds pass after a paste with no Enter.
        enter_pause: A pause at least this long before a line is an Enter.
        min_lines: Lines with text, in a burst, that make a paste.
        quiet: Seconds after a paste before hint is called.
    """
    lines: queue.Queue[tuple[str, float] | None] = queue.Queue()

    def read() -> None:
        """Passes each line on with its time, then None at the end."""
        # A stream closed while this waits for more (check.py's pipe, once
        # the paste has ended) ends it too.
        with contextlib.suppress(ValueError, OSError):
            for line in iter(stream.readline, ""):
                lines.put((line, time.monotonic()))
        lines.put(None)

    threading.Thread(target=read, daemon=True).start()
    last = time.monotonic()
    burst = 0
    hinted = False
    while True:
        waiting = burst >= min_lines and not hinted
        try:
            item = lines.get(timeout=quiet if waiting else None)
        except queue.Empty:
            hinted = True
            if hint:
                hint()
            continue
        if item is None:
            return
        line, when = item
        pause, last = when - last, when
        if burst >= min_lines and pause >= enter_pause:
            yield line
            return
        if pause < enter_pause:
            burst += bool(line.strip())
        else:
            burst = 0
        yield line


def read_paste(lines: Iterable[str]) -> str:
    """Reads a pasted decklist, line by line, until it ends.

    It ends at two blank lines in a row, at the Enter after a paste (see
    until_enter, for a terminal), at the end of the input (Ctrl+Z then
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


def _safe(name: str, length: int) -> str:
    """Keeps only what every system allows in a folder name, cut to length."""
    name = re.sub(r'[<>:"/\\|?*\x00-\x1f]', "_", name[:length])
    return name.strip(" .")


def titled(name: str, title: str) -> str:
    """Puts a deck's name at the start of its results folder's name.

    The time or deck number stays at the end, so two decks (or two checks of
    one pasted deck) don't share a folder.

    Args:
        name: A paste's or link's name from folder_names.
        title: The deck's name, or its commander's; "" if it has neither.

    Returns:
        "Captain Benjamin Sisko_2026-12-18_1405" for a paste, "My Deck
        _archidekt_42" for a link, or the name as it was with no title.
    """
    ending = name.removeprefix("pasted_")
    start = _safe(title.strip(), MAX_NAME - len(ending) - 1)
    return f"{start}_{ending}" if start else name


def folder_names(
    sources: list[str], now: datetime.datetime | None = None
) -> list[str]:
    """Names each deck's results folder, with no two the same.

    A file's folder is named after the file (Atraxa.txt: Atraxa), an
    Archidekt link's after the deck number (archidekt_123456), and a pasted
    list after the time it was pasted (pasted_2026-12-18_1405). Once a link
    or paste has been read, titled() puts the deck's name first. A name used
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
        name = _safe(name, MAX_NAME) or "deck"
        seen[name.lower()] = seen.get(name.lower(), 0) + 1
        if seen[name.lower()] > 1:
            name += f"_{seen[name.lower()]}"
        names.append(name)
    return names
