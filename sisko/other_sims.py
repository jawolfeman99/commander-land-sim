#!/usr/bin/env python3
"""
Runs the Sisko list through every earlier folder's sim.

The earlier sims don't read card names: they play a deck made of lands,
ramp, draw and a spell curve. This script counts those in decklist.txt with
a hand-checked mapping (the cards below), then asks each folder the question
it was built for. ../analyze.py does the same for any list, sorting the cards
automatically.

    python3 other_sims.py                 # 20,000 games per run
    python3 other_sims.py --games 3000    # quick look

Writes data/other_sims.csv. Only needs the Python standard library.
"""
import argparse
import csv
import os
import sys

HERE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, HERE)
sys.path.insert(0, os.path.dirname(HERE))
import sisko  # noqa: E402
from tools.run_sims import describe, load, run_all  # noqa: E402

# How the earlier sims' card kinds map onto this list.
SOL = ["Sol Ring"]
ROCKS = ["Arcane Signet", "S.H.I.E.L.D. Spy Satellite", "Ornithopter of Paradise",
         "Commander's Sphere", "Chromatic Lantern"]   # 3-mana rocks counted as 2-mana ones
DORKS = ["Birds of Paradise", "Xenobotanist"]
GROWTH = ["Farseek", "Nature's Lore", "Three Visits"]
ENGINES = ["Black Market Connections", "Seven of Nine", "Welcoming Vampire",
           "Captain Janeway, Endgame"]
DRAW2 = ["Witherbloom Charm"]
DRAW3 = ["Jeska's Will"]


def profile(deck):
    def copies_of(card_names):
        return sum(deck.count(name) for name in card_names)

    lands = [name for name in deck if sisko.is_land(name)]
    mapped = set(SOL + ROCKS + DORKS + GROWTH + ENGINES + DRAW2 + DRAW3)
    curve = {}
    for name in deck:
        if not sisko.is_land(name) and name not in mapped:
            mana_value = min(8, max(1, sisko.MANA_VALUE[name]))
            curve[mana_value] = curve.get(mana_value, 0) + 1
    nonland_values = [sisko.MANA_VALUE[name] for name in deck if not sisko.is_land(name)]
    deck_profile = {
        "cards": len(deck), "lands": len(lands),
        "tapped": sum(1 for name in lands if sisko.LAND_INFO[name][1]),
        "fetches": sum(1 for name in lands if name in sisko.SACRIFICE_LANDS),
        "sol": copies_of(SOL), "rocks": copies_of(ROCKS), "dorks": copies_of(DORKS),
        "growth": copies_of(GROWTH), "cult": 0,
        "engine": copies_of(ENGINES), "draw2": copies_of(DRAW2), "draw3": copies_of(DRAW3),
        "cantrip": 0, "value": 0,
        "avg": sum(nonland_values) / len(nonland_values), "curve": curve,
        "commander": sisko.MANA_VALUE[sisko.COMMANDER], "commander_names": [sisko.COMMANDER],
        "pips": 1,
    }
    deck_profile["ramp"] = sum(deck_profile[kind] for kind in
                               ("sol", "rocks", "dorks", "growth", "cult"))
    deck_profile["draw"] = sum(deck_profile[kind] for kind in
                               ("engine", "draw2", "draw3", "cantrip", "value"))
    return deck_profile


def main():
    parser = argparse.ArgumentParser()
    parser.add_argument("--games", type=int, default=20000)
    parser.add_argument("--list", default=os.path.join(HERE, "decklist.txt"))
    args = parser.parse_args()
    deck_profile = profile(sisko.read_list(args.list))
    print(f"Your list as the earlier sims see it: {describe(deck_profile)} "
          f"{args.games:,} games per run.\n")
    rows = run_all(deck_profile, args.games)
    # This deck's own question: when can you pay Sisko's {2}{W}{U}{B}{R}{G}?
    turn3_sim = load("bonus-01-turn3-commander", "t3cmdr")
    ramp_counts = turn3_sim.ramp_custom(sol=deck_profile["sol"], dorks=deck_profile["dorks"],
                                        rocks=deck_profile["rocks"],
                                        growth=deck_profile["growth"])
    result = turn3_sim.deck_test(lands=deck_profile["lands"], ramp=ramp_counts,
                                 draw=deck_profile["draw"], commander=7, pips=5,
                                 colors=True, games=args.games,
                                 curve=dict(deck_profile["curve"]) or None, random_search=True)
    question = "When can you pay 7 mana with all five colors (Sisko's ability)?"
    answer = ("  ".join(f"by T{turn}: {result[f'cmdr_by_t{turn}']:.0%}" for turn in (4, 5, 6))
              + f"; average turn {result['cmdr_turn']:.2f}")
    rows.append({"folder": "bonus-01", "question": question, "answer": answer,
                 "value": round(result["cmdr_by_t5"], 4)})
    print(f"[bonus-01] {question}\n    {answer}")
    os.makedirs(os.path.join(HERE, "data"), exist_ok=True)
    with open(os.path.join(HERE, "data", "other_sims.csv"), "w", newline="") as csv_file:
        writer = csv.DictWriter(csv_file, fieldnames=list(rows[0]))
        writer.writeheader()
        writer.writerows(rows)
    print("\nwrote data/other_sims.csv")


if __name__ == "__main__":
    main()
