#!/usr/bin/env python3
"""Checks any Commander deck with every sim in this project.

Give it a decklist as text (a Moxfield, Archidekt, Arena or MTGO export),
or the link to a public Archidekt deck. It looks up every card on Scryfall
(once: after that the cards are cached), sorts them into lands, ramp, draw
and other spells, and runs the list through every folder's sim, each asking
the question from its video.

    python3 analyze.py mydeck.txt
    commander-sim mydeck.txt        # the same, from any folder, once
                                    # installed: python -m pip install -e .
    python3 analyze.py https://archidekt.com/decks/123456   # from a link
    python3 analyze.py mydeck.txt --games 3000              # quick look
    python3 analyze.py mydeck.txt --until-sure              # stop once sure
    python3 analyze.py mydeck.txt --sims ramp tapped curve  # just these
    python3 analyze.py mydeck.txt --commander "Atraxa, Praetors' Voice"
    python3 analyze.py mydeck.txt --overrides fixes.txt     # fix the sorting
    python3 analyze.py mydeck.txt --classify-only           # sorting only
    python3 analyze.py mydeck.txt --refresh-lists           # re-fetch bans

It also flags banned cards and lists your Game Changers, with the lowest
Commander bracket they allow. Those two lists come from Scryfall and are
re-fetched daily, so bans, unbans and Game Changer changes show up on their
own.

Writes a folder next to your list (mydeck/; for a link, archidekt_<number>/
in the folder you run it from) with:
    decklist.txt        the list read from the link (links only)
    deck.json           every card's Scryfall data, its kind, the deck's counts
    classification.csv  each card's kind and the rule that picked it
    sims.csv            each sim's question and answer
    report.txt          what's printed on screen
    report.html         the same report as a page to open in a browser

The sorting is done by text rules, so check classification.csv. To fix a
card, put a line like "Smothering Tithe = rock" in a text file and pass it
with --overrides (see tools/classify.py for the kinds).

Only the first run of a new deck needs internet. Python standard library
only.
"""

import argparse
import csv
import json
import os
import sys
from typing import Any

from tools import (
    classify,
    deckfile,
    decklinks,
    html_report,
    legality,
    run_sims,
    scryfall,
)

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
        """Prints a line and keeps it, clearing any progress line first."""
        if sys.stderr.isatty():
            sys.stderr.write("\r" + " " * 60 + "\r")
        print(line, flush=True)
        self.lines.append(line)


