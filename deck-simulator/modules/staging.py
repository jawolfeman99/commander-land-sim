"""Finds the decks to check, reads them and makes their results folders.

A deck can come from the staging folder (decks/: every decklist file in it,
checked one after another), from a file or link given on the command line,
or from a list pasted into the terminal (paste.py).

Typical use:

    for deck in staging.decks_to_check(args):       # args from options.read
        parsed = staging.read_decklist(deck)
        staging.make_folder(deck, parsed.get("name", ""), commander, cards)
        deck.out_dir                                # its results go here
"""

import contextlib
import dataclasses
import datetime
import os
import re
import sys

import modules
from modules import (
    deckfile,
    decklinks,
    options,
    paste,
    results,
    scryfall,
    wording,
)

# Decklist files the staging folder holds: text exports, MTGO's .dek and
# CSV exports.
EXTENSIONS = (".txt", ".dek", ".csv")
# A pasted list's source: analyze.py --paste, or "-" on the command line.
PASTE = "-"
# The longest results folder name: long enough for any deck name, short
# enough to stay well inside Windows' 260-character path limit.
MAX_NAME = 80
# Goes between a results folder's parts (the deck's name, the date and time).
# A name never has two underscores in a row, so the parts can't run together.
SEPARATOR = "__"
# What a deck with no name and no commander is called there.
NO_NAME = "deck"


@dataclasses.dataclass
class Deck:
    """One deck to check, and where its results go.

    Attributes:
        source: A file path, a link, or PASTE for a pasted list.
        parent: The folder its results folder goes in.
        out_dir: The folder its results are written to. "" until the list is
            read, which can say the deck's name (see make_folder), unless
            --out gives it.
        listing: The list's text when it came from a paste or a link, saved
            with the results as it came; "" for a file.
    """

    source: str
    parent: str
    out_dir: str = ""
    listing: str = ""

    @property
    def is_file(self) -> bool:
        """Tells whether the deck is a file, not a link or a paste."""
        return self.source != PASTE and not decklinks.is_link(self.source)

    @property
    def label(self) -> str:
        """Says which deck it is, on the screen: its file, link or paste."""
        if self.source == PASTE:
            return "pasted list"
        return os.path.abspath(self.source) if self.is_file else self.source

    @property
    def shared_label(self) -> str:
        """Says which deck it is, in the files: no folders, for a file.

        People share their reports, and a folder's path has the name they
        use on their computer.
        """
        return os.path.basename(self.source) if self.is_file else self.label

    @property
    def short_name(self) -> str:
        """Names a deck that has no name or commander, for the page titles."""
        if self.is_file:
            return os.path.splitext(self.shared_label)[0]
        return self.label


def decks_to_check(args: options.Options) -> list[Deck]:
    """Works out which decks to check and where each one's results go.

    No deck given: every decklist in the staging folder, or, when it holds
    none and someone is at the keyboard, a pasted list. A pasted list is
    read here, before any deck is checked.

    Raises:
        SystemExit: There's no deck to check, or --out is a folder with
            your own files where the results would go; the message says what
            to do.
    """
    sources = list(args.decklists)
    # "-" is the older way to ask for a paste; it still works.
    if args.paste and PASTE not in sources:
        sources.append(PASTE)
    from_staging = not sources
    if from_staging:
        sources = staged(args.decks)
        if not sources:
            if args.menu or not sys.stdin.isatty():
                raise SystemExit(_nothing_to_check(args.decks, args.menu))
            print(_nothing_to_check(args.decks) + "\n")
            sources = [PASTE]
        else:
            print(
                f"Checking {wording.plural(len(sources), 'deck')} from "
                f"{args.decks}\n"
            )
    options.check(args, len(sources))
    if args.out and len(sources) == 1:
        taken = results.in_the_way(args.out, sources[0])
        if taken:
            raise SystemExit(
                f"--out {args.out} has files of yours that the results would "
                f"replace: {wording.join_words(taken)}. Give --out a new "
                "folder, or an earlier check's to replace its results."
            )
    pasted = paste.ask() if PASTE in sources else ""
    decks = []
    for source in sources:
        deck = Deck(source, args.out or modules.RESULTS)
        if source == PASTE:
            deck.listing = pasted
        if args.out and len(sources) == 1:
            deck.out_dir = args.out
        elif not args.out and deck.is_file and not from_staging:
            # A file you name: its results go next to it.
            deck.parent = os.path.dirname(os.path.abspath(source))
        decks.append(deck)
    return decks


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


