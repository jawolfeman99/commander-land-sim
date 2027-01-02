"""Checks reading decklists: files, pastes, the decks folder and links."""

import codecs
import datetime
import json
import os
import re
import tempfile
import threading
import time
from unittest import mock

import modules
from modules import (
    cardsort,
    deckfile,
    decklinks,
    options,
    paste,
    plain_text,
    staging,
)
from tests.checks import support

# Reader-only cases: list text -> (blocks, commander header) it must give.
PARSE_CASES = [
    # None of a card isn't a card in the deck.
    ("0 Sol Ring\n1 Forest\n0\nIsland", [[[1, "Forest"]]], None),
    (
        '<Deck><Cards Quantity="0" Name="Sol Ring"/>'
        '<Cards Quantity="1" Name="Forest"/></Deck>',
        [[[1, "Forest"]]],
        None,
    ),
    (
        "2\nForest\n1 Sol Ring\n3x\n\nIsland\n4x Swamp",
        [[[2, "Forest"], [1, "Sol Ring"]], [[1, "Island"], [4, "Swamp"]]],
        None,
    ),
    (
        "1 Sol Ring\n\nSIDEBOARD:\n1 Duress\n\n1 Atraxa, Praetors' Voice",
        [[[1, "Sol Ring"]], [[1, "Atraxa, Praetors' Voice"]]],
        None,
    ),
    (
        "Commander\n1 Atraxa, Praetors' Voice\n\n"
        "Deck\n1 Sol Ring (C21) 263 *F*\nSB: 1 Duress",
        [[[1, "Sol Ring"]]],
        ["Atraxa, Praetors' Voice"],
    ),
    (
        "1x Sol Ring\nCommand Tower\n// comment\n1 Arcane Signet",
        [[[1, "Sol Ring"], [1, "Command Tower"]], [[1, "Arcane Signet"]]],
        None,
    ),
    # Pasted from a word processor or a web page: a byte-order mark, bullets,
    # doubled spaces, a curly apostrophe; a quoted CSV cell and a name that
    # ends in a quote (Kongming, "Sleeping Dragon").
    (
        "\ufeffCommander\n\u2022 1 Atraxa, Praetors\u2019 Voice\n\n"
        "Deck\n- 1 Sol  Ring\n* 1x Arcane Signet\n"
        '"Command Tower"\n1 Kongming, "Sleeping Dragon"',
        [
            [
                [1, "Sol Ring"],
                [1, "Arcane Signet"],
                [1, "Command Tower"],
                [1, 'Kongming, "Sleeping Dragon"'],
            ]
        ],
        ["Atraxa, Praetors' Voice"],
    ),
    # The whole deck six times over (2020 Moxfield decks): one copy each.
    (
        "Commander\n6 Thrasios, Triton Hero\n\nDeck\n"
        + "".join(f"6 Card {number}\n" for number in range(98)),
        [[[1, f"Card {number}"] for number in range(98)]],
        ["Thrasios, Triton Hero"],
    ),
    # Two of everything in a short list is left as written.
    (
        "2 Sol Ring\n2 Arcane Signet",
        [[[2, "Sol Ring"], [2, "Arcane Signet"]]],
        None,
    ),
]


def check_reader() -> int:
    """Checks the reader-only cases."""
    results = support.Results("reader")
    for text, blocks, commander in PARSE_CASES:
        parsed = json.loads(
            json.dumps(deckfile.one_copy_each(deckfile.parse(text)))
        )
        if parsed["blocks"] != blocks or parsed["commander"] != commander:
            results.fail(
                f"{text!r}:\n    got {parsed}\n    expected "
                f"blocks {blocks}, commander {commander}"
            )
    return results.finish(len(PARSE_CASES), "lists read right")


