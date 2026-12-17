#!/usr/bin/env python3
"""
Runs every experiment for the tapped lands episode and writes data/*.csv.
    python3 run_experiments.py               # 40,000 games per deck
    python3 run_experiments.py --games 5000  # quick draft
    python3 run_experiments.py --random-search --out data_random_search
                                             # land searches take a random basic
Only needs the Python standard library.
"""
import argparse
import csv
import os
from multiprocessing import Pool

from tapped import TURNS, deck_test

HERE = os.path.dirname(os.path.abspath(__file__))
DATA = os.path.join(HERE, "data")
KEYS = ["cmdr_turn", "cmdr_on_time", "cmdr_by_t4", "cmdr_by_t5", "no_spell_t1_t4",
        "spent_t1_t3", "spent_t1_t4", "spent_t1_t5", "spent_t1_t6", "spent_t1_t8",
        "spent_t1_t10", "spent_t1_t12", "cast_t1_t4", "cast_t1_t8", "missed_t1_t6", "mulls"]
PER_TURN = [f"spent_t{t}" for t in range(1, TURNS + 1)]


def run(kw):
    tag = kw.pop("tag")
    r = deck_test(**kw)
    out = {"tag": tag}
    for k in ("tapped", "lands", "ramp", "draw", "commander", "policy", "deck_avg", "games"):
        out[k] = r[k]
    for k in KEYS + PER_TURN:
        out[k] = round(r[k], 4)
    return out


def write(name, rows):
    with open(os.path.join(DATA, name), "w", newline="") as f:
        w = csv.DictWriter(f, fieldnames=list(rows[0]))
        w.writeheader()
        w.writerows(rows)
    print("wrote", name)


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--games", type=int, default=40000)
    ap.add_argument("--random-search", action="store_true",
                    help="land searches take a random basic, not the next one")
    ap.add_argument("--out", default="data", help="output folder (default data)")
    a = ap.parse_args()
    g = a.games
    global DATA
    DATA = os.path.join(HERE, a.out)
    os.makedirs(DATA, exist_ok=True)
    # Base: the mana curve video's deck (36 lands, 8 ramp, 10 draw, average
    # 3.17, 4-mana commander). Every deck uses the same seed, so the same
    # shuffles: only the number of tapped lands changes.
    base = dict(games=g)
    sweep = list(range(0, 21)) + [24, 28, 32, 36]
    jobs = {}
    # 1. How many of the 36 lands enter tapped, 0 to all 36. Smart play.
    jobs["1_sweep.csv"] = [dict(tag=f"{t} tapped", tapped=t, **base) for t in sweep]
    # 2. Which land you play when you hold both: smart, tapped first,
    #    untapped first.
    jobs["2_how_you_play.csv"] = [
        dict(tag=f"{p}, {t} tapped", tapped=t, policy=p, **base)
        for p in ("smart", "tapped_first", "untapped_first")
        for t in (0, 2, 4, 6, 8, 10, 12, 14, 16, 20)]
    # 3. Compare: cutting lands instead (all untapped).
    jobs["3_cut_lands.csv"] = [dict(tag=f"{n} lands", lands=n, **base) for n in range(28, 39)]
    # 4. What changes the cost: 0 vs 10 tapped with one thing changed.
    four = []
    for t in (0, 10):
        four += [dict(tag=f"commander {c}", tapped=t, commander=c, **base) for c in range(2, 8)]
        four += [dict(tag=f"average {a}", tapped=t, avg=a, **base) for a in (2.6, 3.2, 3.8)]
        four += [dict(tag=f"{r} ramp", tapped=t, ramp=r, **base) for r in (0, 4, 8, 12, 16)]
        four += [dict(tag=f"{n} lands", tapped=t, lands=n, **base) for n in (33, 36, 38)]
    jobs["4_what_changes.csv"] = four

    flat = [(name, kw) for name, lst in jobs.items() for kw in lst]
    with Pool() as pool:
        res = pool.map(run, [dict(kw, random_search=a.random_search) for _, kw in flat])
    for name in jobs:
        write(name, [r for (n, _), r in zip(flat, res) if n == name])


if __name__ == "__main__":
    main()
