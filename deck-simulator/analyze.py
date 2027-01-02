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
    python3 analyze.py --redraw results/mydeck__2026_12_21_2204
                                    # draw its pages again

It also flags banned cards and lists your Game Changers, with the lowest
Commander bracket they allow. Those two lists come from Scryfall and are
re-fetched daily, so bans, unbans and Game Changer changes show up on their
own.

Each check gets a folder of results, named after the deck and the time:
mydeck__<date>_<time>. Decks from the decks/ folder, links and pasted lists
go in results/, and a file you name goes next to the file. The deck's name
is the file's, or the one a link or paste gives, or its commander's if the
list doesn't say. Folder names use only letters, digits and underscores.
With --out, one deck's results go in that folder, several decks' in folders
inside it. Each folder holds:
    report.html         start here: the report, with links to the rest
    decklist.html       the deck by card type, and how the sims count each card
    sims.html           every sim's question, answer and numbers
    decklist.txt        the deck by card type, as text
    report.txt          what's printed on screen
    data/               the raw numbers, for spreadsheets (classification.csv,
                        sims.csv) and programs (deck.json, sims.json), a
                        pasted or linked list as it came, and errors.txt if a
                        sim failed

The first three answers play your whole deck: next to a benchmark deck (36
lands, 8 ramp, 10 draw, with your commander), with more or fewer lands,
and with the one-card swap (a land, a rock, a draw spell...) that helps it
most. The rest ask each video's question with your deck's numbers.

The sorting is done by text rules, so check decklist.html. To fix a
card, put a line like "Smothering Tithe = rock" in a text file and pass it
with --overrides, or give it as --as "Smothering Tithe=rock" (see
modules/cardsort.py for the kinds).

Only the first run of a new deck needs internet; later ones use it to catch
reworded cards and new bans if it's there. Python standard library only.
"""

import os
import sys

from modules import (
    browser,
    cardsort,
    cardtext,
    classify,
    commanders,
    console,
    deck_results,
    deckbuilding,
    deckfile,
    decklist,
    explain,
    legality,
    options,
    result_pages,
    results,
    rule_check,
    run_sims,
    scryfall,
    sim_rows,
    staging,
    text_report,
    wording,
)

# What to say when what was given has no cards in it.
NOT_A_LIST = 'Is it a decklist (one card per line, like "1 Sol Ring")?'


def main() -> None:
    """Does what the command line asks; Ctrl+C stops it without an error."""
    console.utf8_output()
    try:
        run()
    except KeyboardInterrupt:
        console.clear_progress()
        sys.exit("Stopped. A deck that was being checked has no report.")
    except OSError as error:
        if not error.filename:
            raise
        sys.exit(file_problem(error))


def run() -> None:
    """Checks every deck asked for, one after another."""
    args = options.read(__doc__)
    if args.explain:
        explain_cards(args.explain, args.offline)
        return
    if args.redraw:
        redraw(args.redraw, args.open)
        return
    decks = staging.decks_to_check(args)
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


def file_problem(error: OSError) -> str:
    """Says which file or folder can't be used, and what to try."""
    return (
        f"Couldn't use {error.filename}: {error.strerror}. If it's open in "
        "another program, such as Excel, close it and try again. If you can't "
        "save there, give another folder with --out."
    )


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
    if isinstance(error, OSError) and error.filename:
        return file_problem(error)
    return (
        f"{type(error).__name__}: {error} (check this deck on its own to see "
        f"the full error)"
    )


def check_deck(deck: staging.Deck, args: options.Options) -> None:
    """Reads one deck, reports on it, runs the sims and writes the files."""
    log = text_report.Tee()
    found, cards = sort_deck(deck, args, log)
    staging.make_folder(deck, found.listing.name, found.commander, cards)
    results.save_deck(
        deck.out_dir,
        found,
        cards,
        deck.listing,
        options=sys.argv[1:],
        list_file=deck.source if deck.is_file else "",
    )
    if not args.classify_only and found.profile["cards"] >= classify.MIN_CARDS:
        found.rows = play_sims(found.profile, args, log)
        results.save_sims(deck.out_dir, found.rows)
    results.write_pages(deck.out_dir, found)
    results.save_text(deck.out_dir, found, log.lines)
    if found.checked.illegal:
        print(
            "\nThis deck isn't legal in Commander: the top of the report says "
            "why, and how to fix it."
        )
    failed = [row["folder"] for row in found.rows or [] if row.get("error")]
    if failed:
        print(
            f"\nCouldn't run on this deck: {', '.join(failed)}. The full error "
            f"is in {os.path.join(deck.out_dir, results.DATA, results.ERRORS)}"
        )
    print(f"\nWrote {deck.out_dir}{os.sep}\n")
    if args.open:
        open_report(os.path.join(deck.out_dir, result_pages.REPORT))