# A made-up Archidekt deck (its API's JSON, cut down) with each case the
# link reader handles, and the list it should become.
ARCHIDEKT_DECK = {
    "categories": [
        {"name": "Turn 2 ramp", "includedInDeck": True, "isPremier": True},
        {"name": "Maybeboard", "includedInDeck": False, "isPremier": False},
        {"name": "Ramp", "includedInDeck": True, "isPremier": False},
    ],
    "cards": [
        {"card": {"oracleCard": {"name": "Radha, Heir to Keld"}},
         "categories": ["Turn 2 ramp"], "quantity": 1},
        {"card": {"oracleCard": {"name": "Sol Ring"}},
         "categories": ["Ramp"], "quantity": 1},
        {"card": {"oracleCard": {"name": "Forest"}},
         "categories": None, "quantity": 30},
        {"card": {"oracleCard": {"name": "Cultivate"}},
         "categories": ["Maybeboard", "Ramp"], "quantity": 1},
        {"card": {"oracleCard": {"name": "Kodama's Reach"}},
         "categories": ["Ramp", "Maybeboard"], "quantity": 1},
        {"card": {"oracleCard": {"name": "Lutri, the Spellchaser"}},
         "categories": ["Creature"], "companion": True, "quantity": 1},
        {"card": {"oracleCard": {"name": "Llanowar Elves"}},
         "categories": ["Ramp"], "deletedAt": "2024-01-01", "quantity": 1},
        {"card": {"oracleCard": {"name": "Delver of Secrets // "
                                         "Insectile Aberration"}},
         "categories": ["Commander"], "quantity": "two"},
        {"card": {"oracleCard": {"name": "Mountain\nCommander"}},
         "quantity": 2},
    ],
}  # fmt: skip


ARCHIDEKT_TEXT = (
    "Commander\n1 Radha, Heir to Keld\n"
    "1 Delver of Secrets // Insectile Aberration\n\n"
    "Companion\n1 Lutri, the Spellchaser\n\n"
    "Deck\n1 Sol Ring\n30 Forest\n1 Kodama's Reach\n2 Mountain Commander\n"
)


# Links: (link, the Archidekt deck number in it or None).
LINK_CASES = [
    ("https://archidekt.com/decks/6780851/radhas_explosive", 6780851),
    ("http://www.archidekt.com/decks/42", 42),
    ("https://archidekt.com/api/decks/42/", 42),
    ("https://archidekt.com/decks/42?tab=stats", 42),
    ("https://archidekt.com/decks/42abc", None),
    ("https://archidekt.com.evil.example/decks/42", None),
    ("https://www.moxfield.com/decks/abcDEF", None),
    ("archidekt.com/decks/42", None),
]


def check_links() -> int:
    """Checks the deck link reader offline."""
    results = support.Results("links")
    text = decklinks.archidekt_text(ARCHIDEKT_DECK)
    if text != ARCHIDEKT_TEXT:
        results.fail(f"Archidekt deck:\n{text}\nexpected:\n{ARCHIDEKT_TEXT}")
    for link, deck_id in LINK_CASES:
        if decklinks.archidekt_id(link) != deck_id:
            results.fail(f"link {link}: expected deck {deck_id}")
    if "More, then Export" not in decklinks.cannot_read(LINK_CASES[6][0]):
        results.fail("the Moxfield link doesn't say how to export")
    return results.finish(len(LINK_CASES) + 2, "read right")


# Pastes: (the lines typed or piped in, the list read from them).
PASTE_CASES = [
    # Enter twice after the list ends it; what comes after isn't read.
    (["1 Sol Ring\n", "1 Forest\n", "\n", "\n", "1 Island\n"],
     "1 Sol Ring\n1 Forest\n"),
    # One blank line (between the commander and the deck) doesn't.
    (["Commander\n", "1 Atraxa\n", "\n", "1 Sol Ring\n"],
     "Commander\n1 Atraxa\n\n1 Sol Ring\n"),
    # Blank lines before the paste starts are skipped.
    (["\n", "\n", "\n", "1 Sol Ring\n", "\n", "\n"], "1 Sol Ring\n"),
    # Windows line ends, and the end of the input without a blank line.
    (["1 Sol Ring\r\n", "1 Forest"], "1 Sol Ring\n1 Forest\n"),
    ([], ""),
    (["\n", "\n"], ""),
]  # fmt: skip


