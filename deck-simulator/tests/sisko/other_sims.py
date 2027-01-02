#!/usr/bin/env python3
"""Runs the Sisko list through every earlier folder's sim.

The earlier sims don't read card names: they play a deck made of lands,
ramp, draw and a spell curve. This script counts those in decklist.txt with
a hand-checked mapping (the cards below), then asks each folder the question
it was built for. ../../analyze.py does the same for any list, sorting the cards
automatically.

    python3 other_sims.py                 # 20,000 games per run
    python3 other_sims.py --games 3000    # quick look

Writes data/other_sims.csv. Only needs the Python standard library.
"""

import argparse
import csv
import os
import sys
from collections.abc import Collection

HERE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, HERE)
# The simulator's folder (two up), so "from modules import ..." works.
sys.path.insert(0, os.path.dirname(os.path.dirname(HERE)))
import sisko  # noqa: E402

from modules import (  # noqa: E402
    cardtext,
    classify,
    console,
    land_cards,
    run_sims,
    sim_loader,
    sim_rows,
    text_report,
)

# How the earlier sims' card kinds map onto this list.
SOL = ["Sol Ring"]
# 3-mana rocks are counted as 2-mana ones.
ROCKS = [
    "Arcane Signet",
    "S.H.I.E.L.D. Spy Satellite",
    "Ornithopter of Paradise",
    "Commander's Sphere",
    "Chromatic Lantern",
]
DORKS = ["Birds of Paradise", "Xenobotanist"]
GROWTH = ["Farseek", "Nature's Lore", "Three Visits"]
ENGINES = [
    "Black Market Connections",
    "Seven of Nine",
    "Welcoming Vampire",
    "Captain Janeway, Endgame",
]
DRAW2 = ["Witherbloom Charm"]
DRAW3 = ["Jeska's Will"]


def land_makes(name: str) -> str:
    """Returns the colors a land makes, or can find (Brokers Hideout)."""
    findable = sisko.SACRIFICE_LANDS.get(name, ())
    return sisko.LAND_INFO[name][0] + "".join(
        land_cards.BASIC_TYPES[basic.lower()] for basic in findable
    )


def profile(deck: list[str]) -> classify.Profile:
    """Counts the list's lands, ramp, draw and spell curve by hand.

    Args:
        deck: The 99 card names (sisko.read_list).

    Returns:
        The same profile classify.profile makes from a sorted list, the input
        run_sims.run_all takes.
    """

    def copies_of(card_names: list[str]) -> int:
        return sum(deck.count(name) for name in card_names)

    lands = [name for name in deck if sisko.is_land(name)]
    mapped = set(SOL + ROCKS + DORKS + GROWTH + ENGINES + DRAW2 + DRAW3)
    curve: dict[int, int] = {}
    for name in deck:
        if not sisko.is_land(name) and name not in mapped:
            mana_value = min(8, max(1, sisko.MANA_VALUE[name]))
            curve[mana_value] = curve.get(mana_value, 0) + 1
    nonland_values = [
        sisko.MANA_VALUE[name] for name in deck if not sisko.is_land(name)
    ]
    land_colors = classify.lands_by_color(
        [{"makes": land_makes(name), "qty": 1} for name in lands],
        land_cards.WUBRG,
    )

    def needs(card_names: Collection[str]) -> dict[str, int]:
        """Counts the copies of these cards that need each color."""
        return classify.spells_by_color(
            [
                {"pips": cardtext.pips(sisko.CARDS[name]), "qty": 1}
                for name in deck
                if name in card_names
            ],
            land_cards.WUBRG,
            land_colors,
        )

    deck_profile: classify.Profile = {
        "cards": len(deck),
        "lands": len(lands),
        "tapped": sum(1 for name in lands if sisko.LAND_INFO[name][1]),
        "fetches": sum(1 for name in lands if name in sisko.SACRIFICE_LANDS),
        # The lands it can find all enter tapped, so they're counted above.
        "untapped_fetches": 0,
        "sol": copies_of(SOL),
        "rocks": copies_of(ROCKS),
        "dorks": copies_of(DORKS),
        "growth": copies_of(GROWTH),
        "cult": 0,
        "engine": copies_of(ENGINES),
        "draw2": copies_of(DRAW2),
        "draw3": copies_of(DRAW3),
        "cantrip": 0,
        "value": 0,
        "avg": sum(nonland_values) / len(nonland_values),
        "curve": curve,
        "commander": sisko.MANA_VALUE[sisko.COMMANDER],
        "commander_names": [sisko.COMMANDER],
        "colors": land_cards.WUBRG,
        "commander_pips": [
            classify.pay_with(
                cardtext.pips(sisko.CARDS[sisko.COMMANDER]),
                land_cards.WUBRG,
                land_colors,
            )
        ],
        "land_colors": land_colors,
        "spell_colors": needs(set(deck) - set(lands)),
        "ramp_colors": needs(SOL + ROCKS + DORKS + GROWTH),
        "draw_colors": needs(ENGINES + DRAW2 + DRAW3),
        "pips": 1,
        "ramp": 0,
        "draw": 0,
    }
    classify.count_totals(deck_profile)
    return deck_profile


