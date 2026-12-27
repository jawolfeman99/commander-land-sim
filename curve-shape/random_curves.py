#!/usr/bin/env python3
"""
Step 1 of the search for the best curve: build hundreds of random curves, play
each one, and write data/1_random_curves.csv. The curves cover everything from
nearly all cheap spells to nearly all big ones, with holes and spikes.

    python3 random_curves.py                  # 4 commanders x 600 curves x 8,000 games,
                                              # about 20 minutes on 4 cores
    python3 random_curves.py --curves 100     # quick draft
    python3 random_curves.py --commander 5    # one commander, adds to the file
Only needs the Python standard library.
"""
import argparse
import csv
import math
import os
import random
from multiprocessing import Pool

from shape import ENDS, HERE, SLOTS, deck_test, fill

OUT = os.path.join(HERE, "data", "1_random_curves.csv")
KEYS = [f"{k}_{T}" for k in ("spent", "early", "cast") for T in ENDS] + ["slow", "cmdr_turn"]
HEAD = ["commander", "games"] + [f"mv{i}" for i in SLOTS] + KEYS
SPELLS = 45


def random_curve(rng):
    """Random share per slot, leaned toward cheap or toward expensive."""
    lean = rng.uniform(-0.45, 0.45)
    return fill([rng.gammavariate(1, 1) * math.exp(lean * (mv - 4)) for mv in SLOTS], SPELLS)


def run(job):
    return deck_test(**job)


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--curves", type=int, default=600)
    ap.add_argument("--games", type=int, default=8000)
    ap.add_argument("--commander", type=int, nargs="+", default=[3, 4, 5, 6])
    a = ap.parse_args()
    os.makedirs(os.path.dirname(OUT), exist_ok=True)
    keep = []
    if os.path.exists(OUT):
        with open(OUT) as f:
            keep = [r for r in csv.DictReader(f) if int(r["commander"]) not in a.commander]
    with Pool() as pool:
        for cmdr in a.commander:
            rng = random.Random(42 + cmdr)
            jobs = [dict(curve=random_curve(rng), commander=cmdr, games=a.games, seed=i + 10)
                    for i in range(a.curves)]
            for r in pool.map(run, jobs, chunksize=2):
                row = {"commander": cmdr, "games": a.games}
                row.update({f"mv{i}": n for i, n in zip(SLOTS, r["curve"])})
                row.update({k: round(r[k], 4) for k in KEYS})
                keep.append(row)
            keep.sort(key=lambda r: int(r["commander"]))
            with open(OUT, "w", newline="") as f:
                w = csv.DictWriter(f, fieldnames=HEAD)
                w.writeheader()
                w.writerows(keep)
            print("wrote commander", cmdr, flush=True)


if __name__ == "__main__":
    main()
