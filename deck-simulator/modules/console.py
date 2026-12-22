"""Makes printing card names safe on any console, and shows progress there.

Windows prints through an old code page (cp1252) whenever the output goes
to a file, a pipe or an IDE's run window rather than a console window, and
that code page has no star, arrow or most non-Latin letters. A deck line like
"1 Welcoming Vampire (PVOW) 46★" then stops a whole run with a
UnicodeEncodeError. Every script that prints cards calls utf8_output() first,
so its output is UTF-8 everywhere, as it already is on Mac and Linux.

Typical use, at the top of main():

    console.utf8_output()
"""

import sys

# Wider than the progress line ("Playing sims: 1234 of 1234 batches").
PROGRESS_WIDTH = 60


def utf8_output() -> None:
    """Switches standard output and standard error to UTF-8.

    Streams that are already UTF-8, or that can't be switched (a test's
    stand-in stream), are left alone.
    """
    for stream in (sys.stdout, sys.stderr):
        encoding = (getattr(stream, "encoding", "") or "").lower()
        reconfigure = getattr(stream, "reconfigure", None)
        if encoding.replace("-", "") != "utf8" and reconfigure is not None:
            reconfigure(encoding="utf-8", errors="replace")


def clear_progress() -> None:
    """Blanks the progress line on a terminal, so the next line starts clean."""
    if sys.stderr.isatty():
        sys.stderr.write("\r" + " " * PROGRESS_WIDTH + "\r")


def show_progress(played: int, total: int) -> None:
    """Rewrites one line on the terminal: how many batches have been played.

    Only on a terminal (not in report.txt or a redirected run).
    """
    sys.stderr.write(f"\rPlaying sims: {played} of {total} batches ")
    sys.stderr.flush()