def describe(deck: classify.Profile) -> str:
    """Returns one paragraph: the deck as the earlier sims see it."""
    commander = (
        ", ".join(deck.get("commander_names") or []) or "no commander found"
    )
    return (
        f"{deck['lands']} lands ({deck['tapped']} enter tapped, "
        f"{deck['fetches']} fetch a land), {deck['ramp']} ramp (Sol Ring "
        f"{deck['sol']}, rocks {deck['rocks']}, dorks {deck['dorks']}, land "
        f"ramp {deck['growth']}, Cultivates {deck['cult']}), {deck['draw']} "
        f"draw (cantrips {deck['cantrip']}, draw-twos {deck['draw2']}, "
        f"draw-threes {deck['draw3']}, engines {deck['engine']}, value "
        f"creatures {deck['value']}), "
        f"{classify.other_spells(deck)} other spells, nonland "
        f"average mana value {deck['avg']:.2f}. "
        f"Commander{'s' if classify.is_pair(deck) else ''}: {commander} "
        f"({classify.cost_words(deck)})."
    )


def sisko_question(deck_profile: classify.Profile, games: int) -> sim_rows.Row:
    """Asks this deck's own question: when can you pay Sisko's ability?

    Sisko's ability costs {2}{W}{U}{B}{R}{G}: 7 mana with all five colors.
    The turn-3 commander sim (bonus-01) answers it as a 7-mana commander
    with five colored pips.

    Returns:
        One report row, like run_sims.run_all's.
    """
    turn3_sim = sim_loader.load("bonus-01-turn3-commander", "t3cmdr")
    ramp_counts = turn3_sim.ramp_custom(
        sol=deck_profile["sol"],
        dorks=deck_profile["dorks"],
        rocks=deck_profile["rocks"],
        growth=deck_profile["growth"],
    )
    result = turn3_sim.deck_test(
        lands=deck_profile["lands"],
        ramp=ramp_counts,
        draw=deck_profile["draw"],
        commander=7,
        pips=5,
        colors=True,
        games=games,
        curve=dict(deck_profile["curve"]) or None,
        random_search=True,
    )
    by_turn = "  ".join(
        f"by T{turn}: {result[f'cmdr_by_t{turn}']:.0%}" for turn in (4, 5, 6)
    )
    return {
        "folder": "bonus-01",
        "question": "When can you pay 7 mana with all five colors (Sisko's "
        "ability)?",
        "answer": f"{by_turn}; average turn {result['cmdr_turn']:.2f}",
        "value": round(result["cmdr_by_t5"], 4),
        "value_label": "",
        "margin": "",
        "games": "",
        "details": None,
    }


def main() -> None:
    """Runs every sim on the list and writes data/other_sims.csv."""
    console.utf8_output()
    parser = argparse.ArgumentParser(
        description=__doc__,
        formatter_class=argparse.RawDescriptionHelpFormatter,
    )
    parser.add_argument("--games", type=int, default=20000)
    parser.add_argument("--list", default=os.path.join(HERE, "decklist.txt"))
    args = parser.parse_args()
    deck_profile = profile(sisko.read_list(args.list))
    print(
        f"Your list as the earlier sims see it: "
        f"{describe(deck_profile)} {args.games:,} games per run.\n"
    )
    # One batch: the single seed-1 run, so data/other_sims.csv can be
    # reproduced exactly.
    rows = run_sims.run_all(deck_profile, args.games, batches=1)
    text_report.log_answers(rows, print)
    row = sisko_question(deck_profile, args.games)
    rows.append(row)
    print(f"[bonus-01] {row['question']}\n    {row['answer']}")
    os.makedirs(os.path.join(HERE, "data"), exist_ok=True)
    with open(
        os.path.join(HERE, "data", "other_sims.csv"),
        "w",
        newline="",
        encoding="utf-8",
    ) as csv_file:
        writer = csv.DictWriter(
            csv_file, fieldnames=sim_rows.CSV_FIELDS, extrasaction="ignore"
        )
        writer.writeheader()
        writer.writerows(rows)
    print("\nwrote data/other_sims.csv")


if __name__ == "__main__":
    main()
