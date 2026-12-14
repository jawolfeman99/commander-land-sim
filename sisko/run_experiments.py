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


def run(kw):
    tag, swaps = kw.pop("tag"), kw.pop("swaps", [])
    deck = swap(read_list(os.path.join(HERE, "decklist.txt")), swaps)
    r = deck_test(deck, **kw)
    out = {"tag": tag, "swaps": "; ".join(swaps), "games": r["games"]}
    for k in KEYS:
        v = r[k]
        out[k] = round(v, 4) if v is not None else ""
    return out


def write(name, rows):
    with open(os.path.join(DATA, name), "w", newline="") as f:
        w = csv.DictWriter(f, fieldnames=list(rows[0]))
        w.writeheader()
        w.writerows(rows)
    print("wrote", name)


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--games", type=int, default=20000)
    g = ap.parse_args().games
    os.makedirs(DATA, exist_ok=True)
    deck = read_list(os.path.join(HERE, "decklist.txt"))
    jobs = {}
    # 1. The list as it is, and how you play it.
    jobs["1_baseline.csv"] = [
        dict(tag="your list", games=g),
        dict(tag="hold modal removal (never cast it just for a dilemma)", hold_interaction=True,
             games=g),
        dict(tag="cast Sisko before 2-mana ramp", sisko_first=True, games=g),
    ]
    # 2. What each card is worth: the same games with that card made blank.
    names = []
    for n in deck:
        if n not in names and n != COMMANDER:
            names.append(n)
    jobs["2_card_value.csv"] = [dict(tag="your list", games=max(g // 2, 1000))] + [
        dict(tag=n, swaps=[f"{n}={BLANK}"], games=max(g // 2, 1000))
        for n in sorted(names, key=lambda n: (n in LAND_INFO, n))]
    # 3. Swaps: each candidate in for each weak card, and land count.
    jobs["3_swaps.csv"] = [dict(tag="your list", games=g)] + [
        dict(tag=f"{c} -> {a}", swaps=[f"{c}={a}"], games=g) for a in ADDS for c in CUTS] + [
        dict(tag="Suture Priest, Ghostly Prison -> Warleader's Call, Slash",
             swaps=["Suture Priest=Warleader's Call", "Ghostly Prison=Slash, Reptile Rampager"],
             games=g),
        dict(tag="37 lands: Suture Priest -> Plains", swaps=["Suture Priest=Plains"], games=g),
    ]

    flat = [(name, kw) for name, lst in jobs.items() for kw in lst]
    with Pool() as pool:
        res = pool.map(run, [dict(kw) for _, kw in flat])
    for name in jobs:
        write(name, [r for (n, _), r in zip(flat, res) if n == name])


if __name__ == "__main__":
    main()
