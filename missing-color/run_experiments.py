#!/usr/bin/env python3
"""
Runs every experiment for the missing color episode and writes data/*.csv.
    python3 run_experiments.py               # 40,000 games each way
    python3 run_experiments.py --games 5000  # quick draft
Only needs the Python standard library.
"""
import argparse
import csv
import os
from multiprocessing import Pool

from missingcolor import TURNS, hand_test, parse_card

HERE = os.path.dirname(os.path.abspath(__file__))
DATA = os.path.join(HERE, "data")
KEYS = ["cmdr_turn", "cmdr_by_t4", "cmdr_by_t5", "cmdr_by_t6", "colors_turn", "colors_by_t1",
        "colors_by_t2", "colors_by_t3", "colors_by_t4", "colors_by_t5", "colors_by_t6",
        "colors_by_t8", "color_stuck_t2", "color_stuck_t3", "color_stuck_t4", "color_stuck_t6", "spent_t1_t4",
        "spent_t1_t6", "spent_t1_t8", "spent_t1_t10", "spent_t1_t12", "cast_t1_t8",
        "idle_t2_t8", "empty_t8", "missed_t1_t6", "mulls"]
PER_TURN = [f"spent_t{t}" for t in range(1, TURNS + 1)]


def cards(*t):
    return [parse_card(str(x)) for x in t]


def run(kw):
    tag = kw.pop("tag")
    r = hand_test(**kw)
    k, m = r["keep"], r["mulligan"]
    out = {"tag": tag, "hand_lands": " ".join(kw.get("lands", ("G", "G", "G"))),
           "hand_cards": " ".join(str(c) if isinstance(c, str) else f"{c[1]}{c[2]}"
                                  for c in kw.get("cards") or []),
           "deck_avg": r["deck_avg"], "deck_lands": r["deck_lands"], "duals": r["duals"],
           "split": " ".join(str(x) for x in kw.get("split") or []),
           "ramp": r["ramp"], "draw": r["draw"], "commander": r["commander"],
           "free_used": int(r["already_mulled"])}
    for side, d in (("keep", k), ("mull", m)):
        for key in KEYS + PER_TURN:
            out[f"{side}_{key}"] = round(d[key], 4)
    for t in range(1, TURNS + 1):
        out[f"gap_t{t}"] = round(k[f"spent_t{t}"] - m[f"spent_t{t}"], 4)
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
    g = ap.parse_args().games
    os.makedirs(DATA, exist_ok=True)
    # Base deck: green-blue, 36 lands (15 Forest, 15 Island, 6 that make both),
    # 8 ramp (green), 10 draw (blue), typical curve (average 3.17), 4-mana
    # commander costing one green and one blue.
    base = dict(games=g)
    both = (False, True)

    def tag(s, u):
        return s + (", free used" if u else "")

    jobs = {}
    # 1. The hand: three Forests and four random cards (no blue source),
    #    and the same with three Islands. Plus a normal hand for comparison.
    jobs["1_the_hand.csv"] = [
        dict(tag=tag(name, u), lands=lands, already_mulled=u, **base)
        for u in both for name, lands in (("3 Forest", ("G", "G", "G")),
                                          ("3 Island", ("U", "U", "U")),
                                          ("2 Forest 1 Island", ("G", "G", "U")))]
    # 2. Lands in the hand, 2 to 5, all Forests.
    jobs["2_land_count.csv"] = [
        dict(tag=tag(f"{n} Forest", u), lands=("G",) * n, already_mulled=u, **base)
        for u in both for n in (2, 3, 4, 5)]
    # 3. How many of the four cards you can cast with Forests.
    jobs["3_castable.csv"] = [
        dict(tag=tag(f"{k} castable", u), cards=cards(*(["on"] * k + ["off"] * (4 - k))),
             already_mulled=u, **base) for u in both for k in range(5)]
    # 4. A card in hand that finds or makes blue.
    fixers = [("rock", ("rock",)), ("Rampant Growth", ("growth",)),
              ("Cultivate", ("cultivate",)), ("Sol Ring", ("sol",))]
    jobs["4_fixers.csv"] = [
        dict(tag=tag(name, u), cards=cards(*c), already_mulled=u, **base)
        for u in both for name, c in fixers]
    # 5. Fixing in the deck: lands that make both colors.
    jobs["5_duals.csv"] = [
        dict(tag=tag(f"{d} duals", u), duals=d, already_mulled=u, **base)
        for u in both for d in (0, 3, 6, 10, 15)]
    # 6. Main color vs splash: a deck that's two thirds green, missing the
    #    splash (blue) or missing the main color (green).
    jobs["6_splash.csv"] = [
        dict(tag=tag(name, u), lands=lands, split=sp, already_mulled=u, **base)
        for u in both for name, lands, sp in (
            ("missing splash", ("G", "G", "G"), (2, 1)),
            ("missing main", ("U", "U", "U"), (2, 1)),
            ("missing half", ("G", "G", "G"), (1, 1)))]

    flat = [(name, kw) for name, lst in jobs.items() for kw in lst]
    with Pool() as pool:
        res = pool.map(run, [dict(kw) for _, kw in flat], chunksize=1)
    for name in jobs:
        write(name, [r for (n, _), r in zip(flat, res) if n == name])


if __name__ == "__main__":
    main()