# Results folder names: (what the deck could be called, its folder's name).
FOLDER_CASES = [
    (["Atraxa"], "Atraxa__2026_12_18_1405"),
    (["Songbird, Sonic Screamer"], "Songbird_Sonic_Screamer__2026_12_18_1405"),
    (["Atraxa, Praetors' Voice"], "Atraxa_Praetors_Voice__2026_12_18_1405"),
    # Only letters, digits and single underscores.
    (["My Deck - v2 (final!)"], "My_Deck_v2_final__2026_12_18_1405"),
    (["Lim-D\u00fbl"], "Lim_Dul__2026_12_18_1405"),
    (["\u00c6ther"], "Aether__2026_12_18_1405"),
    # No name, or no letter from A to Z in it: the commander's, if any.
    (["", "Go: Fish?"], "Go_Fish__2026_12_18_1405"),
    (["\u30c7\u30c3\u30ad", "Atraxa"], "Atraxa__2026_12_18_1405"),
    (["..", ""], "deck__2026_12_18_1405"),
    # A long name is cut, and never leaves a third underscore.
    (["x" * 200], "x" * (staging.MAX_NAME - 17) + "__2026_12_18_1405"),
    (["x" * (staging.MAX_NAME - 18) + " y"],
     "x" * (staging.MAX_NAME - 18) + "__2026_12_18_1405"),
]  # fmt: skip


# Where a deck's results folder goes: (the command's options, its parent, the
# folder itself if --out gives it).
LINK = "https://archidekt.com/decks/42/x"
PARENT_CASES = [
    ([LINK], [(modules.RESULTS, "")]),
    # A file you name has it next to it.
    ([os.path.join("a", "b.txt")], [(os.path.abspath("a"), "")]),
    ([LINK, "--out", "here"], [("here", "here")]),
    (["b.txt", LINK, "--out", "here"], [("here", ""), ("here", "")]),
]


# The start of a list, and the deck name it gives.
NAME_CASES = {
    "About\nName My Deck\n\nDeck\n1 Sol Ring": "My Deck",
    "//NAME: My Deck\n1 Sol Ring": "My Deck",
    "// Creatures\n1 Sol Ring": None,
    # A card, not a deck's name.
    "1 Sol Ring\n1 Name Sticker Goblin": None,
    "Name Sticker Goblin\n1 Sol Ring": None,
}


# A line of a list, and the web address it gives the deck.
ADDRESS_CASES = {
    "https://moxfield.com/decks/a": "https://moxfield.com/decks/a",
    "// https://moxfield.com/decks/a": "https://moxfield.com/decks/a",
    "// see https://moxfield.com/decks/a for more": None,
    "1 Sol Ring": None,
}


def _check_titles(results: support.Results) -> int:
    """Checks what a results folder is named after, and where it goes.

    Returns:
        How many cases it checked.
    """
    for text, name in NAME_CASES.items():
        if deckfile.parse(text).get("name") != name:
            results.fail(f"deck name of {text!r}: {deckfile.parse(text)}")
    for line, address in ADDRESS_CASES.items():
        parsed = deckfile.parse(f"{line}\n1 Forest")
        if parsed.get("url") != address or "http" in repr(parsed["blocks"]):
            results.fail(f"web address of {line!r}: {parsed}")
    pair = ["Esika, God of the Tree", "Haldan, Avid Arcanist"]
    cards = {
        pair[0]: support.made_up_card(
            "Esika, God of the Tree // The Prismatic Bridge",
            "Legendary Creature \u2014 God",
            3,
            "",
        )
    }
    listed = deckfile.parse("1 Sol Ring")
    named = deckfile.parse("//NAME: My Deck\n1 Sol Ring")
    unreadable = deckfile.parse("//NAME: \u30c7\u30c3\u30ad\n1 Sol Ring")
    leaders = "Esika_God_of_the_Tree_and_Haldan_Avid_Arcanist"
    cases = (
        (staging.PASTE, listed, leaders),
        # Not the site's name, or the deck's number there.
        (LINK, listed, leaders),
        (LINK, named, "My_Deck"),
        # A name with no letter from A to Z: the commander's is used.
        (LINK, unreadable, leaders),
        ("Atraxa v2.txt", named, "Atraxa_v2"),
    )
    with tempfile.TemporaryDirectory() as parent:
        for source, parsed, expected in cases:
            deck = staging.Deck(source, parent)
            staging.make_folder(deck, parsed.get("name", ""), pair, cards)
            name = os.path.relpath(deck.out_dir, parent)
            if not re.fullmatch(
                expected + r"__\d{4}_\d\d_\d\d_\d{4}(__\d)?", name
            ):
                results.fail(f"{source}: folder {name}, not {expected}")
        here = os.path.join(parent, "here")
        deck = staging.Deck(LINK, parent, out_dir=here)
        staging.make_folder(deck, "My Deck", pair, cards)
        if deck.out_dir != here:
            results.fail(f"--out here: results go in {deck.out_dir}")
    for arguments, places in PARENT_CASES:
        decks = staging.decks_to_check(options.read(None, arguments))
        got = [(deck.parent, deck.out_dir) for deck in decks]
        if got != places:
            results.fail(f"{arguments}: results go in {got}")
    return len(NAME_CASES) + len(ADDRESS_CASES) + 5 + len(PARENT_CASES) + 1