def parse_args() -> argparse.Namespace:
    """Reads the command line."""
    parser = argparse.ArgumentParser(
        description=__doc__,
        formatter_class=argparse.RawDescriptionHelpFormatter,
    )
    parser.add_argument(
        "decklist", help="a decklist file, or a public Archidekt deck's link"
    )
    parser.add_argument(
        "--commander",
        action="append",
        help="your commander's exact name (twice for partners)",
    )
    parser.add_argument("--overrides", help="file of 'Card Name = kind' lines")
    parser.add_argument(
        "--sims",
        nargs="+",
        choices=run_sims.SIMS,
        help="run only these (default: all)",
    )
    parser.add_argument(
        "--games",
        type=int,
        default=20000,
        help="games per sim (the most, with --until-sure)",
    )
    parser.add_argument(
        "--batches",
        type=int,
        default=10,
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
        help="processes to play in (default: one per core)",
    )
    parser.add_argument(
        "--out",
        help="output folder (default: next to the list, named after it)",
    )
    parser.add_argument(
        "--classify-only",
        action="store_true",
        help="sort the cards, run no sims",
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
) -> tuple[dict[str, Any], dict[str, Any] | None]:
    """Reports every way the deck breaks the rules.

    The commander and companion, previewed and never-legal cards, colors,
    duplicates, and the banned and Game Changer lists.

    Returns:
        (the commander's deck-building rules, legality.check's result or
        None without lists).
    """
    commander_cards = [cards[name] for name in commander if name in cards]
    problem = classify.commander_problem(commander_cards)
    companion = classify.find_companion(parsed, cards, commander)
    if problem:
        log(f"Warning: {problem}.")
    for name, release in classify.unreleased(names, cards):
        log(
            f"Note: {name} isn't out until {release}, so it isn't legal yet "
            f"(Scryfall lists previewed cards as not legal until their set "
            f"comes out)."
        )
    never_legal = classify.not_legal(names, cards)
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
            if args.offline
            else "not found on Scryfall"
        )
        log(f"Skipped, {where}: {', '.join(unknown)}")
    rules = classify.deck_rules(commander_cards)
    if not commander:
        log(
            'No commander found (use --commander "Name"); the sims assume a '
            "4-mana commander."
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
        off_color = classify.outside_colors(entries, cards, commander, rules)
        if off_color:
            log(
                f"Warning: not in your commander's colors, so not legal in "
                f"this deck: {', '.join(off_color)}"
            )
    for name, copies, allowed in classify.duplicates(
        entries, cards, commander, parsed
    ):
        rule = (
            "Commander decks allow one of each card (basic lands aside)."
            if allowed == 1
            else f"its text allows up to {allowed}."
        )
        log(f"Warning: {copies} copies of {name}; {rule}")
    lists = legality.load_lists(
        offline=args.offline, refresh=args.refresh_lists, log=log
    )
    if not lists:
        log(
            "Note: no banned or Game Changer lists saved yet, and --offline: "
            "skipped."
        )
        return rules, None
    in_deck = [card["name"] for card in commander_cards] + [
        entry["name"] for entry in entries
    ]
    legal = legality.check(
        in_deck, lists, [cards[name]["name"] for name in companion]
    )
    for line in legality.describe(legal, lists["fetched"]):
        log(line)
    return rules, legal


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
    expected = 100 - max(1, len(commander))
    if not commander and cards == 100:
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
            classify.fit_to(deck_profile, 99) is deck_profile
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
    fitted = classify.fit_to(deck_profile, 99)
    if fitted is deck_profile:
        return deck_profile
    direction = "down" if fitted["fitted_from"] > 99 else "up"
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
    log(f"As the sims see it: {run_sims.describe(deck_profile)}")
    if no_commander_ability:
        deck_profile["commander_ability"] = {}
        log(
            "  Your commander does nothing once it's cast "
            "(--no-commander-ability)."
        )
    elif deck_profile.get("commander_ability_notes"):
        log(
            "  Your commander's own ability: "
            + "; ".join(deck_profile["commander_ability_notes"])
            + "."
        )
    odd_mana: dict[str, list[str]] = {}
    for entry in entries:
        if entry["not_modeled"]:
            odd_mana.setdefault(entry["not_modeled"], []).append(entry["name"])
    if odd_mana:
        log(
            "  The sims have no card for these, so your deck is a bit faster "
            "than they show:"
        )
        for why, names in odd_mana.items():
            log(f"    {', '.join(names)}: {why}")
    for kind in classify.KINDS:
        if kind == "spell":
            continue
        group = [entry for entry in entries if entry["kind"] == kind]
        if kind == "land":
            group = [
                entry for entry in group if entry["tapped"] or entry["fetch"]
            ]
        if not group:
            continue
        label = {"land": "Lands that enter tapped or fetch"}.get(
            kind, kind.capitalize()
        )
        log(f"  {label}: " + ", ".join(_listing(entry) for entry in group))
    log()


def _listing(entry: classify.Entry) -> str:
    """Returns one card as the report lists it: "Evolving Wilds (fetch)"."""
    text: str = entry["name"]
    text += f" x{entry['qty']}" if entry["qty"] > 1 else ""
    if entry["kind"] == "land" and entry["fetch"]:
        text += " (tapped, fetch)" if entry["tapped"] else " (fetch)"
    return text


def show_progress(played: int, total: int) -> None:
    """Rewrites one line on the terminal: how many batches have been played.

    Only on a terminal (not in report.txt or a redirected run).
    """
    sys.stderr.write(f"\rPlaying sims: {played} of {total} batches ")
    sys.stderr.flush()


def write_files(
    out_dir: str, deck_json: dict[str, Any], entries: list[classify.Entry]
) -> None:
    """Writes classification.csv and deck.json."""
    with open(
        os.path.join(out_dir, "classification.csv"),
        "w",
        newline="",
        encoding="utf-8",
    ) as csv_file:
        writer = csv.DictWriter(
            csv_file, fieldnames=CLASSIFICATION_FIELDS, extrasaction="ignore"
        )
        writer.writeheader()
        writer.writerows(entries)
    with open(
        os.path.join(out_dir, "deck.json"), "w", encoding="utf-8"
    ) as json_file:
        json.dump(deck_json, json_file, indent=1, ensure_ascii=False)


def read_decklist(
    source: str, out: str | None
) -> tuple[deckfile.ParsedList, str]:
    """Reads the decklist from a file or a link and picks the output folder.

    A link's list is saved as decklist.txt in the output folder, so it can
    be edited and run again as a file.

    Args:
        source: The decklist argument: a file name or a link.
        out: The --out folder, if given.

    Returns:
        (the list as read, the output folder, which now exists).

    Raises:
        SystemExit: The link can't be read; the message says what to do.
    """
    if decklinks.is_link(source):
        try:
            listing, name = decklinks.fetch(source)
        except ValueError as error:
            raise SystemExit(str(error)) from error
        out_dir = out or os.path.abspath(name)
        os.makedirs(out_dir, exist_ok=True)
        with open(
            os.path.join(out_dir, "decklist.txt"), "w", encoding="utf-8"
        ) as list_file:
            list_file.write(listing)
        return deckfile.one_copy_each(deckfile.parse(listing)), out_dir
    stem = os.path.splitext(os.path.basename(source))[0]
    out_dir = out or os.path.join(
        os.path.dirname(os.path.abspath(source)), stem
    )
    parsed = deckfile.read(source)
    os.makedirs(out_dir, exist_ok=True)
    return parsed, out_dir


def main() -> None:
    """Reads the list, reports on it, runs the sims and writes the files."""
    args = parse_args()
    log = Tee()
    parsed, out_dir = read_decklist(args.decklist, args.out)
    if parsed.get("copies"):
        log(
            f"Note: every card in this list is there {parsed['copies']} times "
            f"(the whole deck {parsed['copies']} times over), so it's read as "
            f"one copy of each."
        )
    names = deckfile.all_names(parsed) + list(args.commander or [])
    cards, _ = look_up_cards(names, args.offline, log)
    commander = classify.find_commander(parsed, cards, args.commander)
    if parsed.get("commander_from"):
        log(
            f"Commander: {commander[0]}, taken from the "
            f"{parsed['commander_from']} line (it's out of A-Z order and every "
            f"card fits its colors). If that's wrong, use --commander."
        )
    entries, deck_profile = classify.build(
        parsed, cards, commander, classify.read_overrides(args.overrides)
    )

    log(f"Deck: {args.decklist}")
    rules, legal = report_legality(
        args, names, cards, commander, entries, parsed, log
    )
    too_few = deck_profile["cards"] < classify.MIN_CARDS
    deck_profile = report_size(
        deck_profile, commander, rules, parsed, args.classify_only, log
    )
    report_sorting(deck_profile, entries, args.no_commander_ability, log)
    write_files(
        out_dir,
        {
            "decklist": args.decklist
            if decklinks.is_link(args.decklist)
            else os.path.abspath(args.decklist),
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
    rows = None
    if not args.classify_only and not too_few:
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
        if sys.stderr.isatty():
            sys.stderr.write("\r" + " " * 60 + "\r")
        with open(
            os.path.join(out_dir, "sims.csv"), "w", newline="", encoding="utf-8"
        ) as csv_file:
            writer = csv.DictWriter(csv_file, fieldnames=list(rows[0]))
            writer.writeheader()
            writer.writerows(rows)
    with open(
        os.path.join(out_dir, "report.txt"), "w", encoding="utf-8"
    ) as report_file:
        report_file.write("\n".join(log.lines) + "\n")
    with open(
        os.path.join(out_dir, "report.html"), "w", encoding="utf-8"
    ) as page_file:
        page_file.write(
            html_report.build(
                os.path.basename(out_dir),
                args.decklist,
                log.lines,
                rows,
                entries,
            )
        )
    print(f"\nWrote {out_dir}{os.sep}")


if __name__ == "__main__":
    main()
