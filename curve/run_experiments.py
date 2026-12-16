#!/usr/bin/env python3
"""
Runs every experiment for the mana curve episode and writes data/*.csv.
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

from curve import TURNS, deck_test, draw_mix, ramp_mix

HERE = os.path.dirname(os.path.abspath(__file__))
DATA = os.path.join(HERE, "data")
DECK = ["target", "avg", "lands", "ramp", "draw", "curve"]
KEYS = ["cmdr_turn", "spent_t1_t6", "spent_t1_t8", "spent_t1_t10", "spent_t1_t12",
        "cast_t1_t4", "cast_t1_t8", "no_spell_t1_t4", "wasted_t1_t12", "discards_t1_t12",
        "missed_t1_t6", "empty_t8", "mulls"]
PER_TURN = [f"spent_t{t}" for t in range(1, TURNS + 1)]
AVGS = [round(a / 10, 1) for a in range(24, 46, 2)]


def rule_lands(avg):
    """The episode's rule: 36 lands at average 3.0, one more per 0.2."""
    return round(36 + (avg - 3.0) * 5)


def run(kw):
    tag = kw.pop("tag")
    r = deck_test(**kw)
    r["tag"] = tag
    return r


def write(name, rows):
    head = ["tag"] + DECK + KEYS + PER_TURN
    with open(os.path.join(DATA, name), "w", newline="") as f:
        w = csv.writer(f)
        w.writerow(head)
        for r in rows:
            w.writerow([r["tag"]] + [r[k] for k in DECK] +
                       [round(r[k], 4) for k in KEYS + PER_TURN])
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
    # Base deck: 8 ramp (the ramp video's rule for a 4-mana commander) and
    # 10 draw (the card draw video's rule), 4-mana commander.
    base = dict(ramp=ramp_mix(8), draw=draw_mix(10), games=g)
    jobs = {}
    # 1. Average mana value 2.4-4.4 at 36 lands.
    jobs["1_avg_sweep.csv"] = [dict(tag="36 lands", avg=a, lands=36, **base) for a in AVGS]
    # 2. Every average against every land count, 30-44.
    jobs["2_lands_grid.csv"] = [dict(tag="grid", avg=a, lands=l, **base)
                                for a in AVGS for l in range(30, 45)]
    # 3. The cold open: a 3.8 deck on 36 lands. Lower the curve, or add lands?
    #    Same seed for every deck so the comparison is like for like.
    jobs["3_choices.csv"] = [
        dict(tag=t, avg=a, lands=l, seed=7, **base) for t, a, l in (
            ("keep it", 3.8, 36),
            ("lower the curve", 3.2, 36),
            ("add 2 lands", 3.8, 38),
            ("add 4 lands", 3.8, 40))]
    # 4. Each average with the rule's land count.
    jobs["4_rule_lands.csv"] = [dict(tag="rule", avg=a, lands=rule_lands(a), **base) for a in AVGS]

    flat = [(name, kw) for name, lst in jobs.items() for kw in lst]
    with Pool() as pool:
        res = pool.map(run, [dict(kw, random_search=a.random_search) for _, kw in flat])
    for name in jobs:
        write(name, [r for (n, _), r in zip(flat, res) if n == name])


if __name__ == "__main__":
    main()
