#!/usr/bin/env python3
"""
Step 2 of the search for the best curve. Fits a smooth function to the random
curves in data/1_random_curves.csv (mana on spells and slow starts, from the
number of cards in each slot), climbs to the best curve, and then plays that
curve for real. Writes data/2_best_curves.csv.

Three searches per commander and game length:
  any       the best curve, full stop
  capped    the best curve with a slow start (no spell cast in turns 1 to 4)
            in at most 10% of games, about what the typical curve has
  same avg  the best and the worst curve with the typical curve's average

    pip install numpy
    python3 find_best.py                # about 5 minutes on 4 cores
    python3 find_best.py --games 5000   # quick draft
"""
import argparse
import csv
import os
from multiprocessing import Pool

import numpy as np

from shape import ENDS, HERE, SLOTS, deck_test, spell_avg, typical

DATA = os.path.join(HERE, "data")
MV = np.array(list(SLOTS))
SPELLS = 45
KEYS = ["spent_6", "spent_8", "spent_10", "spent_12", "early_8", "cast_8", "slow", "cmdr_turn"]


def features(curves):
    x = np.asarray(curves, float).reshape(-1, 8) / SPELLS
    pairs = [(i, j) for i in range(8) for j in range(i + 1, 8)]
    return np.column_stack([x] + [x[:, i] * x[:, j] for i, j in pairs]
                           + [x[:, i] * x[:, j] * (x[:, i] - x[:, j]) for i, j in pairs])


class Surface:
    """Predicts one result (like mana on spells by turn 8) for any curve."""
    def __init__(self, rows, key):
        c = np.array([[int(r[f"mv{i}"]) for i in SLOTS] for r in rows])
        y = np.array([float(r[key]) for r in rows])
        f, test = features(c), np.arange(len(y)) % 5 == 0
        b = np.linalg.lstsq(f[~test], y[~test], rcond=None)[0]
        self.error = float(np.std(y[test] - f[test] @ b))    # on curves it hasn't seen
        self.b = np.linalg.lstsq(f, y, rcond=None)[0]

    def __call__(self, curves):
        return features(curves) @ self.b


def moves(c, keep_avg):
    """Every curve one step away: move cards from slot to slot."""
    out = []
    pairs = [(i, j) for i in range(8) for j in range(8) if i != j]
    if keep_avg:          # two moves that cancel out
        for i, j in pairs:
            for k, m in pairs:
                if (j - i) + (m - k) == 0:
                    d = c.copy()
                    d[i] -= 1; d[j] += 1; d[k] -= 1; d[m] += 1
                    out.append(d)
    else:
        for i, j in pairs:
            for n in (1, 2, 4):
                d = c.copy()
                d[i] -= n; d[j] += n
                out.append(d)
    out = np.array(out)
    return out[out.min(axis=1) >= 0]


def climb(score, keep_avg=False, starts=12):
    best, top = None, -1e9
    for s in range(starts):
        rng = np.random.default_rng(s)
        if keep_avg:
            c = np.array(typical())
            for _ in range(60):
                o = moves(c, True)
                c = o[rng.integers(len(o))]
        else:
            c = rng.multinomial(SPELLS, np.ones(8) / 8)
        v = score(c)[0]
        while True:
            o = moves(c, keep_avg)
            w = score(o)
            if w.max() <= v + 1e-9:
                break
            c, v = o[w.argmax()], w.max()
        if v > top:
            best, top = c, v
    return tuple(int(x) for x in best)


def play_curve(job):
    tag, kw = job
    return tag, deck_test(**kw)


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--games", type=int, default=40000)
    games = ap.parse_args().games
    with open(os.path.join(DATA, "1_random_curves.csv")) as f:
        rows = list(csv.DictReader(f))
    jobs = []
    for cmdr in sorted({int(r["commander"]) for r in rows}):
        mine = [r for r in rows if int(r["commander"]) == cmdr]
        s = {k: Surface(mine, k) for k in [f"spent_{T}" for T in ENDS] + ["early_8", "slow"]}
        print(f"commander {cmdr}: typical miss on unseen curves " +
              ", ".join(f"{k} {v.error:.2f}" for k, v in s.items()))

        def add(goal, search, curve):
            jobs.append(((cmdr, goal, search), dict(curve=curve, commander=cmdr, games=games, seed=1)))

        def capped(key, cap):
            return climb(lambda c: s[key](c) - 200 * np.maximum(0, s["slow"](c) - cap))
        add("-", "typical", typical())
        for key in ("spent_6", "spent_8", "spent_10", "spent_12", "early_8"):
            add(key, "any", climb(s[key]))
            add(key, "capped", capped(key, 0.10))
        for key in ("spent_6", "spent_8", "spent_10"):
            add(key, "same avg, best", climb(s[key], keep_avg=True))
            add(key, "same avg, worst", climb(lambda c: -s[key](c), keep_avg=True))
        if cmdr == 4:         # the trade: slow starts against mana by turn 8
            for cap in (0.04, 0.06, 0.08, 0.12, 0.15, 0.20, 0.25):
                add("spent_8", f"slow <= {cap:.0%}", capped("spent_8", cap))
    with Pool() as pool:
        res = pool.map(play_curve, jobs, chunksize=1)
    with open(os.path.join(DATA, "2_best_curves.csv"), "w", newline="") as f:
        w = csv.writer(f)
        w.writerow(["commander", "goal", "search"] + [f"mv{i}" for i in SLOTS]
                   + ["spell_avg", "deck_avg", "games"] + KEYS)
        for (cmdr, goal, search), r in res:
            w.writerow([cmdr, goal, search, *r["curve"], round(spell_avg(r["curve"]), 3),
                        r["deck_avg"], r["games"]] + [round(r[k], 4) for k in KEYS])
    print("wrote 2_best_curves.csv")


if __name__ == "__main__":
    main()
