#!/usr/bin/env python3
"""
Runs every experiment for bonus video 2 and writes data/*.csv.
    python3 run_experiments.py               # 40,000 games per deck
    python3 run_experiments.py --games 5000  # quick draft
Only needs the Python standard library.
"""
import argparse
import csv
import os
from multiprocessing import Pool

from fastmana import KINDS, TURNS, deck_test, hand_test

HERE = os.path.dirname(os.path.abspath(__file__))
DATA = os.path.join(HERE, "data")
KEYS = [f"cmdr_by_t{t}" for t in (2, 3, 4, 5, 6)] + \
       ["cmdr_turn"] + [f"cmdr_back_by_t{t}" for t in (5, 6, 7, 8)] + \
       ["missed_t1_t6", "spent_t1_t6", "spent_t1_t8", "spent_t1_t10", "spent_t1_t12",
        "cast_t1_t6", "cast_t1_t10", "empty_t8", "empty_t10", "mulls", "mox_played",
        "rituals_cast"] + \
       [f"mana_t{t}" for t in range(1, TURNS + 1)] + \
       [f"spent_t{t}" for t in range(1, TURNS + 1)]
# One of each Mox you can play in Commander, and a mixed set of rituals.
FOUR_MOXES = {"chrome": 1, "diamond": 1, "amber": 1, "mox": 1}
FOUR_RITUALS = {"petal": 1, "ritual": 2, "song": 1}


def run(kw):
    tag = kw.pop("tag")
    if "cards" in kw:
        r = hand_test(**kw)
        k, m = r["keep"], r["mulligan"]
        out = {"tag": tag, "hand_lands": r["lands"], "cards": " ".join(r["cards"]),
               "already_mulled": int(r["already_mulled"]), "games": r["games"]}
        for key in KEYS:
            out[f"keep_{key}"], out[f"mull_{key}"] = round(k[key], 4), round(m[key], 4)
        return out
    r = deck_test(**kw)
    out = {"tag": tag}
    for k in ("lands", "added", "cut_rocks", "commander", "deck_avg", "games"):
        out[k] = r[k]
    out["cmdr_removed"] = int(r.get("cmdr_removed", False))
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
    ap.add_argument("--only", help="run one experiment, by the start of its file name")
    a = ap.parse_args()
    g = a.games
    os.makedirs(DATA, exist_ok=True)
    # Base: 36 lands, 8 ramp in the typical mix (3 of them 2-mana rocks),
    # 10 draw, 4-mana commander.
    base = dict(games=g)
    jobs = {}
    # 1. Cut 0-4 lands for each kind of card, or for plain spells.
    jobs["1_cut_lands.csv"] = [dict(tag="base", **base)] + [
        dict(tag=f"{n} {k}", cut_lands=n, add={} if k == "spell" else {k: n}, **base)
        for k in ("spell",) + KINDS for n in range(1, 5)]
    # 2. How many lands can you cut once you own four of them? 28-36 lands
    #    plus the same four cards.
    jobs["2_land_count.csv"] = [
        dict(tag=f"{name} {n}", cut_lands=36 - n, add=add, **base)
        for name, add in (("nothing", {}), ("rock", {"rock": 4}), ("mox", {"mox": 4}),
                          ("chrome", {"chrome": 4}), ("ritual", {"ritual": 4}))
        for n in (28, 30, 32, 34, 36)]
    # 3. The other slot: keep all 36 lands and swap the 3 rocks instead.
    jobs["3_swap_rocks.csv"] = [
        dict(tag=k, cut_rocks=3, add={} if k == "spell" else {k: 3}, **base)
        for k in ("spell",) + tuple(k for k in KINDS if k != "rock")]
    # 4. Your commander gets removed once, 4 lands cut.
    jobs["4_removed.csv"] = [dict(tag="base", cmdr_removed=True, **base)] + [
        dict(tag=k, cut_lands=4, add={} if k == "spell" else {k: 4}, cmdr_removed=True, **base)
        for k in ("spell",) + KINDS]
    # 5. Cheaper and more expensive commanders, 4 lands cut.
    jobs["5_commander.csv"] = [
        dict(tag=f"{mv} {k}", commander=mv, cut_lands=0 if k == "base" else 4,
             add={} if k in ("base", "spell") else {k: 4}, **base)
        for mv in (3, 6) for k in ("base", "spell", "rock", "mox", "chrome", "ritual")]
    # 6. Real packages: one of each Mox, and four mixed rituals.
    jobs["6_packages.csv"] = [
        dict(tag=f"{name}, cut {c} lands", cut_lands=c, add=add, **base)
        for name, add in (("moxes", FOUR_MOXES), ("rituals", FOUR_RITUALS)) for c in (0, 2, 4)] + [
        dict(tag=f"{name}, cut 3 rocks", cut_rocks=3, add=add, **base)
        for name, add in (("moxes", FOUR_MOXES), ("rituals", FOUR_RITUALS))]
    # 7. Opening hands: 1 or 2 lands plus one named card and random others.
    jobs["7_hands.csv"] = [
        dict(tag=f"{n} lands + {k}", lands=n, cards=[] if k == "random" else [k], **base)
        for n in (1, 2) for k in ("random",) + KINDS] + [
        dict(tag="3 lands + random", lands=3, cards=[], **base)]

    if a.only:
        jobs = {n: j for n, j in jobs.items() if n.startswith(a.only)}
    flat = [(name, kw) for name, lst in jobs.items() for kw in lst]
    with Pool() as pool:
        res = pool.map(run, [kw for _, kw in flat], chunksize=1)
    for name in jobs:
        write(name, [r for (n, _), r in zip(flat, res) if n == name])


if __name__ == "__main__":
    main()
