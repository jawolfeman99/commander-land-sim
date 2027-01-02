#!/usr/bin/env python3
"""Checks that the simulator still works as it did.

Run it after any change to the simulator:

    python tests/check.py                 # every check
    python tests/check.py report charts   # only these
    python tests/check.py --list          # what each one checks
    python tests/check.py --update        # accept the new results
    python tests/check.py --save-cards    # refresh cards.json

Needs no internet: tests/cards.json holds the Scryfall data of every
card in decks/ (just the fields the sorter reads). Each test deck was sent in
to catch a bug: the comments in checks/decks.py's CASES say which. When a
deck fails, read the diff: if the new sorting is right, run --update and
commit expected/ with the code change. What each deck sorted as is in
expected/decks/, a file for each topic with a line for each fact.

It also sorts the coverage cards (coverage_cards.json: a few cards for each
way the sorter files a card, chosen by every_card.py --pick-coverage) and
compares with expected/coverage.tsv, one line per card that isn't a plain
spell, so a rule change that re-sorts cards outside the test decks shows up
here too. The popular cards (popular_cards.json: 2,973 cards, EDHREC's
most-played cards and every land and mana artifact it lists) are compared
with expected/popular.tsv the same way; their sorting was checked by hand,
so a change that moves one is either a fix or a new bug. The cards in
judgments.tsv were sorted a certain way on purpose: one that moves fails with
the reason it was decided, and --update leaves that file alone. To check
every card in the game, use every_card.py.

The checks themselves are in checks/, one module for each part of the
simulator.
"""

import argparse
import functools
import os
import sys
from collections.abc import Callable

# The simulator's folder, so "from modules import ..." works.
sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
from modules import console
from tests.checks import (
    card_data,
    card_notes,
    cards,
    command_zone,
    deck_needs,
    decks,
    design_doc,
    guides,
    legal,
    lists,
    program,
    report,
    results_folder,
    sim_card_data,
    sims,
    sorter_facts,
)


def check_guides() -> int:
    """Checks every file, check and link the guides name is there."""
    return guides.check([*CHECKS, *SAVED])


# Each check by the name to run it by, in the order they run.
CHECKS: dict[str, Callable[[], int]] = {
    "reader": lists.check_reader,
    "files": lists.check_files,
    "links": lists.check_links,
    "staging": lists.check_staging,
    "paste": lists.check_paste_enter,
    "names": cards.check_names,
    "basics": deck_needs.check_few_basics,
    "unfed": deck_needs.check_unfed_engines,
    "limited": deck_needs.check_limited_colors,
    "partners": sims.check_partners,
    "run": program.check_run,
    "failures": program.check_failure_paths,
    "stopping": program.check_stopping,
    "rows": sims.check_rows,
    "whole-deck": sims.check_whole_deck,
    "ramp": sims.check_ramp,
    "fixing": sims.check_fixing,
    "timing": sims.check_timing,
    "missing-color": sims.check_missing_color,
    "same": program.check_same_everywhere,
    "overrides": cards.check_overrides,
    "releases": card_data.check_release_dates,
    "cache": card_data.check_card_cache,
    "broken-saves": card_data.check_broken_saves,
    "bad-replies": card_data.check_bad_replies,
    "console": program.check_console,
    "browser": program.check_browser,
    "replay": sims.check_replay_guard,
    "rules": command_zone.check_rules,
    "legal": legal.check_legal,
    "cards": cards.check_made_up_cards,
    "notes": card_notes.check_card_notes,
    "commanders": command_zone.check_commander_notes,
    "pairings": command_zone.check_pairings,
    "pairs": command_zone.check_pair_abilities,
    "explain": sorter_facts.check_explain,
    "misreads": sorter_facts.check_misreads,
    "second-prices": sorter_facts.check_second_prices,
    "keywords": sorter_facts.check_keywords,
    "pinned": sorter_facts.check_pinned_check,
    "judgments": sorter_facts.check_judgments,
    "brackets": card_data.check_brackets,
    "plan": sims.check_plan,
    "trade-offs": sims.check_trade_offs,
    "curve-shape": report.check_curve_shape,
    "budget": sims.check_mana_budget,
    "sim-cards": sim_card_data.check_sim_cards,
    "decklists": decks.check_decklists,
    "charts": report.check_charts,
    "report": report.check_report,
    "results": results_folder.check_results,
    "hostile": results_folder.check_hostile,
    "guides": check_guides,
    "design": design_doc.check_design,
}
# These compare with a file in expected/, which --update saves again.
SAVED: dict[str, Callable[[bool], int]] = {
    "decks": decks.check_decks,
    "coverage": decks.check_coverage,
    "popular": decks.check_popular,
}


def main() -> None:
    """Runs the checks; exits with 1 if any failed."""
    console.utf8_output()
    names = [*CHECKS, *SAVED]
    parser = argparse.ArgumentParser(
        description=__doc__,
        formatter_class=argparse.RawDescriptionHelpFormatter,
    )
    parser.add_argument(
        "names",
        nargs="*",
        metavar="NAME",
        help="run only these checks (see --list)",
    )
    parser.add_argument(
        "--list", action="store_true", help="say what each check does and stop"
    )
    parser.add_argument(
        "--update", action="store_true", help="accept the current results"
    )
    parser.add_argument(
        "--save-cards",
        action="store_true",
        help="rebuild cards.json from the Scryfall cache",
    )
    args = parser.parse_args()
    unknown = sorted(set(args.names) - set(names))
    if unknown:
        parser.error(f"no check named {', '.join(unknown)} (see --list)")
    if args.list:
        for name in names:
            print(f"{name:<13} {_summary(CHECKS.get(name) or SAVED[name])}")
        return
    if args.save_cards:
        decks.save_cards()

    checks = CHECKS | {
        name: functools.partial(check, args.update)
        for name, check in SAVED.items()
    }
    failures = sum(
        checks[name]() for name in names if name in args.names or not args.names
    )
    if failures:
        print(
            f"\n{failures} failed. If the new results are right: "
            f"python tests/check.py --update"
        )
        sys.exit(1)


def _summary(check: Callable[..., int]) -> str:
    """Returns the first line of a check's docstring."""
    return (check.__doc__ or "").split("\n")[0]


if __name__ == "__main__":
    main()
