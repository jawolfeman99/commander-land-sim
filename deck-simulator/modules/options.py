"""The command line: every option analyze.py takes.

A new option is a line in Options and one in _parser. Whatever uses it reads
it from Options, so the type check knows its name.

Typical use:

    args = options.read(__doc__)       # the text at the top of --help
    options.check(args, deck_count=1)
    fixes = options.card_fixes(args.as_, ["Sol Ring", "Exsanguinate"])
"""

import argparse
import os
from collections.abc import Sequence

import modules
from modules import cardsort, run_sims


class Options:
    """What the command line asked for. _parser says what each one is for."""

    decklists: list[str]
    paste: bool
    decks: str
    commander: list[str] | None
    overrides: str | None
    as_: list[str]
    sims: list[str] | None
    games: int
    batches: int
    until_sure: bool
    workers: int | None
    out: str | None
    classify_only: bool
    explain: list[str]
    redraw: list[str]
    offline: bool
    no_commander_ability: bool
    open: bool
    menu: bool
    refresh_lists: bool


def read(about: str | None, words: Sequence[str] | None = None) -> Options:
    """Reads the command line.

    Args:
        about: What --help says above the options.
        words: The options as typed (default: this run's).

    Returns:
        Every option, with its default if it wasn't given.

    Raises:
        SystemExit: An option that isn't one, or --help.
    """
    return _parser(about).parse_args(words, namespace=Options())


def _at_least_one(text: str) -> int:
    """Reads an option's number: a whole one, 1 or more."""
    number = int(text)
    if number < 1:
        raise argparse.ArgumentTypeError("it must be 1 or more")
    return number


# What argparse calls it in "invalid whole number value: 'lots'".
_at_least_one.__name__ = "whole number"


def _parser(about: str | None) -> argparse.ArgumentParser:
    """Lists the options, with their help."""
    parser = argparse.ArgumentParser(
        description=about,
        formatter_class=argparse.RawDescriptionHelpFormatter,
    )
    parser.add_argument(
        "decklists",
        nargs="*",
        metavar="DECK",
        help="decklist files (a full path works) or public Archidekt deck "
        "links (default: every decklist in the decks folder)",
    )
    parser.add_argument(
        "--paste",
        action="store_true",
        help="paste a decklist into this window and check it (ends at the "
        "Enter after it, or two blank lines)",
    )
    # "--decks" is its older name.
    parser.add_argument(
        "--staging",
        "--decks",
        dest="decks",
        metavar="FOLDER",
        default=modules.DECKS,
        help="the folder checked when no deck is given (default: the decks "
        "folder here)",
    )
    parser.add_argument(
        "--commander",
        action="append",
        metavar="NAME",
        help="your commander's exact name (twice for partners; one deck only)",
    )
    parser.add_argument(
        "--overrides",
        metavar="FILE",
        help="file of 'Card Name = kind' lines (used for every deck checked)",
    )
    parser.add_argument(
        "--as",
        dest="as_",
        action="append",
        default=[],
        metavar="NAME=KIND",
        help='sort one card yourself, e.g. --as "Welcoming Vampire=value" or '
        '--as "Exsanguinate=spell 6" (repeat as needed; one deck only)',
    )
    parser.add_argument(
        "--sims",
        nargs="+",
        choices=run_sims.SIMS,
        metavar="SIM",
        help="run only these sims (default: all): " + ", ".join(run_sims.SIMS),
    )
    parser.add_argument(
        "--games",
        type=_at_least_one,
        default=20000,
        metavar="N",
        help="games per sim (the most, with --until-sure; default: 20000)",
    )
    parser.add_argument(
        "--batches",
        type=_at_least_one,
        default=10,
        metavar="N",
        help="split each sim's games into this many batches, played on "
        "every core; their spread is the margin of error (1: the videos' "
        "single run, no margin)",
    )
    parser.add_argument(
        "--until-sure",
        action="store_true",
        help="stop each sim once its margin of error is under a tenth of its "
        "answer (often a few thousand games)",
    )
    parser.add_argument(
        "--workers",
        type=_at_least_one,
        default=None,
        metavar="N",
        help="processes to play in (default: one per core)",
    )
    parser.add_argument(
        "--out",
        metavar="FOLDER",
        help="output folder: one deck's results, or for several decks the "
        "folder their results folders go in (default: next to a file you "
        "name, or the results folder)",
    )
    parser.add_argument(
        "--sort-only",
        "--classify-only",
        dest="classify_only",
        action="store_true",
        help="sort the cards into lands, ramp, draw and spells; run no sims",
    )
    parser.add_argument(
        "--explain",
        action="append",
        default=[],
        metavar="CARD",
        help="show how the sorter reads a card and why, then stop (repeat "
        "for more cards)",
    )
    parser.add_argument(
        "--redraw",
        nargs="+",
        default=[],
        metavar="FOLDER",
        help="draw the pages of these results folders again from their saved "
        "numbers, without playing the sims (to see a change to the pages)",
    )
    parser.add_argument(
        "--offline",
        action="store_true",
        help="use cached cards and the saved banned/Game Changer lists only",
    )
    parser.add_argument(
        "--no-commander-ability",
        action="store_true",
        help="the commander does nothing once cast, as in the videos",
    )
    parser.add_argument(
        "--open",
        action="store_true",
        help="open each deck's report.html in your browser when it's done "
        "(the check-decks launchers do this)",
    )
    parser.add_argument(
        "--menu",
        action="store_true",
        help="for the check-decks menu: messages point to its choices, and "
        "an empty decks folder doesn't ask for a paste",
    )
    parser.add_argument(
        "--refresh-lists",
        action="store_true",
        help="fetch the banned and Game Changer lists now, even if a day "
        "hasn't passed",
    )
    return parser


def check(args: Options, deck_count: int) -> None:
    """Stops before any deck is checked if an option can't be used.

    Raises:
        SystemExit: --commander or --as with several decks (they name one
            deck's cards), an overrides file that isn't there, or --out
            with no folder.
    """
    if args.out == "":
        raise SystemExit("--out needs a folder's name.")
    if args.commander and deck_count > 1:
        raise SystemExit(
            f"--commander names one deck's commander, but {deck_count} decks "
            f"are being checked. Mark the commander in each list instead (a "
            f"'Commander' line above it, or *CMDR* after it), or check that "
            f"deck on its own."
        )
    if args.as_ and deck_count > 1:
        raise SystemExit(
            f"--as names one deck's cards, but {deck_count} decks are being "
            f"checked. Put the fixes in a file for --overrides instead, or "
            f"check that deck on its own."
        )
    if args.overrides and not os.path.isfile(args.overrides):
        raise SystemExit(
            f"There's no overrides file '{args.overrides}' (looked in "
            f"{os.getcwd()}). Give the file's full path."
        )


def card_fixes(lines: list[str], names: list[str]) -> dict[str, str]:
    """Reads --as "Name=kind" fixes into the sorter's overrides.

    Args:
        lines: "Name=kind" or "Name=spell 6", as given.
        names: The deck's card names, to catch a misspelled name.

    Returns:
        {lowercase card name: "kind flags"}, as classify.build takes them.

    Raises:
        SystemExit: A line without "=", a name not in the deck, or a kind
            the sims don't have.
    """
    overrides = {}
    in_deck = {name.lower() for name in names}
    for line in lines:
        try:
            name, spec = cardsort.read_fix(line)
        except ValueError as error:
            raise SystemExit(f"--as {error}") from None
        if name not in in_deck:
            raise SystemExit(f"--as {line!r}: no such card in the deck")
        overrides[name] = spec
    return overrides