def _check_taken(results: support.Results) -> int:
    """Checks that a deck never writes over another one's results.

    The checks are made at the same moment, as in two windows: looking for a
    name that's free, they'd all find the same one.

    Returns:
        How many cases it checked.
    """
    expected = ["Atraxa", *(f"Atraxa__{number}" for number in range(2, 9))]
    at_once = threading.Barrier(len(expected))
    with (
        tempfile.TemporaryDirectory() as parent,
        mock.patch.object(staging, "folder_name", return_value="Atraxa"),
    ):
        decks = [staging.Deck(LINK, parent) for _ in expected]

        def make(deck: staging.Deck) -> None:
            """Makes one deck's folder once every other is about to."""
            at_once.wait()
            staging.make_folder(deck, "", [], {})

        checks = [threading.Thread(target=make, args=[deck]) for deck in decks]
        for check in checks:
            check.start()
        for check in checks:
            check.join()
        made = sorted(os.path.relpath(deck.out_dir, parent) for deck in decks)
        if made != expected:
            results.fail(f"folders made at once: {made}")
    return len(expected)


def check_staging() -> int:
    """Checks the staging folder, pastes and results folder names.

    Returns:
        How many failed.
    """
    results = support.Results("staging")
    for lines, expected in PASTE_CASES:
        got = paste.read(lines)
        if got != expected:
            results.fail(f"paste {lines!r}: got {got!r}, expected {expected!r}")
    when = datetime.datetime(2026, 12, 18, 14, 5)
    for titles, expected in FOLDER_CASES:
        got = staging.folder_name(titles, when)
        if got != expected:
            results.fail(f"folder of {titles}: got {got!r}")
    with tempfile.TemporaryDirectory() as folder:
        for name in ("b.txt", "A.dek", "c.csv", "README.txt", "notes.md"):
            with open(os.path.join(folder, name), "w") as staged_file:
                staged_file.write("1 Sol Ring\n")
        os.mkdir(os.path.join(folder, "old results.txt"))
        found = [os.path.basename(path) for path in staging.staged(folder)]
        if found != ["A.dek", "b.txt", "c.csv"]:
            results.fail(f"staging folder: found {found}")
        if staging.staged(os.path.join(folder, "missing")):
            results.fail("a missing staging folder holds decks")
    return results.finish(
        len(PASTE_CASES)
        + len(FOLDER_CASES)
        + 2
        + _check_titles(results)
        + _check_taken(results)
    )


def timed_paste(bursts: list[tuple[float, str]]) -> tuple[list[str], int]:
    """Feeds text into until_enter through a pipe, as a terminal would.

    Args:
        bursts: (seconds to wait first, text to send), in order; the pipe
            closes after the last.

    Returns:
        The lines until_enter gave, and how many times it hinted.
    """
    read_end, write_end = os.pipe()
    hints: list[int] = []

    def write() -> None:
        """Sends each burst after its wait, then closes the pipe."""
        with os.fdopen(write_end, "w", encoding="utf-8") as pipe:
            for wait, text in bursts:
                time.sleep(wait)
                pipe.write(text)
                pipe.flush()

    writer = threading.Thread(target=write)
    writer.start()
    with os.fdopen(read_end, encoding="utf-8") as stream:
        got = list(
            paste.until_enter(
                stream,
                hint=lambda: hints.append(1),
                enter_pause=0.2,
                min_lines=5,
                quiet=0.5,
                settle=0.2,
            )
        )
        writer.join()
    return got, len(hints)


