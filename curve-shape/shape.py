#!/usr/bin/env python3
"""
What's the best curve shape?

The mana curve episode only moved a deck's average mana value. This one sets
the whole curve: how many 1-drops, 2-drops, 3-drops and so on.

Monte Carlo goldfish sim for a 99-card Commander library. It uses the mana
curve episode's deck and play rules (../curve/curve.py). Same table rules as
every earlier video: London mulligan, first mulligan free, everyone draws on
turn 1. Games run 12 turns. Land searches take a random basic.

A curve is eight numbers: how many of your spells cost 1, 2, 3, 4, 5, 6, 7
and 8 or more. Ramp, card draw, lands and your commander are not in it. The
base deck has 36 lands, 8 ramp and 10 draw, which leaves 45 spells.

New play rule for this episode (fit="best" in curve.py): each turn you cast
the combination of spells that uses the most mana. The earlier videos cast
the biggest spell that fits, which wastes mana when a 4 and a 2 beat a 5.
--fit biggest gives you the old rule.

    python3 shape.py deck --curve 5 11 12 9 5 2 1 0
    python3 shape.py deck --curve 5 11 12 9 5 2 1 0 --commander 6
    python3 shape.py swap --curve 5 11 12 9 5 2 1 0      # which slot wants one more card?

Requires only the Python standard library.
"""
import argparse
import json
import os
import random
import sys

HERE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, os.path.join(HERE, "..", "curve"))
from curve import (SPELL, TURNS, avg_mv, build_deck, curve_for, draw_mix,  # noqa: E402
                   mulligan, play, ramp_mix)

SLOTS = range(1, 9)
ENDS = (6, 8, 10, 12)       # game lengths we score


def typical(avg=3.2, lands=36, ramp=8, draw=10):
    """The earlier videos' typical curve at this average, as eight numbers."""
    c = curve_for(avg, lands, ramp_mix(ramp), draw_mix(draw))
    return tuple(c.get(mv, 0) for mv in SLOTS)


def spell_avg(curve):
    return sum(mv * n for mv, n in zip(SLOTS, curve)) / sum(curve)


def fill(shares, n):
    """Whole cards per slot that add up to n, as close to the shares as possible."""
    tot = sum(shares)
    raw = [n * s / tot for s in shares]
    out = [int(x) for x in raw]
    order = sorted(range(len(raw)), key=lambda i: raw[i] - out[i], reverse=True)
    for i in order[:n - sum(out)]:
        out[i] += 1
    return tuple(out)


def deck_test(curve, lands=36, ramp=8, draw=10, commander=4, games=20000, seed=1,
              fit="best", removed=False):
    """Whole games with the mulligan rule. Per game length T:
      spent_T   mana spent on your commander and spells, turns 1 to T
      early_T   the same mana, but each mana counts once for every turn it has
                been on the table (a 2-drop on turn 2 is worth 14 by turn 8, on
                turn 8 it's worth 2). Rewards getting things out early.
      cast_T    spells cast, turns 1 to T (not your commander)
    slow: share of games with no spell cast in turns 1 to 4.
    unused_T: mana you had and didn't use, turns 1 to T.
    removed=True: an opponent removes your commander once, right after you cast
    it, and you pay 2 more to cast it again."""
    curve = tuple(curve)
    slots = 99 - lands - ramp - draw
    if len(curve) != 8 or min(curve) < 0:
        raise ValueError("a curve is eight numbers, for 1, 2, 3, 4, 5, 6, 7 and 8+")
    if sum(curve) != slots:
        raise ValueError(f"the curve has {sum(curve)} spells, but {lands} lands, {ramp} ramp "
                         f"and {draw} draw leave room for {slots}")
    deck = build_deck(lands, ramp_mix(ramp), draw_mix(draw),
                      {mv: n for mv, n in zip(SLOTS, curve) if n})
    rng, search = random.Random(seed), random.Random(seed + 1000)
    s = {}

    def add(k, v):
        s[k] = s.get(k, 0) + v
    for _ in range(games):
        hand, lib, _ = mulligan(deck, rng)
        r = play(hand, lib, commander, TURNS, search_rng=search, fit=fit,
                 cmdr_removed=removed)
        for T in ENDS:
            add(f"spent_{T}", r["spent"][T - 1])
            add(f"early_{T}", sum(r["spent"][:T]))
            add(f"cast_{T}", r["cast"][T - 1])
            add(f"unused_{T}", r["wasted"][T - 1])
        for t in range(TURNS):
            add(f"by_t{t + 1}", r["spent"][t])
        add("slow", r["cast"][3] == 0)
        add("cmdr_turn", r["cmdr_turn"])
    out = {k: v / games for k, v in s.items()}
    out.update(curve=curve, lands=lands, ramp=ramp, draw=draw, commander=commander,
               games=games, fit=fit, removed=removed, spell_avg=round(spell_avg(curve), 3),
               deck_avg=round(avg_mv(deck), 3))
    return out


