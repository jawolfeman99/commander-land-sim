#!/usr/bin/env python3
"""
Runs every experiment for bonus video 1 and writes data/*.csv.
    python3 run_experiments.py               # 40,000 games each
    python3 run_experiments.py --games 5000  # quick draft
    python3 run_experiments.py --random-search --out data_random_search
                                             # land searches take a random basic
Only needs the Python standard library.
"""
import argparse
import csv
import os
from multiprocessing import Pool

from t3cmdr import deck_test, ramp_custom

HERE = os.path.dirname(os.path.abspath(__file__))
DATA = os.path.join(HERE, "data")
KEYS = ["cmdr_turn", "cmdr_by_t3", "cmdr_by_t4", "cmdr_by_t5", "cmdr_by_t6", "fast_hand",
        "spent_t1_t8", "spent_t1_t10", "cast_t1_t10", "no_spell_t1_t4", "mulls"] + \
       [f"lands_ok_t{t}" for t in range(1, 7)] + [f"mana_ok_t{t}" for t in range(1, 7)]


def run(kw):
    tag = kw.pop("tag")
    r = deck_test(**kw)
    out = {"tag": tag}
    for k in ("lands", "commander", "hunt", "avg", "ramp", "n_sol", "n_dork", "n_rock",
              "n_growth", "n_cultivate"):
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
    ap.add_argument("--random-search", action="store_true",
                    help="land searches take a random basic, not the next one")
    ap.add_argument("--out", default="data", help="output folder (default data)")
    a = ap.parse_args()
    g = a.games
    global DATA
    DATA = os.path.join(HERE, a.out)
    os.makedirs(DATA, exist_ok=True)
    base = dict(games=g, random_search=a.random_search)
    jobs = {}
    # 1. The typical deck (36 lands, 8 ramp, 10 draw, average 3.17), commanders 3-7.
    jobs["1_typical.csv"] = [dict(base, tag=f"cmdr{c}", commander=c) for c in range(3, 8)]
    # 2. More ramp in the earlier videos' typical mix (mostly 2-mana rocks).
    jobs["2_more_ramp.csv"] = [dict(base, tag=f"ramp{n}", ramp=n) for n in range(4, 25, 2)]
    # 3. Same 14 ramp, swap 2-mana rocks for 1-mana dorks. Sol Ring always in.
    jobs["3_dorks.csv"] = [dict(base, tag=f"dorks{d}", ramp=ramp_custom(1, d, 13 - d))
                           for d in range(0, 14)]
    # 4. Hunting: spend the free mulligan on any seven without a turn 3 start.
    builds = {"typical8": 8, "typical16": 16,
              "dorks6": ramp_custom(1, 6, 5), "dorks10": ramp_custom(1, 10, 3),
              "dorks14": ramp_custom(1, 14, 3), "dorks20": ramp_custom(1, 20, 3)}
    jobs["4_hunt.csv"] = [dict(base, tag=f"{name}_{'hunt' if h else 'normal'}", ramp=rm, hunt=h)
                          for name, rm in builds.items() for h in (False, True)]
    # 5. Is Sol Ring doing the work? The dork builds without it.
    jobs["5_no_sol.csv"] = [dict(base, tag=f"{name}_nosol", ramp=dict(rm, sol=0))
                            for name, rm in builds.items() if isinstance(rm, dict)]
    # 6. Hitting your land drops on time, by land count (8 ramp, 4-mana commander).
    jobs["6_land_drops.csv"] = [dict(base, tag=f"lands{n}", lands=n, commander=4)
                                for n in range(32, 43)]
    with Pool() as p:
        for name, js in jobs.items():
            write(name, p.map(run, js))


if __name__ == "__main__":
    main()
