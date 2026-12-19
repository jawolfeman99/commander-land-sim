#!/usr/bin/env python3
"""
How many tapped lands is too many?

Monte Carlo goldfish sim for a 99-card Commander library. It uses the mana
curve episode's deck and play rules (../curve/curve.py). Same table rules as
every earlier video: London mulligan, first mulligan free, everyone draws on
turn 1. Games run 12 turns.

New here: some of your lands enter the battlefield tapped (guildgates, gain
lands, tri-lands, bounce lands). A tapped land counts as a land for your
mulligans, and it gives you mana from the next turn on.

When you hold both kinds of land, --play picks which one you play:
  smart           (default) play the tapped land unless the untapped one lets
                  you cast more this turn. The sim plays the turn out both
                  ways to check.
  tapped_first    always get the tapped land out of the way first
  untapped_first  always play the untapped land first

Every deck size is played with the same shuffles, so the only thing that
changes from one run to the next is which lands come in tapped.

    python3 tapped.py deck --tapped 8                  # 8 of your 36 lands tapped
    python3 tapped.py deck --tapped 8 --compare        # ... next to 0 tapped
    python3 tapped.py deck --tapped 12 --play tapped_first
    python3 tapped.py deck --tapped 8 --lands 38 --avg 3.6 --commander 5

Requires only the Python standard library.
"""
import argparse
import json
import os
import random
import sys

HERE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, os.path.join(HERE, "..", "curve"))
from curve import (TURNS, Tally, avg_mv, build_deck, curve_for, draw_mix,  # noqa: E402
                   mulligan, play, ramp_mix)

POLICIES = ("smart", "tapped_first", "untapped_first")


class TapTally(Tally):
    """The curve tally plus: commander out on curve, and mana on spells by
    turns 3, 4 and 5."""

    def game(self, r, mulls):
        super().game(r, mulls)
        self.add("cmdr_by_t4", r["cmdr_turn"] <= 4)
        self.add("cmdr_by_t5", r["cmdr_turn"] <= 5)
        for T in (3, 4, 5):
            self.add(f"spent_t1_t{T}", r["spent"][T - 1])
            self.add(f"cast_t1_t{T}", r["cast"][T - 1])


def deck_test(tapped=0, lands=36, ramp=8, draw=10, avg=None, commander=4,
              games=20000, seed=1, policy="smart", turns=TURNS, curve=None,
              random_search=False, cmdr_ability=None):
    """Whole games with the mulligan rule. tapped: how many of the lands
    enter tapped. Same seed, same shuffles for every value of tapped.
    curve: {mana value: count} for the other spells; it wins over avg.
    cmdr_ability: what your commander does once cast (see curve.play)."""
    rm, dm = ramp_mix(ramp), draw_mix(draw)
    if curve is None and avg is not None:
        curve = curve_for(avg, lands, rm, dm)
    deck = build_deck(lands, rm, dm, curve, tapped=tapped)
    rng = random.Random(seed)
    srng = random.Random(seed + 1_000_003) if random_search else None
    t = TapTally(turns, commander)
    for _ in range(games):
        h, lib, m = mulligan(deck, rng)
        t.game(play(h, lib, commander, turns, tap_policy=policy, search_rng=srng,
                    cmdr_ability=cmdr_ability, exact_lookahead=True), m)
    r = t.result()
    r.update({"tapped": tapped, "lands": lands, "ramp": ramp, "draw": draw, "avg": avg,
              "commander": commander, "policy": policy,
              "deck_avg": round(avg_mv(deck), 3)})
    return r


ROWS = [("Commander cast on turn", "cmdr_turn", "{:.2f}"),
        ("Commander out by turn 4", "cmdr_by_t4", "{:.1%}"),
        ("Commander out by turn 5", "cmdr_by_t5", "{:.1%}"),
        ("No spell cast in turns 1-4", "no_spell_t1_t4", "{:.1%}"),
        ("Mana on spells, turns 1-4", "spent_t1_t4", "{:.1f}"),
        ("Mana on spells, turns 1-6", "spent_t1_t6", "{:.1f}"),
        ("Mana on spells, turns 1-8", "spent_t1_t8", "{:.1f}"),
        ("Mana on spells, turns 1-10", "spent_t1_t10", "{:.1f}"),
        ("Mana on spells, turns 1-12", "spent_t1_t12", "{:.1f}")]


if __name__ == "__main__":
    ap = argparse.ArgumentParser(description=__doc__,
                                 formatter_class=argparse.RawDescriptionHelpFormatter)
    sub = ap.add_subparsers(dest="mode", required=True)
    d = sub.add_parser("deck", help="play whole games with one deck")
    d.add_argument("--tapped", type=int, default=8, help="lands that enter tapped (default 8)")
    d.add_argument("--compare", action="store_true",
                   help="also play the same deck with no tapped lands, same shuffles")
    d.add_argument("--play", choices=POLICIES, default="smart",
                   help="which land you play when you hold both kinds (default smart)")
    d.add_argument("--lands", type=int, default=36)
    d.add_argument("--ramp", type=int, default=8)
    d.add_argument("--draw", type=int, default=10)
    d.add_argument("--avg", type=float, default=None,
                   help="average mana value of your nonland cards (default: typical curve, 3.17)")
    d.add_argument("--commander", type=int, default=4)
    d.add_argument("--games", type=int, default=20000)
    d.add_argument("--seed", type=int, default=1)
    d.add_argument("--json", action="store_true")
    d.add_argument("--random-search", action="store_true",
                   help="land searches take a random basic (off by default to match the video)")
    a = ap.parse_args()
    kw = dict(lands=a.lands, ramp=a.ramp, draw=a.draw, avg=a.avg, commander=a.commander,
              games=a.games, seed=a.seed, policy=a.play, random_search=a.random_search)
    r = deck_test(a.tapped, **kw)
    base = deck_test(0, **kw) if a.compare else None
    if a.json:
        print(json.dumps({"tapped": r, "untapped": base} if base else r, indent=2))
        sys.exit()
    print(f"Deck: {a.lands} lands ({a.tapped} enter tapped), {a.ramp} ramp, {a.draw} draw, "
          f"average mana value {r['deck_avg']:.2f}, {a.commander}-mana commander.")
    print(f"{a.games:,} games. Land choice: {a.play}.\n")
    if base:
        print(f"{'':30}{f'{a.tapped} tapped':>10}{'0 tapped':>10}{'Change':>9}")
        for label, key, fmt in ROWS:
            ch = r[key] - base[key]
            cfmt = "{:+.1%}" if "%" in fmt else "{:+.2f}" if key == "cmdr_turn" else "{:+.1f}"
            print(f"{label:30}{fmt.format(r[key]):>10}{fmt.format(base[key]):>10}"
                  f"{cfmt.format(ch):>9}")
    else:
        for label, key, fmt in ROWS:
            print(f"{label:30}{fmt.format(r[key]):>10}")
