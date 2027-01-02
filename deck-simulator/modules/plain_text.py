"""Reads a text file someone made, whatever program saved it.

Notepad can save a list as "Unicode" (UTF-16), and older programs save an
accent as Windows-1252. A card's name has to come out the same from each.

Typical use:

    text = plain_text.read("mydeck.txt")
"""

import codecs
import io

# A decklist is a few kilobytes, and a whole collection's export a few
# million bytes. Anything bigger isn't a list.
MAX_BYTES = 10_000_000
# How a file that isn't UTF-8 starts when it says what it is. UTF-32's start
# has UTF-16's in it, so it's looked for first.
MARKS = (
    (codecs.BOM_UTF32_LE, "utf-32"),
    (codecs.BOM_UTF32_BE, "utf-32"),
    (codecs.BOM_UTF16_LE, "utf-16"),
    (codecs.BOM_UTF16_BE, "utf-16"),
)


def read(path: str) -> str:
    """Returns a text file's text, with plain line ends.

    Raises:
        SystemExit: It isn't text (a picture, a Word file), or it's far too
            big; the message says what to do.
    """
    with open(path, "rb") as text_file:
        data = text_file.read(MAX_BYTES + 1)
    if len(data) > MAX_BYTES:
        raise SystemExit(
            f"{path} is too big to be a list of cards (over "
            f"{MAX_BYTES // 1_000_000} MB). Is it the right file?"
        )
    return io.StringIO(_decoded(data, path), newline=None).read()


def _decoded(data: bytes, path: str) -> str:
    """Returns a file's bytes as text, or stops if they aren't any."""
    for mark, encoding in MARKS:
        if data.startswith(mark):
            return data.decode(encoding, "replace")
    try:
        return data.decode("utf-8-sig")
    except UnicodeDecodeError:
        # No text has a zero byte in it; pictures and Word files do.
        if b"\0" in data:
            raise SystemExit(
                f"{path} isn't a text file. Export the deck as text, or paste "
                "the list into Notepad (or TextEdit) and save it as a .txt "
                "file."
            ) from None
        return data.decode("cp1252", "replace")