def _nothing_to_check(folder: str, menu: bool = False) -> str:
    """Says how to give a deck when none was given and the folder is empty.

    Args:
        folder: The staging folder, which holds no decklists.
        menu: Run from the check-decks menu: name its choices, not commands.
    """
    if menu:
        return (
            f"There are no decklists (.txt, .dek or .csv) in the decks "
            f"folder ({folder}).\nSave your deck's text export there and pick "
            f"1 again, or pick 2 to check a file somewhere else, or 3 to "
            f"paste a list."
        )
    return (
        f"No deck to check: there are no decklists (.txt, .dek or .csv) in "
        f"{folder}.\nAny of these works:\n"
        f"  put exported decklists in that folder, then run: python "
        f"analyze.py\n"
        f"  name a file:   python analyze.py "
        f'"C:\\path\\to\\mydeck.txt"\n'
        f"  give a link:   python analyze.py "
        f"https://archidekt.com/decks/123456\n"
        f"  paste a list:  python analyze.py --paste"
    )


def read_decklist(deck: Deck, menu: bool = False) -> deckfile.ParsedList:
    """Reads a deck's list from its file, link or paste.

    A link's list is kept in deck.listing, to be saved with the results as it
    came.

    Args:
        deck: The deck to read.
        menu: Run from the check-decks menu: name its choices, not commands.

    Returns:
        The list as read.

    Raises:
        SystemExit: The file or link can't be read; the message says what to
            do.
    """
    if not deck.is_file:
        name = ""
        if deck.source != PASTE:
            try:
                deck.listing, name = decklinks.fetch(deck.source)
            except ValueError as error:
                raise SystemExit(str(error)) from error
        parsed = deckfile.one_copy_each(deckfile.parse(deck.listing))
        if name:
            parsed["name"] = name
        if deck.source != PASTE:
            parsed["url"] = deck.source.strip()
        return parsed
    if not os.path.isfile(deck.source):
        where = os.path.dirname(os.path.abspath(deck.source))
        if menu:
            raise SystemExit(
                f"There's no file {deck.source!r} (looked in {where}). Pick "
                f"2 again and drag the file into the window to get its path "
                f"right, or pick 3 to paste the list."
            )
        raise SystemExit(
            f"There's no file {deck.source!r} (looked in {where}). Give the "
            f"file's full path, put it in the decks folder, or paste the "
            f"list: python analyze.py --paste"
        )
    return deckfile.read(deck.source)


def make_folder(
    deck: Deck,
    name: str,
    commander: list[str],
    cards: dict[str, scryfall.Card],
) -> None:
    """Makes a deck's results folder: its name, the date and the time.

    A file's name is the deck's. A link's or paste's is the one the site or
    list gives it, or else its commander's (a two-faced card's front, both of
    a pair). Checking a deck again keeps the results it had: a name that's
    taken gets __2, __3, ... added, even if another check running right now
    took it. The folder --out names stays as it is.

    Args:
        deck: The deck, which gets its out_dir.
        name: The name its list or the site gives it, or "".
        commander: The commander name(s) as listed.
        cards: {name as listed: card}.
    """
    if deck.out_dir:
        os.makedirs(deck.out_dir, exist_ok=True)
        return
    leaders = " and ".join(
        (cards[name]["name"] if name in cards else name).split(" // ")[0]
        for name in commander
    )
    titles = [deck.short_name] if deck.is_file else [name, leaders]
    titled = folder_name(titles, datetime.datetime.now())
    os.makedirs(deck.parent, exist_ok=True)
    deck.out_dir = _make_new(os.path.join(deck.parent, titled))


def folder_name(titles: list[str], when: datetime.datetime) -> str:
    """Puts a deck's name and the time of its check in a folder's name.

    It holds only letters, digits and underscores (see _safe), at most
    MAX_NAME of them.

    Args:
        titles: What the deck could be called, best first. The first with a
            letter (A to Z) or digit in it is used, or NO_NAME.
        when: The time of the check.

    Returns:
        Such as "Captain_Benjamin_Sisko__2026_12_18_1405".
    """
    time = f"{SEPARATOR}{when:%Y_%m_%d_%H%M}"
    names = (_safe(title, MAX_NAME - len(time)) for title in titles)
    return next(filter(None, names), NO_NAME) + time


def _safe(name: str, length: int) -> str:
    """Puts a name in letters, digits and single underscores, cut to length.

    Spaces and punctuation become an underscore, and accents are dropped:
    "Songbird, Sonic Screamer" is Songbird_Sonic_Screamer and "Lim-D\u00fbl"
    is Lim_Dul. Such a name works in every system's paths and commands.
    """
    # No name is longer than this.
    letters = wording.without_accents(name[:1000])
    plain = re.sub(r"[^A-Za-z0-9]+", "_", letters).strip("_")
    return plain[:length].rstrip("_")


def _make_new(folder: str) -> str:
    """Makes a folder, adding __2, __3, ... if there's one there already.

    Looking first and making it after would let two checks take the same one.
    """
    path, number = folder, 1
    while True:
        with contextlib.suppress(FileExistsError):
            os.mkdir(path)
            return path
        number += 1
        path = f"{folder}{SEPARATOR}{number}"