def sort_deck(
    deck: staging.Deck, args: options.Options, log: text_report.Tee
) -> tuple[deck_results.DeckResults, dict[str, scryfall.Card]]:
    """Reads a deck, checks it against the rules and sorts its cards.

    Returns:
        (what the check has found so far, {name as listed: card}).
    """
    parsed = staging.read_decklist(deck, args.menu)
    if parsed.get("copies"):
        log(
            f"Note: every card in this list is there {parsed['copies']} times "
            f"(the whole deck {parsed['copies']} times over), so it's read as "
            f"one copy of each."
        )
    names = deckfile.all_names(parsed) + list(args.commander or [])
    cards = look_up_cards(names, args.offline, log)
    parsed, aside = deckbuilding.set_aside(parsed, cards)
    if aside:
        log(
            "Note: Attractions, stickers and the like have a pile of their "
            "own, so these aren't counted in your deck: "
            f"{wording.join_names(aside)}."
        )
    commander = commanders.find_commander(parsed, cards, args.commander)
    if parsed.get("commander_from"):
        log(
            f"Commander: {commander[0]}, taken from the "
            f"{parsed['commander_from']} line (it's out of A-Z order and every "
            f"card fits its colors). If that's wrong, use --commander."
        )
    fixes = cardsort.read_overrides(args.overrides)
    fixes.update(options.card_fixes(args.as_, names))
    entries, listed = classify.build(parsed, cards, commander, fixes)
    companion = commanders.find_companion(parsed, cards, commander)

    log(f"Deck: {deck.shared_label}")
    log.section("Rules and bracket")
    checked, legal = check_rules(
        parsed, cards, commander, companion, entries, args, log
    )
    played = classify.fit_to(listed)
    text_report.log_size(
        listed, played, checked.extra != 0, not args.classify_only, log
    )
    if args.no_commander_ability:
        classify.turn_off_ability(played)
    text_report.log_sorting(played, entries, args.no_commander_ability, log)
    found = deck_results.DeckResults(
        source=deck.shared_label,
        short_name=deck.short_name,
        commander=commander,
        listing=decklist.build(parsed, cards, commander, companion, entries),
        entries=entries,
        profile=played,
        checked=checked,
        legal=legal,
    )
    return found, cards


def fetch_cards(
    names: list[str], offline: bool, log: scryfall.Log
) -> dict[str, scryfall.Card]:
    """Looks up cards (scryfall.lookup), stopping with a message if it can't.

    Raises:
        SystemExit: Scryfall can't be reached, or the names aren't cards.
    """
    try:
        return scryfall.lookup(names, offline=offline, log=log)
    except scryfall.UnreachableError as error:
        raise SystemExit(
            f"{error}\nCheck your internet connection and run it again. "
            f"(--offline runs with the cached cards only, skipping the rest.)"
        ) from None
    except scryfall.NotCardsError as error:
        raise SystemExit(f"{error} {NOT_A_LIST}") from None


def look_up_cards(
    names: list[str], offline: bool, log: text_report.Tee
) -> dict[str, scryfall.Card]:
    """Fetches the deck's cards, stopping with a message if it can't.

    Args:
        names: Every card name in the list.
        offline: Use the card cache only.
        log: The report.

    Returns:
        {name as listed: card}, without the names that weren't found.

    Raises:
        SystemExit: Scryfall can't be reached, too many cards are missing
            from the cache, or no card was found at all.
    """
    cards = fetch_cards(names, offline, log)
    unknown = {name for name in names if name not in cards}
    if offline and unknown and len(unknown) * 2 > len(set(names)):
        raise SystemExit(
            f"{len(unknown)} of {len(set(names))} cards aren't in the card "
            f"cache yet, too many to check the deck without them. Run once "
            f"without --offline to fetch them from Scryfall."
        )
    if not set(names) - unknown:
        raise SystemExit(
            f"None of the cards in this list were found on Scryfall. "
            f"{NOT_A_LIST}"
        )
    return cards


