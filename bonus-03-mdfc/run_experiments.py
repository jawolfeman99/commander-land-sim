#!/usr/bin/env python3
"""
Runs every experiment for bonus video 3 and writes data/*.csv.
    python3 run_experiments.py               # 40,000 games per deck
    python3 run_experiments.py --games 5000  # quick draft
Only needs the Python standard library.
"""
import argparse
import csv
import os
from multiprocessing import Pool

from mdfc import TURNS, deck_test

HERE = os.path.dirname(os.path.abspath(__file__))
DATA = os.path.join(HERE, "data")
KEYS = ["mdfc_land", "mdfc_spell", "missed_t1_t4", "missed_t1_t6", "missed_t1_t8",
        "cmdr_by_t4", "cmdr_by_t5", "cmdr_turn", "spent_t1_t6", "spent_t1_t8", "spent_t1_t10",
        "spent_t1_t12", "cast_t1_t6", "cast_t1_t10", "cast_t1_t12", "empty_t8", "empty_t10",
        "lands_t8", "lands_t12", "mulls"] + \
       [f"lands_ok_t{t}" for t in range(1, 9)] + \
       [f"spent_t{t}" for t in range(1, TURNS + 1)]


def run(kw):
    tag = kw.pop("tag")
    r = deck_test(**kw)
    out = {"tag": tag}
    for k in ("lands", "mdfcs", "mv", "tapped", "land_until", "keep_as_land", "smart",
              "commander", "deck_avg", "games"):
        out[k] = int(r[k]) if isinstance(r[k], bool) else r[k]
    for k in KEYS:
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
    g = ap.parse_args().games
    os.makedirs(DATA, exist_ok=True)
    # Base: the mana curve video's deck (36 lands, 8 ramp in the typical mix,
    # 10 draw, 4-mana commander). MDFCs have a 3-mana spell side, are played
    # as lands until you have 6 lands, and count as lands for mulligans.
    base = dict(games=g)
    side = {True: "tapped", False: "untapped"}
    jobs = {}
    # 1. Swap 0-10 of the 36 basics for MDFCs (counting them as lands).
    jobs["1_swap.csv"] = [dict(tag=f"{k} {side[tp]}", lands=36 - k, mdfcs=k, tapped=tp, **base)
                          for tp in (True, False) for k in range(11)]
    # 2. Plain basics, 26 to 44 lands, the yardstick: how many basics is an
    #    MDFC deck worth?
    jobs["2_basics.csv"] = [dict(tag=f"{n} lands", lands=n, **base) for n in range(26, 45)]
    # 3. Keep all 36 basics and add 0-8 MDFCs in spell slots (counting them as
    #    spells).
    jobs["3_add.csv"] = [dict(tag=f"36 + {k} {side[tp]}", lands=36, mdfcs=k, tapped=tp, **base)
                         for tp in (True, False) for k in (0, 2, 4, 6, 8)]
    # 4. When to stop playing MDFCs as lands: 4 and 10 swapped, tapped and
    #    untapped, land as long as you have fewer than N lands.
    jobs["4_land_until.csv"] = [
        dict(tag=f"{k} {side[tp]}, until {lu}", lands=36 - k, mdfcs=k, tapped=tp,
             land_until=lu, **base)
        for k in (4, 10) for tp in (True, False) for lu in (3, 4, 5, 6, 7, 8, 9, 99)]
    # 5. Size of the spell side, 4 swapped (tapped).
    jobs["5_spell_side.csv"] = [dict(tag=f"spell side {mv}", lands=32, mdfcs=4, mv=mv, **base)
                                for mv in (1, 2, 3, 4, 5, 6, 7)]
    # 6. Mulligans: count MDFCs as lands or as spells when you decide to keep.
    #    And the smart play (tapped MDFC as your land on a turn it costs nothing)
    #    against always playing a basic first.
    jobs["6_play.csv"] = [
        dict(tag=f"{k} tapped, {name}", lands=36 - k, mdfcs=k, **kw, **base)
        for k in (4, 10)
        for name, kw in (("normal", {}), ("keep as spell", dict(keep_as_land=False)),
                         ("basic first", dict(smart=False)))]

    flat = [(name, kw) for name, lst in jobs.items() for kw in lst]
    with Pool() as pool:
        res = pool.map(run, [kw for _, kw in flat])
    for name in jobs:
        write(name, [r for (n, _), r in zip(flat, res) if n == name])


if __name__ == "__main__":
    main()