def swap(curve, n=5, **kw):
    """What a slot is worth: add n cards at one mana value and take n away
    from the rest of the curve, evenly. Returns (mv, result) per slot, with
    the untouched deck first (mv None)."""
    total = sum(curve)
    rows = [(None, deck_test(curve, **kw))]
    for mv in SLOTS:
        rest = fill(curve, total - n)
        new = tuple(x + (n if i + 1 == mv else 0) for i, x in enumerate(rest))
        rows.append((mv, deck_test(new, **kw)))
    return rows


def main():
    ap = argparse.ArgumentParser(description=__doc__,
                                 formatter_class=argparse.RawDescriptionHelpFormatter)
    sub = ap.add_subparsers(dest="mode", required=True)
    for name, h in (("deck", "play whole games with one curve"),
                    ("swap", "add five cards to each slot in turn and compare")):
        p = sub.add_parser(name, help=h)
        p.add_argument("--curve", type=int, nargs=8, required=True,
                       metavar=("N1", "N2", "N3", "N4", "N5", "N6", "N7", "N8"),
                       help="how many spells cost 1, 2, 3, 4, 5, 6, 7 and 8+")
        p.add_argument("--lands", type=int, default=36)
        p.add_argument("--ramp", type=int, default=8)
        p.add_argument("--draw", type=int, default=10)
        p.add_argument("--commander", type=int, default=4, help="commander's mana value")
        p.add_argument("--games", type=int, default=20000)
        p.add_argument("--seed", type=int, default=1)
        p.add_argument("--fit", choices=("best", "biggest"), default="best")
        p.add_argument("--removed", action="store_true",
                       help="your commander is removed once, right after you cast it")
        p.add_argument("--json", action="store_true")
    a = ap.parse_args()
    kw = {k: getattr(a, k) for k in ("lands", "ramp", "draw", "commander", "games", "seed", "fit",
                                        "removed")}
    try:
        if a.mode == "swap":
            rows = swap(a.curve, **kw)
        else:
            rows = [(None, deck_test(a.curve, **kw))]
    except ValueError as e:
        ap.error(str(e))
    if a.json:
        print(json.dumps([dict(slot=mv, **r) for mv, r in rows], indent=2))
        return
    r = rows[0][1]
    print(f"Spells by mana value 1 to 8+: {' '.join(map(str, a.curve))}")
    print(f"Deck average mana value {r['deck_avg']:.2f} with ramp and draw. {a.lands} lands, "
          f"{a.ramp} ramp, {a.draw} draw, {a.commander}-mana commander. {a.games:,} games.\n")
    for T in ENDS:
        print(f"Mana on spells, turns 1-{T:<4}{r[f'spent_{T}']:6.1f}   "
              f"spells cast {r[f'cast_{T}']:4.1f}   unused mana {r[f'unused_{T}']:4.1f}")
    print(f"No spell cast in turns 1-4  {r['slow']:.1%}")
    if a.mode == "swap":
        print("\nFive more cards in one slot (five fewer spread over the rest), mana on spells:")
        print("slot   " + "".join(f"T1-{T:<6}" for T in ENDS))
        for mv, x in rows[1:]:
            print(f"{str(mv) + ('+' if mv == 8 else ''):<5}" +
                  "".join(f"{x[f'spent_{T}'] - r[f'spent_{T}']:+7.2f}  " for T in ENDS))


if __name__ == "__main__":
    main()
