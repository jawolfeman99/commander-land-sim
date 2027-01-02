"""Writes files so a crash or Ctrl-C never leaves a half-written one.

The text goes to a temporary file in the same folder first, which then
replaces the real file in one step (os.replace). Whoever reads the file sees
the old copy or the new one, never a mix. The card cache and the banned list
are written this way: a broken cache would stop every later run.

Windows refuses to replace a file another program has open (a second run
reading the card cache, or an antivirus scan), or to open one that's being
replaced, so both are tried again for a few seconds before giving up. Mac and
Linux allow them at once.

Typical use:

    safe_write.json_file(path, {"Sol Ring": {...}}, indent=1)
    data = safe_write.read_json(path, default={}, shape=dict[str, Any])
"""

import contextlib
import json
import os
import tempfile
import time
from collections.abc import Callable
from typing import Any, TypeVar

from modules import typed_json

Result = TypeVar("Result")

# Waits, in seconds, before each retry of what Windows refused: about
# 3 seconds in all, longer than any read of the card cache takes.
REPLACE_WAITS = (0.05, 0.1, 0.2, 0.4, 0.8, 1.6)


def text_file(path: str, text: str) -> None:
    """Writes text to path (UTF-8, Unix line ends), all at once.

    Args:
        path: The file to write; its folder is made if it's missing (the
            cache/ folder on a first run).
        text: The whole new contents.
    """
    folder = os.path.dirname(os.path.abspath(path))
    os.makedirs(folder, exist_ok=True)
    handle, temporary = tempfile.mkstemp(
        dir=folder, prefix=os.path.basename(path) + ".", suffix=".tmp"
    )
    try:
        with os.fdopen(handle, "w", encoding="utf-8", newline="\n") as out:
            out.write(text)
            out.flush()
            os.fsync(out.fileno())
        _patiently(lambda: os.replace(temporary, path))
    except BaseException:
        with contextlib.suppress(OSError):
            os.remove(temporary)
        raise


def _patiently(act: Callable[[], Result]) -> Result:
    """Opens or moves a file, waiting out another program that has it.

    Raises:
        PermissionError: The file is still in use after the last wait.
    """
    for wait in REPLACE_WAITS:
        with contextlib.suppress(PermissionError):
            return act()
        time.sleep(wait)
    return act()


def json_file(path: str, data: object, **dump_options: Any) -> None:
    """Writes data to path as JSON, all at once.

    Args:
        path: The file to write.
        data: Anything json.dumps takes.
        **dump_options: Passed to json.dumps (indent, sort_keys, ...);
            ensure_ascii defaults to False.
    """
    dump_options.setdefault("ensure_ascii", False)
    text_file(path, json.dumps(data, **dump_options) + "\n")


def read_json(path: str, default: Any, shape: Any) -> Any:
    """Reads a JSON file, or returns default if it's missing or broken.

    A broken file (cut short by a crash in an older version, or holding
    something else) is renamed to <name>.broken so it can be looked at, and
    the next save starts fresh.

    Args:
        path: The file to read.
        default: What to return without a usable file.
        shape: The type of what it should hold (see typed_json.restore).
    """
    if not os.path.exists(path):
        return default
    try:
        with _patiently(lambda: open(path, encoding="utf-8")) as json_in:
            return typed_json.restore(typed_json.loads(json_in.read()), shape)
    # JSON that can't be read, or that isn't this type: both are ValueErrors.
    except ValueError:
        _patiently(lambda: os.replace(path, path + ".broken"))
        return default
