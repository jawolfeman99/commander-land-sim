"""Reads a decklist pasted into the terminal, and knows when it has ended.

Typical use:

    text = paste.ask()
    text = paste.read(paste.until_enter(sys.stdin))    # the same, unasked
"""

import contextlib
import queue
import sys
import threading
import time
from collections.abc import Callable, Iterable, Iterator
from typing import TextIO

# More lines than any decklist has, so a runaway paste or pipe stops.
MAX_PASTE_LINES = 5000
# Blank lines in a row that end a paste (one can sit between sections).
PASTE_END = 2
# A list pasted into a terminal arrives as a burst of lines, each one a
# moment after the last. The Enter pressed after it sends a line (the last
# card, if the paste didn't end with a newline, or an empty one) after a
# pause, and that ends the list. A pause this long, in seconds, is an Enter:
ENTER_PAUSE = 0.3
# A busy computer can also hold a paste up for that long in the middle. So a
# line after a pause only ends the list if nothing more comes for this many
# seconds.
ENTER_SETTLE = 1.0
# Lines with text that must come in a burst before it counts as a paste.
# Someone typing a list by hand pauses at every line, so for them only two
# empty lines (or Ctrl+Z, Ctrl+D) end it.
PASTE_MIN_LINES = 5
# Seconds of quiet after a paste before reminding to press Enter. The paste
# can't just end then: a last line with no newline is still in the
# terminal, unseen, until Enter sends it.
PASTE_HINT = 1.0


def ask() -> str:
    """Asks for a decklist to be pasted into the terminal and reads it.

    Raises:
        SystemExit: Nothing was pasted.
    """
    # Always shown (PyCharm's Run window isn't a terminal unless set to
    # emulate one), on stderr so a piped list's output stays clean.
    print(
        "Paste your decklist and press Enter. (Typing it in by hand? End it "
        "with two empty lines.)\n"
        "To have the report link to the deck online, put its web address on a "
        "line of its own above the cards.",
        file=sys.stderr,
        flush=True,
    )
    # A terminal's paste ends at the Enter after it; a piped list at its
    # end.
    lines = (
        until_enter(sys.stdin, hint=_remind_enter)
        if sys.stdin.isatty()
        else sys.stdin
    )
    text = read(lines)
    if not text:
        raise SystemExit("Nothing was pasted, so there's no deck to check.")
    return text


def _remind_enter() -> None:
    """Says to press Enter when a paste has come and nothing since."""
    print("Press Enter to check the deck.", file=sys.stderr, flush=True)


def until_enter(
    stream: TextIO,
    hint: Callable[[], None] | None = None,
    enter_pause: float = ENTER_PAUSE,
    min_lines: int = PASTE_MIN_LINES,
    quiet: float = PASTE_HINT,
    settle: float = ENTER_SETTLE,
) -> Iterator[str]:
    """Yields a terminal's lines until the Enter pressed after a paste.

    A thread reads the lines (a console can't be waited on with a time limit
    on Windows) and notes when each comes. Once min_lines lines with text
    have come each within enter_pause of the last (a paste), a line that
    comes after a longer pause is the Enter: it's yielded, and that's the
    end, unless more lines follow it at once (the paste had only stalled). The
    thread is left waiting on the stream, which nothing reads afterwards.

    Args:
        stream: A terminal's input, such as sys.stdin.
        hint: Called once if quiet seconds pass after a paste with no Enter.
        enter_pause: A pause at least this long before a line is an Enter.
        min_lines: Lines with text, in a burst, that make a paste.
        quiet: Seconds after a paste before hint is called.
        settle: Seconds with nothing more that make that line the Enter.
    """
    lines: queue.Queue[tuple[str, float] | None] = queue.Queue()

    def pass_on() -> None:
        """Passes each line on with its time, then None at the end."""
        # A stream closed while this waits for more (check.py's pipe, once
        # the paste has ended) ends it too.
        with contextlib.suppress(ValueError, OSError):
            for line in iter(stream.readline, ""):
                lines.put((line, time.monotonic()))
        lines.put(None)

    threading.Thread(target=pass_on, daemon=True).start()
    last = time.monotonic()
    burst = 0
    hinted = entered = False
    while True:
        wait = None
        if entered:
            wait = settle
        elif burst >= min_lines and not hinted:
            wait = quiet
        try:
            item = lines.get(timeout=wait)
        except queue.Empty:
            if entered:
                return
            hinted = True
            if hint:
                hint()
            continue
        if item is None:
            return
        line, when = item
        pause, last = when - last, when
        entered = burst >= min_lines and pause >= enter_pause
        if pause < enter_pause:
            burst += bool(line.strip())
        elif not entered:
            burst = 0
        yield line


def read(lines: Iterable[str]) -> str:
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
