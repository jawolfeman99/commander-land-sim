"""Opens a report in the web browser, whatever .html files open in.

Python's webbrowser.open asks Windows to open a file the way a double-click
would. On a computer where .html files belong to an editor, that's Notepad
showing the page's code. So on Windows this looks up the program that opens
web links and hands the file to that.

The BROWSER setting, which names a browser for Python to use, still counts.

Typical use:

    if not browser.open_page("results/Atraxa/report.html"):
        print("Open it yourself")
"""

import ctypes
import os
import pathlib
import sys
import webbrowser

# What to ask Windows: the program (ASSOCSTR_EXECUTABLE) that opens a kind of
# link, and no answer rather than its "Open with" box when there's none
# (ASSOCF_INIT_IGNOREUNKNOWN).
_PROGRAM = 2
_NO_STAND_IN = 0x400
# The longest path Windows gives, in characters.
_LONGEST_PATH = 32768


def web_browser() -> str | None:
    """Finds the program that opens web links; None if it can't be told.

    Always None on Mac and Linux, which this doesn't look up.
    """
    if sys.platform != "win32":
        return None
    path = ctypes.create_unicode_buffer(_LONGEST_PATH)
    size = ctypes.c_ulong(_LONGEST_PATH)
    failed = ctypes.windll.shlwapi.AssocQueryStringW(
        _NO_STAND_IN, _PROGRAM, "https", None, path, ctypes.byref(size)
    )
    if failed or not pathlib.Path(path.value).is_file():
        return None
    return path.value


def open_page(path: str) -> bool:
    """Opens a page in the web browser; False if nothing could open it."""
    address = pathlib.Path(path).resolve().as_uri()
    program = None if os.environ.get("BROWSER") else web_browser()
    if program and webbrowser.BackgroundBrowser(program).open(address):
        return True
    return webbrowser.open(address)
