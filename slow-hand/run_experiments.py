#!/usr/bin/env python3
"""
Runs every experiment for the slow hand episode and writes data/*.csv.
    python3 run_experiments.py               # 40,000 games each way
    python3 run_experiments.py --games 5000  # quick draft
    python3 run_experiments.py --random-search --out data_random_search
                                             # land searches take a random basic
Only needs the Python standard library.
"""
import argparse
import csv
import os
from multiprocessing import Pool

from slowhand import TURNS, hand_test, parse_card

HERE = os.path.dirname(os.path.abspath(__file__))
DATA = os.path.join(HERE, "data")
KEYS = ["cmdr_turn", "idle_t2_t3", "no_spell_t1_t4", "spent_t1_t6", "spent_t1_t8", "spent_t1_t10",
        "spent_t1_t12", "stuck_t4", "missed_t1_t6", "mulls"]
PER_TURN = [f"spent_t{t}" for t in range(1, TURNS + 1)]


def cards(*t):
    return [parse_card(str(x)) for x in t]


def run(kw):
    tag = kw.pop("tag")
    r = hand_test(**kw)
    k, m = r["keep"], r["mulligan"]
    gap = [k[p] - m[p] for p in PER_TURN]
    # First turn from which keeping stays ahead for the rest of the game.
    catch = next((t + 1 for t in range(TURNS) if all(g > 0 for g in gap[t:])), "")
    out = {"tag": tag, "deck_avg": r["deck_avg"], "deck_lands": r["deck_lands"],
           "commander": r["commander"], "free_used": int(r["already_mulled"]),
           "catch_up_turn": catch}
    for side, d in (("keep", k), ("mull", m)):
        for key in KEYS + PER_TURN:
            out[f"{side}_{key}"] = round(d[key], 4)
    for t, g in zip(range(1, TURNS + 1), gap):
        out[f"gap_t{t}"] = round(g, 4)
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
    # Base deck: the mana curve video's deck. 36 lands, 8 ramp, 10 draw,
    # typical curve (average 3.17), 4-mana commander.
    base = dict(games=g)
    jobs = {}
    # 1. The hand from the cold open: 3 lands + 4 random cards costing 4+.
    #    Kept vs mulliganed, with the free mulligan and with it used up.
    #    Plus a normal 3-land hand for comparison.
    jobs["1_the_hand.csv"] = [
        dict(tag="slow, free mulligan", **base),
        dict(tag="slow, free mulligan used", already_mulled=True, **base),
        dict(tag="normal 3-lander", any_cards=True, **base),
        dict(tag="normal 3-lander, free mulligan used", any_cards=True,
             already_mulled=True, **base)]
    # 2. What's in it: four 4-drops up to four 6+ drops.
    jobs["2_what_cards.csv"] = [
        dict(tag=" ".join(t), cards=cards(*t), **base) for t in (
            ("4", "4", "4", "4"), ("4", "4", "5", "5"), ("4", "5", "6", "7"),
            ("5", "6", "7", "8"), ("4", "4", "4", "draw3"))]
    # 3. Commander mana value 2-7, free and used.
    jobs["3_commander.csv"] = [
        dict(tag=f"commander {c}", commander=c, already_mulled=u, **base)
        for u in (False, True) for c in range(2, 8)]
    # 4. Deck's average mana value 2.6-4.4, free and used.
    jobs["4_deck_avg.csv"] = [
        dict(tag=f"avg {a / 10:.1f}", avg=a / 10, already_mulled=u, **base)
        for u in (False, True) for a in range(26, 46, 2)]
    # 5. A fourth land instead of a fourth big spell; and two lands.
    jobs["5_land_count.csv"] = [
        dict(tag=f"{n} lands", lands=n, already_mulled=u, **base)
        for u in (False, True) for n in (2, 3, 4)]

    flat = [(name, kw) for name, lst in jobs.items() for kw in lst]
    with Pool() as pool:
        res = pool.map(run, [dict(kw, random_search=a.random_search) for _, kw in flat])
    for name in jobs:
        write(name, [r for (n, _), r in zip(flat, res) if n == name])


if __name__ == "__main__":
    main()
