#!/usr/bin/env python3
"""
Runs every experiment for the Sisko deck and writes data/*.csv.
    python3 run_experiments.py               # 20,000 games per run (card values: 10,000)
    python3 run_experiments.py --games 3000  # quick draft
Every run uses the same shuffles (seed 1), so two rows differ only by the
change they name. Only needs the Python standard library.
"""
import argparse
import csv
import os
from multiprocessing import Pool

from sisko import BLANK, COMMANDER, LAND_INFO, deck_test, read_list, swap

HERE = os.path.dirname(os.path.abspath(__file__))
DATA = os.path.join(HERE, "data")
KEYS = ["win_t6", "win_t7", "win_t8", "win_t9", "win_t10", "avg_win_turn", "dmg_t6",
        "dmg_t8", "dmg_t10", "sisko_turn", "sisko_by_t3", "dil_t1_t6", "dmg_card_by_t6",
        "win_t8_if_dmg_card_t6", "win_t8_no_dmg_card_t6", "lands_t4", "tokens", "drawn",
        "mulls"]

# The chat's suggested additions, and what to cut for them.
ADDS = ["Warleader's Call", "Slash, Reptile Rampager", "Skullclamp", "Kindred Discovery",
        "Etherwrought Page", "Mentor of the Meek"]
CUTS = ["Suture Priest", "Ghostly Prison", "Soul Warden", "Mountain"]


def run(settings):
    tag, swaps = settings.pop("tag"), settings.pop("swaps", [])
    deck = swap(read_list(os.path.join(HERE, "decklist.txt")), swaps)
    result = deck_test(deck, **settings)
    row = {"tag": tag, "swaps": "; ".join(swaps), "games": result["games"]}
    for key in KEYS:
        value = result[key]
        row[key] = round(value, 4) if value is not None else ""
    return row


def write(name, rows):
    with open(os.path.join(DATA, name), "w", newline="") as csv_file:
        writer = csv.DictWriter(csv_file, fieldnames=list(rows[0]))
        writer.writeheader()
        writer.writerows(rows)
    print("wrote", name)


def main():
    parser = argparse.ArgumentParser()
    parser.add_argument("--games", type=int, default=20000)
    games = parser.parse_args().games
    half = max(games // 2, 1000)
    os.makedirs(DATA, exist_ok=True)
    deck = read_list(os.path.join(HERE, "decklist.txt"))
    jobs = {}
    # 1. The list as it is, and how you play it.
    jobs["1_baseline.csv"] = [
        dict(tag="your list", games=games),
        dict(tag="hold modal removal (never cast it just for a dilemma)", hold_interaction=True,
             games=games),
        dict(tag="cast Sisko before 2-mana ramp", sisko_first=True, games=games),
    ]
    # 2. What each card is worth: the same games with that card made blank.
    card_names = []
    for card_name in deck:
        if card_name not in card_names and card_name != COMMANDER:
            card_names.append(card_name)
    jobs["2_card_value.csv"] = [dict(tag="your list", games=half)] + [
        dict(tag=card_name, swaps=[f"{card_name}={BLANK}"], games=half)
        for card_name in sorted(card_names, key=lambda name: (name in LAND_INFO, name))]
    # 3. Swaps: each candidate in for each weak card, and land count.
    jobs["3_swaps.csv"] = [dict(tag="your list", games=games)] + [
        dict(tag=f"{cut} -> {add}", swaps=[f"{cut}={add}"], games=games)
        for add in ADDS for cut in CUTS] + [
        dict(tag="Suture Priest, Ghostly Prison -> Warleader's Call, Slash",
             swaps=["Suture Priest=Warleader's Call", "Ghostly Prison=Slash, Reptile Rampager"],
             games=games),
        dict(tag="37 lands: Suture Priest -> Plains", swaps=["Suture Priest=Plains"], games=games),
    ]

    flat = [(file_name, settings) for file_name, runs in jobs.items() for settings in runs]
    with Pool() as pool:
        rows = pool.map(run, [dict(settings) for _, settings in flat])
    for file_name in jobs:
        write(file_name, [row for (row_file, _), row in zip(flat, rows) if row_file == file_name])


if __name__ == "__main__":
    main()
