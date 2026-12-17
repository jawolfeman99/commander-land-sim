#!/usr/bin/env python3
"""
Runs every experiment for the card draw episode and writes data/*.csv.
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

from draw import DRAWS, TURNS, deck_test, draw_mix, ramp_mix

HERE = os.path.dirname(os.path.abspath(__file__))
DATA = os.path.join(HERE, "data")
DECK = ["lands", "ramp", "draw"] + list(DRAWS) + ["commander"]
KEYS = ["cmdr_turn", "spent_t1_t6", "spent_t1_t8", "spent_t1_t10", "spent_t1_t12",
        "wasted_t1_t12", "drawn_t1_t12", "discards_t1_t12", "missed_t1_t6",
        "empty_t8", "empty_t12", "mulls"]
PER_TURN = [f"spent_t{t}" for t in range(1, TURNS + 1)]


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


def only(**k):
    mix = {x: 0 for x in DRAWS}
    mix.update(k)
    return mix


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
    # Base deck: 36 lands, 8 ramp (the ramp video's rule for a 4-mana
    # commander), 4-mana commander.
    base = dict(lands=36, ramp=ramp_mix(8), games=g)
    jobs = {}
    # 1. How much draw: 0-24 cards of a typical mix.
    jobs["1_draw_sweep.csv"] = [dict(tag="sweep", draw=draw_mix(n), **base)
                                for n in range(0, 25)]
    # 2. Ten slots of one kind of draw, against no draw and the typical mix.
    jobs["2_draw_kinds.csv"] = [
        dict(tag=t, draw=d, **base) for t, d in [
            ("no draw", only()),
            ("10 cantrips", only(cantrip=10)),
            ("10 draw twos", only(draw2=10)),
            ("10 draw threes", only(draw3=10)),
            ("10 engines", only(engine=10)),
            ("10 value creatures", only(value=10)),
            ("typical mix", draw_mix(10)),
            ("1 engine", only(engine=1)),
            ("3 engines", only(engine=3)),
        ]]
    # 3. Ramp and draw together.
    jobs["3_ramp_vs_draw.csv"] = [
        dict(tag="grid", lands=36, ramp=ramp_mix(r), draw=draw_mix(d), games=g)
        for r in range(0, 21, 2) for d in range(0, 25, 2)]
    # 4. Engine in your opening hand: cast it right away, or hold it until
    #    your other spells are out. Typical 10 draw.
    jobs["4_engine_timing.csv"] = [
        dict(tag=t, draw=draw_mix(10), engine_early=e, hand=h, **base)
        for t, e, h in (("engine in hand, cast now", True, "engine"),
                        ("engine in hand, cast later", False, "engine"),
                        ("deck, engines cast now", True, None),
                        ("deck, engines cast later", False, None))]

    flat = [(name, kw) for name, lst in jobs.items() for kw in lst]
    with Pool() as pool:
        res = pool.map(run, [dict(kw, random_search=a.random_search) for _, kw in flat])
    for name in jobs:
        write(name, [r for (n, _), r in zip(flat, res) if n == name])


if __name__ == "__main__":
    main()
