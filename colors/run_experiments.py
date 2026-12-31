#!/usr/bin/env python3
"""
Runs every experiment for the lands-in-2-to-5-colors episode and writes
data/*.csv.
    python3 run_experiments.py               # 40,000 games per deck
    python3 run_experiments.py --games 5000  # quick draft
    python3 run_experiments.py --cap-pips --out data_cap_pips   # see one_mana_card_check.md
Only needs the Python standard library.
"""
import argparse
import csv
import os
from multiprocessing import Pool

from fixing import deck_test

HERE = os.path.dirname(os.path.abspath(__file__))
DATA = os.path.join(HERE, "data")
COLORS = {1: "G", 2: "GU", 3: "GUR", 4: "GURW", 5: "WUBRG"}
KEYS = ["spent_t1_t4", "spent_t1_t6", "spent_t1_t8", "spent_t1_t10", "spent_t1_t12",
        "cast_t1_t8", "cmdr_turn"] + [f"cmdr_by_t{t}" for t in range(3, 11)] + [
        "colors_turn", "colors_by_t2", "colors_by_t3", "colors_by_t4", "colors_by_t5",
        "colors_by_t6", "colors_by_t8", "color_stuck_t3", "color_stuck_t4", "color_stuck_t5",
        "color_stuck_t6", "green_t2", "each_t2", "each_t3", "each2_t4", "missed_t1_t6",
        "mulls"]


def run(kw):
    tag = kw.pop("tag")
    r = deck_test(**kw)
    out = {"tag": tag, "colors": r["colors"], "n_colors": len(r["colors"]),
           "lands": r["lands"], "tower": r["tower"], "duals": r["duals"],
           "tapped_duals": r["tapped_duals"], "pips": r["pips"], "ramp": r["ramp"],
           "rocks_for_lands": r["rocks_for_lands"], "draw": r["draw"],
           "commander": r["commander"], "deck_avg": r["avg"], "games": r["games"]}
    for k in KEYS:
        out[k] = round(r[k], 4)
    return out


def write(folder, name, rows):
    with open(os.path.join(folder, name), "w", newline="") as f:
        w = csv.DictWriter(f, fieldnames=list(rows[0]))
        w.writeheader()
        w.writerows(rows)
    print("wrote", name, flush=True)


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--games", type=int, default=40000)
    ap.add_argument("--only", default=None, help="run one file, e.g. 2_duals.csv")
    ap.add_argument("--cap-pips", action="store_true",
                    help="two-color cards that cost 1 need one pip, not two (off: as in the video)")
    ap.add_argument("--out", default=DATA, help="folder for the CSVs (default data/)")
    g = ap.parse_args()
    games, only = g.games, g.only
    if g.cap_pips and os.path.realpath(g.out) == os.path.realpath(DATA):
        ap.error("--cap-pips needs its own --out folder; data/ holds the video's numbers")
    os.makedirs(g.out, exist_ok=True)
    # Base deck: 36 lands (basics split evenly plus one Command Tower),
    # 8 ramp (green), 10 draw (blue), typical curve (average 3.17), a 5-mana
    # commander needing one pip of each of its colors, "normal" pips.
    base = dict(games=games)
    if g.cap_pips:
        base["cap_pips"] = True
    jobs = {}
    # 1. The color tax, and does the land count change with colors?
    jobs["1_lands_by_colors.csv"] = [
        dict(tag=f"{n} colors, {L} lands", colors=COLORS[n], lands=L, **base)
        for n in range(1, 6) for L in range(33, 43)]
    # 2. Untapped duals (two colors each) in place of basics.
    jobs["2_duals.csv"] = [
        dict(tag=f"{n} colors, {d} duals", colors=COLORS[n], duals=d, **base)
        for n in range(2, 6) for d in range(0, 25, 2)]
    # 3. Lands that make every color (Command Tower, Exotic Orchard, City of
    #    Brass) in four and five colors, with and without 10 duals.
    jobs["3_towers.csv"] = [
        dict(tag=f"{n} colors, {t} towers, {d} duals", colors=COLORS[n], tower=t, duals=d, **base)
        for n in (4, 5) for d in (0, 10) for t in (1, 2, 4, 6, 8, 10, 12)]
    # 4. Pips: one pip, normal, CC, CCC, by how many duals you run.
    jobs["4_pips.csv"] = [
        dict(tag=f"{n} colors, pips {p}, {d} duals", colors=COLORS[n], pips=p, duals=d, **base)
        for n in (1, 2, 3) for p in ("single", "normal", "CC", "CCC")
        for d in ((0,) if n == 1 else (0, 6, 12, 18, 24))]
    # 5. Tapped duals vs basics (the budget mana base), colors on.
    jobs["5_tapped_duals.csv"] = [
        dict(tag=f"{n} colors, {d} tapped duals", colors=COLORS[n], tapped_duals=d, **base)
        for n in range(2, 6) for d in range(0, 25, 2)]
    # 6. Rocks vs lands one for one: cut basics for Arcane Signets.
    jobs["6_rocks_for_lands.csv"] = [
        dict(tag=f"{n} colors, {r} rocks for lands", colors=COLORS[n], rocks_for_lands=r, **base)
        for n in range(1, 6) for r in range(0, 9, 2)]
    # 7. A 9-mana five-color commander (The Ur-Dragon style): ramp and fixing.
    fixing = {"budget": dict(tower=1), "some": dict(tower=4, duals=10),
              "lots": dict(tower=8, duals=20)}
    jobs["7_ur_dragon.csv"] = [
        dict(tag=f"9-drop, {name} fixing, {r} ramp, {L} lands", colors="WUBRG", commander=9,
             ramp=r, lands=L, **f, **base)
        for name, f in fixing.items() for r in range(8, 25, 2) for L in (36, 38)]
    with Pool() as pool:
        for name, js in jobs.items():
            if only and name != only:
                continue
            rows = pool.map(run, js, chunksize=1)
            write(g.out, name, rows)


if __name__ == "__main__":
    main()
