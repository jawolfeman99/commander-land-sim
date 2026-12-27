#!/usr/bin/env python3
"""
Runs the head-to-head tests for the curve shape episode and writes data/3 to 6.
random_curves.py and find_best.py (the search) write data/1 and 2.
    python3 run_experiments.py               # about 8 minutes on 4 cores
    python3 run_experiments.py --games 5000  # quick draft
Only needs the Python standard library.
"""
import argparse
import csv
import os
from multiprocessing import Pool

from shape import ENDS, HERE, SLOTS, deck_test, fill, spell_avg, typical

DATA = os.path.join(HERE, "data")
KEYS = ([f"{k}_{T}" for k in ("spent", "early", "cast", "unused") for T in ENDS]
        + [f"by_t{t}" for t in range(1, 13)] + ["slow", "cmdr_turn"])

# Five shapes with the same average: 45 spells, 162 mana in total.
SAME_AVG = {
    "typical": typical(),
    "no 4-drops": (4, 10, 14, 0, 10, 4, 2, 1),
    "no 1-drops": (0, 14, 11, 8, 6, 4, 1, 1),
    "all middle": (0, 0, 24, 15, 6, 0, 0, 0),
    "all ends": (14, 12, 0, 0, 0, 10, 8, 1),
}
# About the same number of cards in every slot, to test emptying one of them.
FLAT = (5, 6, 6, 6, 6, 6, 6, 4)
# The recommended curve for a 4-mana commander: what find_best.py finds for mana
# by turn 8 when it aims for slow starts in at most 8% of games. Played for real
# it has 8.9%, the same as the typical curve with an average 0.35 lower.
BEST = (6, 9, 6, 0, 9, 8, 7, 0)


def without(curve, mv):
    """Empty one slot: half its cards go one slot down, half one slot up, so
    the average stays the same."""
    c = list(curve)
    half = c[mv - 1] // 2
    c[mv - 2] += half
    c[mv] += half
    c[mv - 1] = 0
    return tuple(c)


def more(curve, mv, n=5):
    c = list(fill(curve, sum(curve) - n))
    c[mv - 1] += n
    return tuple(c)


def run(kw):
    kw = dict(kw)
    tag = kw.pop("tag")
    return tag, deck_test(**kw)


def write(name, res):
    with open(os.path.join(DATA, name), "w", newline="") as f:
        w = csv.writer(f)
        w.writerow(["tag", "commander", "lands", "ramp", "draw", "fit"]
                   + [f"mv{i}" for i in SLOTS] + ["spell_avg", "deck_avg", "games"] + KEYS)
        for tag, r in res:
            w.writerow([tag, r["commander"], r["lands"], r["ramp"], r["draw"], r["fit"],
                        *r["curve"], round(spell_avg(r["curve"]), 3), r["deck_avg"], r["games"]]
                       + [round(r[k], 4) for k in KEYS])
    print("wrote", name, flush=True)


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--games", type=int, default=40000)
    ap.add_argument("--only", default=None, help="run one file, e.g. 3_same_average.csv")
    a = ap.parse_args()
    g = a.games
    os.makedirs(DATA, exist_ok=True)
    jobs = {}
    # 3. Same average, five shapes.
    jobs["3_same_average.csv"] = [dict(tag=t, curve=c, games=g) for t, c in SAME_AVG.items()]
    # 4. Empty one slot of a flat curve, for each commander cost. Small
    #    differences, so three times the games.
    jobs["4_empty_slot.csv"] = [
        dict(tag=f"no {mv}-drops" if mv else "flat", commander=cmdr, games=3 * g,
             curve=without(FLAT, mv) if mv else FLAT)
        for cmdr in (3, 4, 5, 6) for mv in (0, 2, 3, 4, 5, 6, 7)]
    # The same for the 4-mana commander when it gets removed once.
    jobs["4_empty_slot.csv"] += [
        dict(tag=f"no {mv}-drops, removed" if mv else "flat, removed", commander=4, removed=True,
             games=3 * g, curve=without(FLAT, mv) if mv else FLAT)
        for mv in (0, 3, 4, 5, 6)]
    # 5. Five more cards in one slot, five fewer spread over the rest.
    jobs["5_one_slot.csv"] = [
        dict(tag=f"+5 {mv}-drops" if mv else "typical", games=2 * g,
             curve=more(typical(), mv) if mv else typical())
        for mv in range(0, 9)]
    # 6. The recommended curve against typical curves at every average, and in
    #    other decks and with the old play rule.
    jobs["6_recommended.csv"] = (
        [dict(tag=f"typical {x / 10:.1f}", curve=typical(x / 10), games=g) for x in range(26, 46, 2)]
        + [dict(tag="recommended", curve=BEST, games=g),
           dict(tag="same average, usual shape", curve=typical(3.56), games=g)])
    for label, kw in (("38 lands", dict(lands=38)), ("4 ramp", dict(ramp=4)),
                      ("12 ramp", dict(ramp=12)), ("old play rule", dict(fit="biggest")),
                      ("commander removed", dict(removed=True))):
        n = 99 - kw.get("lands", 36) - kw.get("ramp", 8) - 10
        jobs["6_recommended.csv"] += [
            dict(tag=f"{who}, {label}", curve=fill(c, n), games=g, **kw)
            for who, c in (("typical", typical()), ("recommended", BEST))]
    with Pool() as pool:
        for name, js in jobs.items():
            if a.only and name != a.only:
                continue
            write(name, pool.map(run, js, chunksize=1))


if __name__ == "__main__":
    main()