def check_rules(
    parsed: deckfile.ParsedList,
    cards: dict[str, scryfall.Card],
    commander: list[str],
    companion: list[str],
    entries: list[classify.Entry],
    args: options.Options,
    log: text_report.Tee,
) -> tuple[rule_check.RuleCheck, legality.Result | None]:
    """Checks a deck against Commander's rules and lists, and reports it.

    Returns:
        (the rules it breaks, legality.check's result or None without lists).
    """
    commander_cards = cardtext.known(commander, cards)
    rules = deckbuilding.deck_rules(commander_cards)
    lists = legality.load_lists(
        offline=args.offline, refresh=args.refresh_lists, log=log
    )
    legal = None
    if lists:
        legal = legality.check(
            [card["name"] for card in commander_cards]
            + [entry["name"] for entry in entries],
            lists,
            [cards[name]["name"] for name in companion],
            {
                card["name"]: cardtext.shown_name(card["name"], name)
                for name, card in cards.items()
            },
        )
    checked = rule_check.check(
        parsed,
        cards,
        commander,
        entries,
        rules,
        legal,
        args.offline,
        legality.fetched_day(lists["fetched"]) if lists else None,
    )
    text_report.log_rules(
        checked,
        rules["said"],
        companion,
        legal,
        lists["fetched"] if lists else "",
        log,
    )
    return checked, legal


def play_sims(
    deck_profile: classify.Profile,
    args: options.Options,
    log: text_report.Tee,
) -> list[sim_rows.Row]:
    """Runs the deck through the sims, then reports every answer.

    Returns:
        One row per sim (see run_sims.run_all).
    """
    log.section("What each sim found")
    how = ""
    if args.until_sure:
        # It picks its own batches, whatever --batches says.
        how = " at most, stopping once sure"
    elif args.batches > 1:
        how = f", in {args.batches} batches"
    log(f"{args.games:,} games per sim{how}.\n")
    if note := run_sims.mix_note(deck_profile):
        log(note)
    rows = run_sims.run_all(
        deck_profile,
        args.games,
        args.sims,
        batches=args.batches,
        workers=args.workers,
        until_sure=args.until_sure,
        progress=console.show_progress if sys.stderr.isatty() else None,
    )
    console.clear_progress()
    text_report.log_answers(rows, log)
    return rows


def open_report(path: str) -> None:
    """Opens a report in the browser; says where it is if that fails."""
    if not browser.open_page(path):
        print(f"Open {path} in your browser to see the report.")


def explain_cards(names: list[str], offline: bool) -> None:
    """Prints how the sorter reads each named card (--explain).

    Args:
        names: Card names, as a decklist would spell them.
        offline: Use cached cards only.

    Raises:
        SystemExit: No card was found.
    """
    found = fetch_cards(names, offline, print)
    for number, name in enumerate(names):
        if name not in found:
            continue
        if number:
            print()
        for line in explain.card_lines(found[name]):
            print(line)
    if not found:
        raise SystemExit("No card found to explain: check the spelling.")


def redraw(folders: list[str], show: bool) -> None:
    """Draws the pages of checks already made, from their saved numbers.

    Args:
        folders: The decks' results folders.
        show: Open each report in the browser.

    Raises:
        SystemExit: A folder has no results to read; the others are drawn.
    """
    problems = []
    for folder in folders:
        try:
            pages = results.write_pages(folder, results.load(folder))
        except results.LoadError as error:
            problems.append(str(error))
            continue
        print(f"Drew {', '.join(pages)} again in {folder}")
        if show:
            open_report(os.path.join(folder, result_pages.REPORT))
    if problems:
        raise SystemExit("\n".join(problems))


if __name__ == "__main__":
    main()