def check_paste_enter() -> int:
    """Checks that a terminal paste ends at the Enter after it.

    A paste is one burst of lines (a blank line before the commander
    included), which a busy computer can hold up partway. A paste with no
    newline at its end holds its last line back until Enter sends it, after a
    pause: that line is read, and nothing after. Slow typing isn't a paste.
    """
    cards = "".join(f"1 Card {n}\n" for n in range(6)) + "\n"
    lines = cards.splitlines(keepends=True)
    # Long after the paste has settled, so a busy computer (every check at
    # once) doesn't run the two together.
    late = (1.0, "1 Too Late\n")
    slow = [(0.25, "1 A\n"), (0.25, "1 B\n"), (0.25, "1 C\n")]
    checks = [
        (
            "no newline at the end: Enter sends the commander",
            timed_paste([(0, cards), (0.3, "1 Commander\n"), late])
            == ([*lines, "1 Commander\n"], 0),
        ),
        (
            "a newline at the end: Enter sends an empty line",
            timed_paste([(0, cards + "1 Commander\n"), (0.3, "\n"), late])
            == ([*lines, "1 Commander\n", "\n"], 0),
        ),
        (
            "a slow Enter: a reminder, then the commander",
            timed_paste([(0, cards), (0.8, "1 Commander\n"), late])
            == ([*lines, "1 Commander\n"], 1),
        ),
        (
            "a paste that stalls twice is read to its end",
            timed_paste([(0, cards), (0.3, cards), (0.3, cards), (0.3, "\n")])
            == ([*lines * 3, "\n"], 0),
        ),
        (
            "slow typing isn't a paste",
            timed_paste(slow * 2) == ([line for _, line in slow * 2], 0),
        ),
    ]
    return support.tally("paste Enter", checks)


# A list with an accent and a Windows line end, as it's saved and as it's
# read.
SAVED_LIST = "1 J\u00f6tun Grunt\r\n30 Forest\r\n"
READ_LIST = [[(1, "J\u00f6tun Grunt"), (30, "Forest")]]
# Notepad's "ANSI", "Unicode" and "Unicode big endian" among them.
ENCODINGS = ("utf-8", "utf-8-sig", "cp1252", "utf-16", "utf-32")


def check_files() -> int:
    """Checks a list reads the same however it was saved.

    One that isn't text, or is far too big, is refused with a message.
    """
    checks = []
    with tempfile.TemporaryDirectory() as folder:
        path = os.path.join(folder, "deck.txt")

        def save(data: bytes) -> None:
            """Saves the file."""
            with open(path, "wb") as saved:
                saved.write(data)

        def refused() -> str:
            """Returns why the file isn't read, or ""."""
            try:
                deckfile.read(path)
            except SystemExit as error:
                return str(error.code)
            return ""

        for encoding in ENCODINGS:
            save(SAVED_LIST.encode(encoding))
            checks.append(
                (encoding, deckfile.read(path)["blocks"] == READ_LIST)
            )
        save(codecs.BOM_UTF16_BE + SAVED_LIST.encode("utf-16-be"))
        checks.append(("utf-16-be", deckfile.read(path)["blocks"] == READ_LIST))
        save("J\u00f6tun Grunt = rock\r\n".encode("utf-16"))
        checks.append(
            (
                "overrides too",
                cardsort.read_overrides(path) == {"j\u00f6tun grunt": "rock"},
            )
        )
        save(b"\x89PNG\r\n\x1a\n\x00\x00\x00\rIHDR")
        checks.append(("a picture", "isn't a text file" in refused()))
        save(b"1 Forest\n" * (plain_text.MAX_BYTES // 9 + 1))
        checks.append(("a huge file", "too big" in refused()))
    return support.tally("files", checks)
