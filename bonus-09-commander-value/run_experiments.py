#!/usr/bin/env python3
"""
Runs every experiment for bonus video 9 and writes data/*.csv.
    python3 run_experiments.py               # 40,000 games per deck
    python3 run_experiments.py --games 5000  # quick draft
    python3 run_experiments.py --only 1      # one experiment
Only needs the Python standard library.
"""
import argparse
import csv
import os
from multiprocessing import Pool

from cmdrvalue import TURNS, deck_test

HERE = os.path.dirname(os.path.abspath(__file__))
DATA = os.path.join(HERE, "data")
SETUP = ["makes", "draws", "cast_draws", "never", "removed", "commander", "lands", "added",
         "ramp", "draw", "deck_avg", "games"]
KEYS = [f"{k}_t1_t{T}" for k in ("spells", "spells_se", "spent", "cast", "wasted", "drawn", "discards")
        for T in (6, 8, 10, 12)] + \
       [f"cmdr_by_t{t}" for t in (2, 3, 4, 5, 6)] + \
       ["cmdr_turn", "cmdr_back_turn", "missed_t1_t6", "empty_t6", "empty_t8", "empty_t10", "mulls"] + \
       [f"spells_t{t}" for t in range(1, TURNS + 1)]

# What the commander does every turn: M = extra mana, D = extra cards.
FX = {"never": dict(never=True), "nothing": {}}
FX.update({f"M{n}": dict(makes=n) for n in range(1, 6)})
FX.update({f"D{n}": dict(draws=n) for n in range(1, 4)})
FX["M1D1"] = dict(makes=1, draws=1)
FX["cast"] = dict(cast_draws=1)


def run(kw):
    tag = kw.pop("tag")
    r = deck_test(**kw)
    return {"tag": tag, **{k: r[k] for k in SETUP}, **{k: round(r[k], 4) for k in KEYS}}


def write(name, rows):
    with open(os.path.join(DATA, name), "w", newline="") as f:
        w = csv.DictWriter(f, fieldnames=list(rows[0]))
        w.writeheader()
        w.writerows(rows)
    print("wrote", name, flush=True)


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--games", type=int, default=40000)
    ap.add_argument("--only", help="run one experiment, by the start of its file name")
    a = ap.parse_args()
    os.makedirs(DATA, exist_ok=True)
    jobs = {}
    # Base: 36 lands, 8 ramp, 10 draw, 4-mana commander.
    # 1. Same deck, different commander. Then the same with a player who
    #    looks for the best combination of spells every turn (fit="best").
    jobs["1_effects.csv"] = [dict(tag=k, **v) for k, v in FX.items()] + [
        dict(tag=f"{k} best fit", fit="best", **FX[k])
        for k in ("never", "nothing", "M1", "M2", "D1", "D2", "M1D1")]
    # 2. Cheap and expensive decks.
    jobs["2_curve.csv"] = [
        dict(tag=f"{avg} {k}", avg=avg, **FX[k]) for avg in (2.2, 2.6, 3.0, 3.4, 3.8, 4.2, 4.6)
        for k in ("never", "nothing", "M1", "M2", "M3", "D1", "D2", "M1D1")]
    # 3. 18 slots for ramp and draw. How do you split them?
    jobs["3_split.csv"] = [
        dict(tag=f"{r} {k}", ramp=r, draw=18 - r, **FX[k]) for r in range(0, 19, 2)
        for k in ("nothing", "M1", "M2", "D1", "D2")]
    # 4. Is the commander worth casting at all? By mana value.
    jobs["4_worth_it.csv"] = [dict(tag="never", never=True)] + [
        dict(tag=f"{mv} {k}", commander=mv, **FX[k]) for mv in (2, 3, 4, 5, 6)
        for k in ("nothing", "M1", "M2", "M3", "D1", "D2")]
    # 5. How much ramp do you want under a commander that is itself ramp?
    jobs["5_ramp_into.csv"] = [
        dict(tag=f"{mv} {r} {k}", commander=mv, ramp=r, **FX[k]) for mv in (3, 4, 5, 6)
        for r in (0, 4, 8, 12, 16) for k in ("nothing", "M1", "M2", "D1")]
    # 6. An opponent removes your commander once: right away, or two turns later.
    jobs["6_removed.csv"] = [
        dict(tag=f"{rem} {k}", removed=rem, **FX[k]) for rem in (0, 2)
        for k in ("nothing", "M1", "M2", "D1", "D2", "M1D1")]
    # 7. Dark Ritual in a land slot. What does the commander have to do?
    jobs["7_rituals.csv"] = [
        dict(tag=f"{mv} {name} {k}", commander=mv, cut_lands=cut, add=add, **FX[k])
        for mv in (3, 4, 6)
        for name, cut, add in (("lands", 0, {}), ("rituals", 4, {"ritual": 4}))
        for k in FX if k not in ("never", "cast")] + [
        dict(tag=f"4 {name} {k}", cut_lands=4, add=add, **FX[k])      # other cards in those slots
        for name, add in (("spells", {}), ("rocks", {"rock": 4}))
        for k in ("nothing", "M1", "M2", "M3", "D1", "D2", "M1D1")] + [
        dict(tag=f"4 {name} {k}, removed {rem}", cut_lands=cut, add=add, removed=rem, **FX[k])
        for rem in (0, 2) for name, cut, add in (("lands", 0, {}), ("rituals", 4, {"ritual": 4}))
        for k in ("M1", "D1")]

    if a.only:
        jobs = {n: j for n, j in jobs.items() if n.startswith(a.only)}
    with Pool() as pool:
        res = {n: pool.map_async(run, [dict(games=a.games, **kw) for kw in lst], chunksize=1)
               for n, lst in jobs.items()}
        for name, r in res.items():
            write(name, r.get())


if __name__ == "__main__":
    main()
