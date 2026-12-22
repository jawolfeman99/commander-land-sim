#!/usr/bin/env python3
"""Checks any Commander deck with every sim in this project.

Give it decklists as text (Moxfield, Archidekt, Arena or MTGO exports),
links to public Archidekt decks, or a list pasted into the terminal. It
looks up every card on Scryfall (and keeps it for 30 days),
sorts them into lands, ramp, draw and other spells, and runs each deck
through every folder's sim, each asking the question from its video.

    python3 analyze.py              # every decklist in the decks/ folder
    python3 analyze.py mydeck.txt   # one file (or several, or a full path)
    python3 analyze.py https://archidekt.com/decks/123456   # from a link
    python3 analyze.py --paste      # paste a list, then press Enter
    commander-sim                   # the same, from any folder, once
                                    # installed: python -m pip install -e .
    python3 analyze.py mydeck.txt --games 3000              # quick look
    python3 analyze.py mydeck.txt --until-sure              # stop once sure
    python3 analyze.py mydeck.txt --sims ramp tapped curve  # just these
    python3 analyze.py mydeck.txt --commander "Atraxa, Praetors' Voice"
    python3 analyze.py mydeck.txt --overrides fixes.txt     # fix the sorting
    python3 analyze.py mydeck.txt --as "Exsanguinate=spell 6"  # ...one card
    python3 analyze.py mydeck.txt --sort-only               # sorting only
    python3 analyze.py mydeck.txt --refresh-lists           # re-fetch bans
    python3 analyze.py --explain "Thrill of Possibility"    # why that sort?

It also flags banned cards and lists your Game Changers, with the lowest
Commander bracket they allow. Those two lists come from Scryfall and are
re-fetched daily, so bans, unbans and Game Changer changes show up on their
own.

Each deck gets a folder of results. Decks from the decks/ folder, links
and pasted lists go in results/ (results/mydeck/,
results/My Deck_archidekt_123456/, results/Atraxa_<date>_<time>/). A link's
or paste's folder starts with the deck's name, or its commander's if the list
doesn't say. A file you name goes next to the file. With --out, one deck's
results go in that folder, several decks' in folders inside it. Each folder
holds:
    report.html         start here: the report, with links to the rest
    decklist.html       the deck by card type, and how the sims count each card
    sims.html           every sim's question, answer and numbers
    decklist.txt        the deck by card type, as text
    report.txt          what's printed on screen
    data/               the raw numbers, for spreadsheets and programs:
                        classification.csv, sims.csv, deck.json, and a pasted
                        or linked list as it came

The first three answers play your whole deck: next to a benchmark deck (36
lands, 8 ramp, 10 draw, with your commander), with 3 fewer to 3 more lands,
and with the one-card swap (a land, a rock, a draw spell...) that helps it
most. The rest ask each video's question with your deck's numbers.

The sorting is done by text rules, so check decklist.html. To fix a
card, put a line like "Smothering Tithe = rock" in a text file and pass it
with --overrides, or give it as --as "Smothering Tithe=rock" (see
modules/cardsort.py for the kinds).

Only the first run of a new deck needs internet; later ones use it to catch
reworded cards and new bans if it's there. Python standard library only.
"""

import argparse
import csv
import dataclasses
import json
import os
import pathlib
import sys
import textwrap
import webbrowser
from typing import Any

from modules import (
    cardsort,
    classify,
    commanders,
    console,
    deckbuilding,
    deckfile,
    decklinks,
    decklist,
    explain,
    html_report,
    legality,
    notes,
    result_pages,
    run_sims,
    scryfall,
    sim_rows,
    sim_tables,
    staging,
)

# Wider than the progress line ("Playing sims: 1234 of 1234 batches").
PROGRESS_WIDTH = 60
# The raw numbers go in this folder inside the results.
DATA = "data"
CLASSIFICATION_FIELDS = [
    "name",
    "listed_as",
    "qty",
    "mv",
    "kind",
    "tapped",
    "fetch",
    "why",
    "not_modeled",
]


