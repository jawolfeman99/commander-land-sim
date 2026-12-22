"""Finds the decks to check, reads them and names their results folders.

A deck can come from the staging folder (decks/: every decklist file in it,
checked one after another), from a file or link given on the command line,
or from a list pasted into the terminal (paste.py).

Typical use:

    for deck in staging.decks_to_check(args):       # args from options.read
        parsed = staging.read_decklist(deck)
        staging.name_folder(deck, parsed, commander, cards)
        deck.out_dir                                # its results go here
"""

import dataclasses
import datetime
import os
import re
import sys
import unicodedata

import modules
from modules import deckfile, decklinks, options, paste, scryfall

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


@dataclasses.dataclass
class Deck:
    """One deck to check, and where its results go.

    Attributes:
        source: A file path, a link, or PASTE for a pasted list.
        out_dir: The folder its results are written to.
        listing: The list's text when it came from a paste or a link, saved
            with the results as it came; "" for a file.
        untitled: Whether out_dir still needs the deck's name put first,
            which isn't known until the list is read (see name_folder).
    """

    source: str
    out_dir: str
    listing: str = ""
    untitled: bool = False

    @property
    def label(self) -> str:
        """Says what the deck is, for the report: its file, link or paste."""
        if self.source == PASTE:
            return "pasted list"
        if decklinks.is_link(self.source):
            return self.source
        return os.path.abspath(self.source)

    @property
    def short_name(self) -> str:
        """Names a deck that has no name or commander, for the page titles."""
        if self.source == PASTE or decklinks.is_link(self.source):
            return self.label
        return os.path.splitext(os.path.basename(self.source))[0]


def decks_to_check(args: options.Options) -> list[Deck]:
    """Works out which decks to check and where each one's results go.

    No deck given: every decklist in the staging folder, or, when it holds
    none and someone is at the keyboard, a pasted list. A pasted list is
    read here, before any deck is checked.

    Raises:
        SystemExit: There's no deck to check; the message says how to give
            one.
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
                f"Checking {len(sources)} deck"
                f"{'s' if len(sources) > 1 else ''} from {args.decks}\n"
            )
    options.check(args, len(sources))
    pasted = paste.ask() if PASTE in sources else ""
    names = folder_names(sources)
    decks = []
    for source, name in zip(sources, names, strict=True):
        if args.out and len(sources) == 1:
            out_dir = args.out
        elif args.out:
            out_dir = os.path.join(args.out, name)
        elif from_staging or source == PASTE or decklinks.is_link(source):
            out_dir = os.path.join(modules.RESULTS, name)
        else:
            # A file you name: its results go next to it.
            out_dir = os.path.join(
                os.path.dirname(os.path.abspath(source)), name
            )
        decks.append(
            Deck(
                source,
                out_dir,
                pasted if source == PASTE else "",
                untitled=(source == PASTE or decklinks.is_link(source))
                and not (args.out and len(sources) == 1),
            )
        )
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
    if deck.source == PASTE or decklinks.is_link(deck.source):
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


def name_folder(
    deck: Deck,
    parsed: deckfile.ParsedList,
    commander: list[str],
    cards: dict[str, scryfall.Card],
) -> None:
    """Starts a paste's or link's results folder with the deck's name.

    That's the name the list or site gives the deck, or else its commander's
    (a two-faced card's front, both of a pair). A deck with neither keeps the
    name it had.
    """
    if not deck.untitled:
        return
    leaders = " and ".join(
        (cards[name]["name"] if name in cards else name).split(" // ")[0]
        for name in commander
    )
    folder, name = os.path.split(deck.out_dir)
    deck.out_dir = os.path.join(
        folder, titled(name, parsed.get("name") or "", leaders)
    )
    deck.untitled = False


def _safe(name: str, length: int) -> str:
    """Puts a name in letters, digits and single underscores, cut to length.

    Spaces and punctuation become an underscore, and accents are dropped:
    "Songbird, Sonic Screamer" is Songbird_Sonic_Screamer and "Lim-D\u00fbl"
    is Lim_Dul. Such a name works in every system's paths and commands.
    """
    # No name is longer than this.
    letters = name[:1000].replace("\u00c6", "Ae").replace("\u00e6", "ae")
    letters = "".join(
        letter
        for letter in unicodedata.normalize("NFKD", letters)
        if not unicodedata.combining(letter)
    )
    plain = re.sub(r"[^A-Za-z0-9]+", "_", letters).strip("_")
    return plain[: max(length, 0)].rstrip("_")


def titled(name: str, *titles: str) -> str:
    """Puts a deck's name at the start of its results folder's name.

    The time or deck number stays at the end, so two decks (or two checks of
    one pasted deck) don't share a folder.

    Args:
        name: A paste's or link's name from folder_names.
        titles: The deck's name, then its commander's. The first with a
            letter (A to Z) or digit in it is used.

    Returns:
        "Captain_Benjamin_Sisko__2026_12_18_1405" for a paste,
        "My_Deck__archidekt_42" for a link, or the name as it was with no
        title.
    """
    ending = name.removeprefix("pasted" + SEPARATOR)
    for title in titles:
        start = _safe(title, MAX_NAME - len(SEPARATOR + ending))
        if start:
            return start + SEPARATOR + ending
    return name


def folder_names(
    sources: list[str], now: datetime.datetime | None = None
) -> list[str]:
    """Names each deck's results folder, with no two the same.

    A file's folder is named after the file (Atraxa.txt: Atraxa), an
    Archidekt link's after the deck number (archidekt_123456), and a pasted
    list after the time it was pasted (pasted__2026_12_18_1405). Once a link
    or paste has been read, titled() puts the deck's name first. A name used
    twice in one run gets __2, __3, ... added. Names hold only letters,
    digits and underscores (see _safe), at most MAX_NAME before that number.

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
            name = "pasted" + SEPARATOR + now.strftime("%Y_%m_%d_%H%M")
        elif decklinks.is_link(source):
            deck_id = decklinks.archidekt_id(source)
            name = f"archidekt_{deck_id}" if deck_id is not None else "link"
        else:
            # The file name is at the end; no path is longer than this.
            name = os.path.splitext(os.path.basename(source[-1000:]))[0]
            name = _safe(name, MAX_NAME) or "deck"
        seen[name.lower()] = seen.get(name.lower(), 0) + 1
        if seen[name.lower()] > 1:
            name += f"{SEPARATOR}{seen[name.lower()]}"
        names.append(name)
    return names
