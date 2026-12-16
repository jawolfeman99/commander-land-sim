#!/usr/bin/env python3
"""
Runs every experiment for the Sol Ring episode and writes data/*.csv.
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

from solring import TURNS, hand_test, parse_card

HERE = os.path.dirname(os.path.abspath(__file__))
DATA = os.path.join(HERE, "data")
KEYS = ["cmdr_turn", "cmdr_by_t3", "land2_t2", "land2_t3", "land3_t4", "one_land_t4",
        "idle_t2_t3", "no_spell_t1_t4", "spent_t1_t6", "spent_t1_t8", "spent_t1_t10",
        "spent_t1_t12", "missed_t1_t6", "mulls"]
PER_TURN = [f"spent_t{t}" for t in range(1, TURNS + 1)]


def cards(*t):
    return [parse_card(str(x)) for x in t]


def run(kw):
    tag = kw.pop("tag")
    r = hand_test(**kw)
    k, m = r["keep"], r["mulligan"]
    gap = [k[p] - m[p] for p in PER_TURN]
    out = {"tag": tag, "deck_avg": r["deck_avg"], "deck_lands": r["deck_lands"],
           "commander": r["commander"], "free_used": int(r["already_mulled"]),
           "colors": int(r["colors"]), "pips": r["pips"]}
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
    # Base: the mana curve video's deck (36 lands, 8 ramp, 10 draw, average
    # 3.17, 4-mana commander) with the color rule on: Sol Ring makes
    # colorless, the commander needs two colored mana, other spells one.
    base = dict(games=g, colors=True)
    jobs = {}
    # 1. The hand: 1 land + Sol Ring + 5 random cards, against the same hand
    #    with a 2-mana rock instead, with no rock, and 2 lands + Sol Ring.
    #    Free mulligan, and free mulligan used. Plus the color rule off.
    jobs["1_the_hand.csv"] = [
        dict(tag=t, cards=c, already_mulled=u, **base)
        for u in (False, True)
        for t, c in (("1 land + Sol Ring", cards("sol")),
                     ("1 land + 2-mana rock", cards("rock")),
                     ("1 land, no rock", []))] + [
        dict(tag="2 lands + Sol Ring", lands=2, cards=cards("sol"), **base),
        dict(tag="1 land + Sol Ring, colors off", cards=cards("sol"), games=g)]
    # 2. What's with it.
    jobs["2_with_it.csv"] = [
        dict(tag=t, cards=cards("sol", *c), **base) for t, c in (
            ("random", ()), ("all cheap", (2, 2, 3, 3, 4)), ("all big", (4, 5, 6, 7, 8)),
            ("+ rock", ("rock",)), ("+ Rampant Growth", ("growth",)),
            ("+ draw two", ("draw2",)), ("+ cantrip", ("cantrip",)))]
    # 3. Commander mana value 2-7.
    jobs["3_commander.csv"] = [
        dict(tag=f"commander {c}", cards=cards("sol"), commander=c, **base)
        for c in range(2, 8)]
    # 4. Lands in the deck.
    jobs["4_deck_lands.csv"] = [
        dict(tag=f"{n} lands", cards=cards("sol"), deck_lands=n, **base)
        for n in range(32, 41)]
    # 5. Colored mana the commander needs (3 = a three-color commander
    #    like most wedges), and the color rule off.
    jobs["5_colors.csv"] = [
        dict(tag=f"{p} colored", cards=cards("sol"), pips=p, **base) for p in (1, 2, 3)] + [
        dict(tag="no colors", cards=cards("sol"), games=g)]
    # 6. The worst case we could build: 32 lands, 7-drop commander needing
    #    three colors, and a hand of 6, 7 and three 8-drops.
    jobs["6_worst_case.csv"] = [
        dict(tag="worst case", cards=cards("sol", 6, 7, 8, 8, 8), deck_lands=32,
             commander=7, pips=3, **base),
        dict(tag="worst case, random cards", deck_lands=32, commander=7, pips=3,
             cards=cards("sol"), **base)]

    flat = [(name, kw) for name, lst in jobs.items() for kw in lst]
    with Pool() as pool:
        res = pool.map(run, [dict(kw, random_search=a.random_search) for _, kw in flat])
    for name in jobs:
        write(name, [r for (n, _), r in zip(flat, res) if n == name])


if __name__ == "__main__":
    main()