class Tee:
    """Prints each line and keeps it for report.txt."""

    def __init__(self) -> None:
        """Starts with no lines."""
        self.lines: list[str] = []

    def __call__(self, line: str = "") -> None:
        """Prints text and keeps it, clearing any progress line first.

        A line too long to read is wrapped, set in under its start.
        """
        clear_progress()
        for part in line.split("\n"):
            indent = " " * (len(part) - len(part.lstrip()))
            wrapped = [part]
            if len(part) > sim_tables.WIDTH:
                wrapped = textwrap.wrap(
                    part.strip(),
                    sim_tables.WIDTH,
                    initial_indent=indent,
                    subsequent_indent=indent + "  ",
                    break_long_words=False,
                    break_on_hyphens=False,
                )
            for piece in wrapped:
                print(piece, flush=True)
                self.lines.append(piece)

    def section(self, title: str) -> None:
        """Starts a part of the report with an underlined heading."""
        self(f"\n{title.upper()}\n{'-' * len(title)}")


def parse_args() -> argparse.Namespace:
    """Reads the command line."""
    parser = argparse.ArgumentParser(
        description=__doc__,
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
        default=staging.DECKS,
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
        type=int,
        default=20000,
        metavar="N",
        help="games per sim (the most, with --until-sure; default: 20000)",
    )
    parser.add_argument(
        "--batches",
        type=int,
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
        type=int,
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
    return parser.parse_args()


def look_up_cards(
    names: list[str], offline: bool, log: Tee
) -> tuple[dict[str, scryfall.Card], list[str]]:
    """Fetches the deck's cards, stopping with a message if it can't.

    Args:
        names: Every card name in the list.
        offline: Use the card cache only.
        log: The report.

    Returns:
        ({name as listed: card}, the names not found, sorted).

    Raises:
        SystemExit: Scryfall can't be reached, too many cards are missing
            from the cache, or no card was found at all.
    """
    try:
        cards = scryfall.lookup(names, offline=offline, log=log)
    except scryfall.UnreachableError as error:
        raise SystemExit(
            f"{error}\nCheck your internet connection and run it again. "
            f"(--offline runs with the cached cards only, skipping the rest.)"
        ) from None
    unknown = sorted({name for name in names if name not in cards})
    if offline and unknown and len(unknown) * 2 > len(set(names)):
        raise SystemExit(
            f"{len(unknown)} of {len(set(names))} cards aren't in the card "
            f"cache yet, too many to check the deck without them. Run once "
            f"without --offline to fetch them from Scryfall."
        )
    if not set(names) - set(unknown):
        raise SystemExit(
            "None of the cards in this list were found on Scryfall. Is it a "
            'decklist (one card per line, like "1 Sol Ring")?'
        )
    return cards, unknown


def report_legality(
    args: argparse.Namespace,
    names: list[str],
    cards: dict[str, scryfall.Card],
    commander: list[str],
    entries: list[classify.Entry],
    parsed: deckfile.ParsedList,
    log: Tee,
) -> tuple[dict[str, Any], legality.Result | None]:
    """Reports every way the deck breaks the rules.

    The commander and companion, previewed and never-legal cards, colors,
    duplicates, and the banned and Game Changer lists.

    Returns:
        (the commander's deck-building rules, legality.check's result or
        None without lists).
    """
    commander_cards = [cards[name] for name in commander if name in cards]
    companion = commanders.find_companion(parsed, cards, commander)
    report_card_problems(
        names, cards, commander_cards, companion, args.offline, log
    )
    rules = report_commander_rules(
        commander_cards, commander, entries, cards, log
    )
    report_duplicates(entries, cards, commander, parsed, log)
    legal = report_lists(args, cards, commander_cards, entries, companion, log)
    return rules, legal


def report_card_problems(
    names: list[str],
    cards: dict[str, scryfall.Card],
    commander_cards: list[scryfall.Card],
    companion: list[str],
    offline: bool,
    log: Tee,
) -> None:
    """Reports the commander's and companion's problems, and odd cards.

    Odd cards: previewed, never legal, or not found.
    """
    problem = commanders.commander_problem(commander_cards)
    if problem:
        log(f"Warning: {problem}.")
    for name, release in deckbuilding.unreleased(names, cards):
        log(
            f"Note: {name} isn't out until {release}, so it isn't legal yet "
            f"(Scryfall lists previewed cards as not legal until their set "
            f"comes out)."
        )
    never_legal = deckbuilding.not_legal(names, cards)
    if never_legal:
        log(
            f"Warning: not Commander cards at all (Un-set acorn, Alchemy or "
            f"playtest cards): {', '.join(never_legal)}"
        )
    if companion:
        log(
            f"Companion (outside the deck, not played by the sims): "
            f"{', '.join(companion)}"
        )
    unknown = sorted({name for name in names if name not in cards})
    if unknown:
        where = (
            "not in the card cache (--offline)"
            if offline
            else "not found on Scryfall"
        )
        log(f"Skipped, {where}: {', '.join(unknown)}")


def report_commander_rules(
    commander_cards: list[scryfall.Card],
    commander: list[str],
    entries: list[classify.Entry],
    cards: dict[str, scryfall.Card],
    log: Tee,
) -> dict[str, Any]:
    """Reports the commander's deck-building rules and off-color cards.

    Returns:
        The rules, as deckbuilding.deck_rules reads them.
    """
    rules = deckbuilding.deck_rules(commander_cards)
    if not commander:
        log(
            'No commander found (use --commander "Name"); the sims assume a '
            f"{classify.TYPICAL_COMMANDER}-mana commander."
        )
    else:
        for line in rules["said"]:
            log(f"Deck-building rule from your commander: {line}.")
        if rules["unknown"]:
            # A new Rulebreaker-style card this code can't read yet: say so
            # and skip the checks it could change, rather than give wrong
            # warnings.
            log(
                "Note: your commander changes the deck-building rules in a "
                "way this tool doesn't read yet, so the color and deck-size "
                "checks are skipped: "
                + "; ".join(f'"{line}"' for line in rules["unknown"])
            )
        off_color = deckbuilding.outside_colors(
            entries, cards, commander, rules
        )
        if off_color:
            log(
                f"Warning: not in your commander's colors, so not legal in "
                f"this deck: {', '.join(off_color)}"
            )
    return rules


def report_duplicates(
    entries: list[classify.Entry],
    cards: dict[str, scryfall.Card],
    commander: list[str],
    parsed: deckfile.ParsedList,
    log: Tee,
) -> None:
    """Reports cards past the one-copy rule (or the count a card allows)."""
    for name, copies, allowed in deckbuilding.duplicates(
        entries, cards, commander, parsed
    ):
        rule = (
            "Commander decks allow one of each card (basic lands aside)."
            if allowed == 1
            else f"its text allows up to {allowed}."
        )
        log(f"Warning: {copies} copies of {name}; {rule}")


def report_lists(
    args: argparse.Namespace,
    cards: dict[str, scryfall.Card],
    commander_cards: list[scryfall.Card],
    entries: list[classify.Entry],
    companion: list[str],
    log: Tee,
) -> legality.Result | None:
    """Reports banned cards, Game Changers and the bracket.

    Returns:
        legality.check's result, or None without saved lists.
    """
    lists = legality.load_lists(
        offline=args.offline, refresh=args.refresh_lists, log=log
    )
    if not lists:
        log(
            "Note: no banned or Game Changer lists saved yet, and --offline: "
            "skipped."
        )
        return None
    in_deck = [card["name"] for card in commander_cards] + [
        entry["name"] for entry in entries
    ]
    legal = legality.check(
        in_deck, lists, [cards[name]["name"] for name in companion]
    )
    for line in legality.describe(legal, lists["fetched"]):
        log(line)
    return legal


def report_size(
    deck_profile: classify.Profile,
    commander: list[str],
    rules: dict[str, Any],
    parsed: deckfile.ParsedList,
    classify_only: bool,
    log: Tee,
) -> classify.Profile:
    """Reports a deck that isn't 99 cards and scales it for the sims.

    Returns:
        The profile the sims play: scaled to 99 cards if it needed to be.
    """
    cards = deck_profile["cards"]
    expected = deckfile.STANDARD_DECK_SIZE - max(1, len(commander))
    if not commander and cards == deckfile.STANDARD_DECK_SIZE:
        log(
            "Note: 100 cards and no commander set apart. If your commander is "
            "one of them, name it with --commander so it isn't shuffled into "
            "the library."
        )
    elif (
        cards != expected
        and not rules["unknown"]
        and not (rules["no_max_size"] and cards > expected)
    ):
        left_alone = (
            classify.fit_to(deck_profile) is deck_profile
            and cards >= classify.MIN_CARDS
        )
        log(
            f"Note: {cards} cards besides the commander (expected {expected})."
            + (" The sims always play a 99-card library." if left_alone else "")
        )
    if parsed.get("arena") and cards < expected - 1:
        log(
            "Note: this is an MTG Arena export, which leaves out cards that "
            "aren't on Arena (often the commander too). Export as text or "
            "MTGO for the whole deck."
        )
    if cards < classify.MIN_CARDS and not classify_only:
        log(
            f"Note: only {cards} cards, too few to play as a Commander deck "
            f"(the sims need at least {classify.MIN_CARDS}). The cards are "
            f"sorted below; the sims are skipped."
        )
    fitted = classify.fit_to(deck_profile)
    if fitted is deck_profile:
        return deck_profile
    direction = "down" if fitted["fitted_from"] > deckfile.SIM_LIBRARY else "up"
    log(
        f"Note: the sims play a 99-card library, so your "
        f"{fitted['fitted_from']} cards are scaled {direction} to 99 with "
        f"the same share of lands, ramp, draw and spells. Chances per draw "
        f"stay the same."
    )
    return fitted


def report_sorting(
    deck_profile: classify.Profile,
    entries: list[classify.Entry],
    no_commander_ability: bool,
    log: Tee,
) -> None:
    """Reports the deck as the sims see it, and the cards behind each kind."""
    log.section("How the sims count your deck")
    for line in _counts(deck_profile):
        log(line)
    if no_commander_ability:
        # Two commanders are still cast one at a time.
        partner = deck_profile["commander_ability"].get("partner")
        deck_profile["commander_ability"] = (
            {"partner": {"cost": partner["cost"]}} if partner else {}
        )
        log(
            "  Your commander does nothing once it's cast "
            "(--no-commander-ability)."
        )
    elif deck_profile.get("commander_ability_notes"):
        log(
            (
                "  Your commanders' abilities: "
                if classify.is_pair(deck_profile)
                else "  Your commander's own ability: "
            )
            + "; ".join(deck_profile["commander_ability_notes"])
            + "."
        )
        if deck_profile.get("commander_missed"):
            log(
                "  So a plan the sims suggest may be off: weigh it against how "
                "your games really go."
            )
    odd: dict[str, list[str]] = {}
    pricier: dict[str, list[str]] = {}
    for entry in entries:
        why = entry["not_modeled"]
        if why:
            where = pricier if notes.flatters(why) else odd
            where.setdefault(why, []).append(entry["name"])
    for heading, cards in (
        (
            "  The sims have no card for these, so your deck is a bit faster "
            "than they show:",
            odd,
        ),
        (
            "  These cost more than the sims charge, so your deck is a bit "
            "slower than they show:",
            pricier,
        ),
    ):
        if cards:
            log(heading)
        for why, names in cards.items():
            log(f"    {'; '.join(names)}: {why}")
    log()
    for kind, (label, _, _) in result_pages.KINDS.items():
        title = label
        if kind == "spell":
            continue
        group = [entry for entry in entries if entry["kind"] == kind]
        if kind == "land":
            title = "Lands that enter tapped or find another land"
            group = [
                entry for entry in group if entry["tapped"] or entry["fetch"]
            ]
        if group:
            count = sum(entry["qty"] for entry in group)
            log(
                f"  {title} ({count}): "
                + "; ".join(_listing(entry) for entry in group)
            )


def _counts(deck: classify.Profile) -> list[str]:
    """Returns the deck's makeup, a line for each part of it."""
    other = deck["cards"] - deck["lands"] - deck["ramp"] - deck["draw"]
    parts = [
        (
            "Lands",
            deck["lands"],
            f"{deck['tapped']} enter tapped, {deck['fetches']} find another "
            "land",
        ),
        ("Ramp", deck["ramp"], "mana rocks, mana creatures and land ramp"),
        ("Card draw", deck["draw"], "draw spells and draw engines"),
        (
            "Other spells",
            other,
            f"all nonland cards cost {deck['avg']:.2f} mana on average",
        ),
    ]
    names = " and ".join(deck.get("commander_names") or []) or "none found"
    cost = (
        f"mana values {classify.costs_text(deck)}, cast one at a time"
        if classify.is_pair(deck)
        else f"mana value {deck['commander']}"
        + ("" if deck.get("commander_known", True) else ", assumed")
    )
    return [
        f"  {part:<13}{count:>3}   {what}" for part, count, what in parts
    ] + [f"  {'Commander':<13}      {names} ({cost})"]


def _listing(entry: classify.Entry) -> str:
    """Returns one card as the report lists it: "Evolving Wilds (fetch)"."""
    text: str = entry["name"]
    text += f" x{entry['qty']}" if entry["qty"] > 1 else ""
    if entry["kind"] == "land" and entry["fetch"]:
        text += " (tapped, fetch)" if entry["tapped"] else " (fetch)"
    return text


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


def write_files(
    out_dir: str, deck_json: dict[str, Any], entries: list[classify.Entry]
) -> None:
    """Writes the raw numbers: data/classification.csv and data/deck.json."""
    data = os.path.join(out_dir, DATA)
    os.makedirs(data, exist_ok=True)
    # Before the data folder, these lay beside the report. An older check's
    # copies would now be out of date.
    for name in ("classification.csv", "deck.json", "sims.csv"):
        if os.path.isfile(os.path.join(out_dir, name)):
            os.remove(os.path.join(out_dir, name))
    # A check without the sims must not leave the last one's numbers.
    for path in (
        os.path.join(data, "sims.csv"),
        os.path.join(out_dir, result_pages.SIMS),
    ):
        if os.path.isfile(path):
            os.remove(path)
    with open(
        os.path.join(data, "classification.csv"),
        "w",
        newline="",
        encoding="utf-8",
    ) as csv_file:
        writer = csv.DictWriter(
            csv_file, fieldnames=CLASSIFICATION_FIELDS, extrasaction="ignore"
        )
        writer.writeheader()
        writer.writerows(entries)
    write_text(
        os.path.join(data, "deck.json"),
        json.dumps(deck_json, indent=1, ensure_ascii=False),
    )


def write_text(path: str, text: str) -> None:
    """Writes one of the results folder's files."""
    with open(path, "w", encoding="utf-8") as text_file:
        text_file.write(text)


@dataclasses.dataclass
class Deck:
    """One deck to check, and where its results go.

    Attributes:
        source: A file path, a link, or staging.PASTE for a pasted list.
        out_dir: The folder its results are written to.
        listing: The list's text when it came from a paste or a link, saved
            as decklist.txt with the results; "" for a file.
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
        if self.source == staging.PASTE:
            return "pasted list"
        if decklinks.is_link(self.source):
            return self.source
        return os.path.abspath(self.source)


def write_decklists(deck: Deck, listing: decklist.Decklist) -> None:
    """Writes the deck by card type, and a paste or link as it came.

    The list as it came also keeps what the tidy one leaves out: which
    printing each card is, and its sideboard.
    """
    if deck.listing:
        write_text(
            os.path.join(deck.out_dir, DATA, "decklist-as-given.txt"),
            deck.listing,
        )
    path = os.path.join(deck.out_dir, result_pages.LIST_FILE)
    # With --out, the results can go in the folder the list itself is in.
    if (
        os.path.isfile(path)
        and os.path.isfile(deck.source)
        and os.path.samefile(path, deck.source)
    ):
        return
    write_text(path, decklist.as_text(listing))


def remind_enter() -> None:
    """Says to press Enter when a paste has come and nothing since."""
    print("Press Enter to check the deck.", file=sys.stderr, flush=True)


def ask_for_paste() -> str:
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
        staging.until_enter(sys.stdin, hint=remind_enter)
        if sys.stdin.isatty()
        else sys.stdin
    )
    text = staging.read_paste(lines)
    if not text:
        raise SystemExit("Nothing was pasted, so there's no deck to check.")
    return text


def nothing_to_check(folder: str, menu: bool = False) -> str:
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


def plan_decks(args: argparse.Namespace) -> list[Deck]:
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
    if args.paste and staging.PASTE not in sources:
        sources.append(staging.PASTE)
    from_staging = not sources
    if from_staging:
        sources = staging.staged(args.decks)
        if not sources:
            if args.menu or not sys.stdin.isatty():
                raise SystemExit(nothing_to_check(args.decks, args.menu))
            print(nothing_to_check(args.decks) + "\n")
            sources = [staging.PASTE]
        else:
            print(
                f"Checking {len(sources)} deck"
                f"{'s' if len(sources) > 1 else ''} from {args.decks}\n"
            )
    check_options(args, len(sources))
    pasted = ask_for_paste() if staging.PASTE in sources else ""
    names = staging.folder_names(sources)
    decks = []
    for source, name in zip(sources, names, strict=True):
        if args.out and len(sources) == 1:
            out_dir = args.out
        elif args.out:
            out_dir = os.path.join(args.out, name)
        elif (
            from_staging or source == staging.PASTE or decklinks.is_link(source)
        ):
            out_dir = os.path.join(staging.RESULTS, name)
        else:
            # A file you name: its results go next to it.
            out_dir = os.path.join(
                os.path.dirname(os.path.abspath(source)), name
            )
        decks.append(
            Deck(
                source,
                out_dir,
                pasted if source == staging.PASTE else "",
                untitled=(source == staging.PASTE or decklinks.is_link(source))
                and not (args.out and len(sources) == 1),
            )
        )
    return decks


def check_options(args: argparse.Namespace, deck_count: int) -> None:
    """Stops before any deck is checked if an option can't be used.

    Raises:
        SystemExit: --commander or --as with several decks (they name one
            deck's cards), or an overrides file that isn't there.
    """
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


def read_decklist(deck: Deck, menu: bool = False) -> deckfile.ParsedList:
    """Reads a deck's list from its file, link or paste.

    A link's list is kept in deck.listing, to be saved as decklist.txt with
    the results, so it can be edited and run again as a file.

    Args:
        deck: The deck to read.
        menu: Run from the check-decks menu: name its choices, not commands.

    Returns:
        The list as read.

    Raises:
        SystemExit: The file or link can't be read; the message says what to
            do.
    """
    if deck.source == staging.PASTE or decklinks.is_link(deck.source):
        name = ""
        if deck.source != staging.PASTE:
            try:
                deck.listing, name = decklinks.fetch(deck.source)
            except ValueError as error:
                raise SystemExit(str(error)) from error
        parsed = deckfile.one_copy_each(deckfile.parse(deck.listing))
        if name:
            parsed["name"] = name
        if deck.source != staging.PASTE:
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
    title = parsed.get("name") or " and ".join(
        (cards[name]["name"] if name in cards else name).split(" // ")[0]
        for name in commander
    )
    folder, name = os.path.split(deck.out_dir)
    deck.out_dir = os.path.join(folder, staging.titled(name, title))
    deck.untitled = False


def main() -> None:
    """Checks every deck asked for, one after another."""
    console.utf8_output()
    args = parse_args()
    if args.explain:
        explain_cards(args.explain, args.offline)
        return
    decks = plan_decks(args)
    problems: list[str] = []
    for number, deck in enumerate(decks, start=1):
        if len(decks) > 1:
            print(f"=== Deck {number} of {len(decks)}: {deck.label} ===")
        try:
            check_deck(deck, args)
        except (SystemExit, Exception) as error:
            # One deck that can't be read, or that trips a bug, shouldn't
            # stop the others. A single deck shows the full error.
            if len(decks) == 1:
                raise
            reason = skip_reason(error)
            print(f"Skipped: {reason}\n")
            problems.append(f"{deck.label}: {reason}")
    if len(decks) > 1:
        print(
            f"Checked {len(decks) - len(problems)} of {len(decks)} decks."
            + "".join(f"\n  Skipped {problem}" for problem in problems)
        )
    if problems:
        sys.exit(1)


def explain_cards(names: list[str], offline: bool) -> None:
    """Prints how the sorter reads each named card (--explain).

    Args:
        names: Card names, as a decklist would spell them.
        offline: Use cached cards only.

    Raises:
        SystemExit: No card was found.
    """
    found = scryfall.lookup(names, offline=offline)
    for number, name in enumerate(names):
        if name not in found:
            continue
        if number:
            print()
        for line in explain.card_lines(found[name]):
            print(line)
    if not found:
        raise SystemExit("No card found to explain: check the spelling.")


def skip_reason(error: BaseException) -> str:
    """Says why a deck was skipped, in one line.

    Args:
        error: A SystemExit (its message is written for the user) or any
            other error (named, since it's likely a bug worth reporting).

    Returns:
        The reason.
    """
    if isinstance(error, SystemExit):
        return str(error)
    return (
        f"{type(error).__name__}: {error} (check this deck on its own to see "
        f"the full error)"
    )


def as_overrides(lines: list[str], names: list[str]) -> dict[str, str]:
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
        name, equals, spec = (part.strip() for part in line.rpartition("="))
        if not equals or not name:
            raise SystemExit(f"--as needs Name=kind, got '{line}'")
        if name.lower() not in in_deck:
            raise SystemExit(f"--as names '{name}', which isn't in the deck")
        kind = (spec.lower().split() or [""])[0]
        if kind not in cardsort.KINDS:
            raise SystemExit(
                f"--as {line}: the kind must be one of "
                f"{', '.join(cardsort.KINDS)}"
            )
        overrides[name.lower()] = spec
    return overrides


def open_report(path: str) -> None:
    """Opens a report in the browser; says where it is if that fails."""
    if not webbrowser.open(pathlib.Path(path).resolve().as_uri()):
        print(f"Open {path} in your browser to see the report.")


def check_deck(deck: Deck, args: argparse.Namespace) -> None:
    """Reads one deck, reports on it, runs the sims and writes the files."""
    log = Tee()
    parsed = read_decklist(deck, args.menu)
    if parsed.get("copies"):
        log(
            f"Note: every card in this list is there {parsed['copies']} times "
            f"(the whole deck {parsed['copies']} times over), so it's read as "
            f"one copy of each."
        )
    names = deckfile.all_names(parsed) + list(args.commander or [])
    cards, _ = look_up_cards(names, args.offline, log)
    commander = commanders.find_commander(parsed, cards, args.commander)
    if parsed.get("commander_from"):
        log(
            f"Commander: {commander[0]}, taken from the "
            f"{parsed['commander_from']} line (it's out of A-Z order and every "
            f"card fits its colors). If that's wrong, use --commander."
        )
    name_folder(deck, parsed, commander, cards)
    overrides = cardsort.read_overrides(args.overrides)
    overrides.update(as_overrides(args.as_, names))
    entries, deck_profile = classify.build(parsed, cards, commander, overrides)

    log(f"Deck: {deck.label}")
    log.section("Rules and bracket")
    rules, legal = report_legality(
        args, names, cards, commander, entries, parsed, log
    )
    too_few = deck_profile["cards"] < classify.MIN_CARDS
    deck_profile = report_size(
        deck_profile, commander, rules, parsed, args.classify_only, log
    )
    report_sorting(deck_profile, entries, args.no_commander_ability, log)
    listing = decklist.build(
        parsed,
        cards,
        commander,
        commanders.find_companion(parsed, cards, commander),
        entries,
    )
    write_files(
        deck.out_dir,
        {
            "decklist": deck.label,
            "url": listing.url,
            "commander": commander,
            "profile": deck_profile,
            "legality": legal,
            "cards": [
                dict(entry, card=cards.get(entry["listed_as"]))
                for entry in entries
            ],
            "commander_cards": [
                cards[name] for name in commander if name in cards
            ],
        },
        entries,
    )
    write_decklists(deck, listing)
    rows = None
    if not args.classify_only and not too_few:
        rows = run_and_save_sims(deck_profile, args, deck.out_dir, log)
    write_reports(deck, log.lines, rows, entries, deck_profile, legal, listing)
    print(f"\nWrote {deck.out_dir}{os.sep}\n")
    if args.open:
        open_report(os.path.join(deck.out_dir, "report.html"))


def run_and_save_sims(
    deck_profile: classify.Profile,
    args: argparse.Namespace,
    out_dir: str,
    log: Tee,
) -> list[sim_rows.Row]:
    """Runs the deck through the sims and writes sims.csv.

    Returns:
        One row per sim (see run_sims.run_all).
    """
    log.section("What each sim found")
    log(
        f"{args.games:,} games per sim"
        + (" at most, stopping once sure" if args.until_sure else "")
        + (f", in {args.batches} batches" if args.batches > 1 else "")
        + ".\n"
    )
    rows = run_sims.run_all(
        deck_profile,
        args.games,
        args.sims,
        log=log,
        batches=args.batches,
        workers=args.workers,
        until_sure=args.until_sure,
        progress=show_progress if sys.stderr.isatty() else None,
    )
    clear_progress()
    with open(
        os.path.join(out_dir, DATA, "sims.csv"),
        "w",
        newline="",
        encoding="utf-8",
    ) as csv_file:
        # The chart data ("details") goes only to report.html.
        writer = csv.DictWriter(
            csv_file, fieldnames=sim_rows.CSV_FIELDS, extrasaction="ignore"
        )
        writer.writeheader()
        writer.writerows(rows)
    return rows


def write_reports(
    deck: Deck,
    lines: list[str],
    rows: list[sim_rows.Row] | None,
    entries: list[classify.Entry],
    deck_profile: classify.Profile,
    legal: legality.Result | None,
    listing: decklist.Decklist,
) -> None:
    """Writes the pages and report.txt into the deck's results folder."""
    name = os.path.basename(deck.out_dir)
    title = (
        listing.name
        or " and ".join(deck_profile.get("commander_names", []))
        or name
    )
    heading = f"DECK CHECK: {title}"
    pages = {
        result_pages.TEXT_FILE: "\n".join(
            [heading, "=" * len(heading), "", *lines, ""]
        ),
        result_pages.DECKLIST: result_pages.decklist_page(
            title, listing, sims=rows is not None
        ),
        result_pages.REPORT: html_report.build(
            name, deck.label, rows, entries, deck_profile, legal, listing.url
        ),
    }
    if rows is not None:
        pages[result_pages.SIMS] = result_pages.sims_page(
            title, rows, listing.url
        )
    for file_name, text in pages.items():
        write_text(os.path.join(deck.out_dir, file_name), text)


if __name__ == "__main__":
    main()
