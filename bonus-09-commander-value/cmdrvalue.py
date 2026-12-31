#!/usr/bin/env python3
"""
Should your commander draw cards or make mana?

A viewer question on our turn 3 commander video. In every earlier video the
commander was a blank card that only cost mana. Here it does something: it
makes extra mana every turn, draws extra cards every turn, or both.

Monte Carlo goldfish sim for a 99-card Commander library. It uses the mana
curve episode's deck and play rules (../curve/curve.py). Same table rules as
every earlier video: London mulligan, first mulligan free, everyone draws on
turn 1. Games run 12 turns. Land searches take a random basic.

What the commander does (all of it in curve.py):
  --makes N      N extra mana every turn, from the turn after you cast it
                 (it has to untap first, like a mana dork)
  --draws N      N extra cards every turn, from the turn after you cast it
  --cast-draws N N cards whenever you cast a spell with your commander out
  --never        you never cast it: is the commander worth its mana at all?

Main measure: mana spent on the spells in your 99. Your commander's own cost,
ramp and card draw don't count, so a commander has to earn its mana back
before it shows up as a gain. "Mana on spells" in the earlier videos did
count the commander; that number is here too, as spent_*.

    python3 cmdrvalue.py deck --draws 1
    python3 cmdrvalue.py deck --makes 2 --commander 3 --ramp 10
    python3 cmdrvalue.py deck --makes 1 --draws 1 --removed 2
    python3 cmdrvalue.py deck --draws 2 --add ritual --cut-lands 1

Requires only the Python standard library.
"""
import argparse
import json
import os
import random
import sys

HERE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, os.path.join(HERE, "..", "curve"))
sys.path.insert(0, os.path.join(HERE, "..", "bonus-02-fast-mana"))
from curve import TURNS, avg_mv, curve_for, draw_mix, play, ramp_mix  # noqa: E402
from fastmana import KINDS, FastTally, make_deck, mulligan  # noqa: E402

NEVER = 99          # a commander this expensive never gets cast


class ValueTally(FastTally):
    """The fast mana tally plus mana on the 99's spells alone."""

    def game(self, r, mulls):
        super().game(r, mulls)
        for T in (6, 8, 10, 12):
            if T <= self.turns:
                v = r["spent"][T - 1] - r["cmdr_paid"][T - 1]
                self.add(f"spells_t1_t{T}", v)
                self.add(f"spells_sq_t1_t{T}", v * v)
        for t in range(1, self.turns + 1):
            self.add(f"spells_t{t}", r["spent"][t - 1] - r["cmdr_paid"][t - 1])


def deck_test(makes=0, draws=0, cast_draws=0, never=False, removed=None, cut_lands=0,
              add=None, cut_rocks=0, lands=36, ramp=8, draw=10, commander=4, avg=None,
              games=20000, seed=1, turns=TURNS, **how):
    """Whole games with the mulligan rule. removed: None, or how many turns
    after the first cast an opponent removes your commander (once). how: other
    play() options."""
    curve = curve_for(avg, lands, ramp_mix(ramp), draw_mix(draw)) if avg else None
    deck = make_deck(cut_lands, add, cut_rocks, lands, ramp, draw, curve)
    rng = random.Random(seed)
    srng = random.Random(seed + 1_000_003)
    t = ValueTally(turns, commander)
    for _ in range(games):
        h, lib, m = mulligan(deck, rng)
        t.game(play(h, lib, NEVER if never else commander, turns, search_rng=srng,
                    cmdr_mana=makes, cmdr_draw=draws, cmdr_cast_draw=cast_draws,
                    cmdr_removed=removed is not None, removed_after=removed or 0, **how), m)
    r = t.result()
    for T in (6, 8, 10, 12):
        if T <= turns:
            sq = r.pop(f"spells_sq_t1_t{T}")
            r[f"spells_se_t1_t{T}"] = ((sq - r[f"spells_t1_t{T}"] ** 2) / games) ** 0.5
    r.update({"makes": makes, "draws": draws, "cast_draws": cast_draws, "never": int(never),
              "removed": "" if removed is None else removed, "lands": lands - cut_lands,
              "added": sum((add or {}).values()), "ramp": ramp, "draw": draw,
              "commander": commander, "deck_avg": round(avg_mv(deck), 3)})
    return r


ROWS = [("Commander cast on turn", "cmdr_turn", "{:.2f}"),
        ("Mana on spells, turns 1-6", "spells_t1_t6", "{:.1f}"),
        ("Mana on spells, turns 1-8", "spells_t1_t8", "{:.1f}"),
        ("Mana on spells, turns 1-10", "spells_t1_t10", "{:.1f}"),
        ("Mana on spells, turns 1-12", "spells_t1_t12", "{:.1f}"),
        ("Spells cast, turns 1-10", "cast_t1_t10", "{:.1f}"),
        ("Mana left unused, turns 1-10", "wasted_t1_t10", "{:.1f}"),
        ("Cards drawn, turns 1-10", "drawn_t1_t10", "{:.1f}"),
        ("Cards discarded, turns 1-10", "discards_t1_t10", "{:.1f}"),
        ("Empty hand, end of turn 8", "empty_t8", "{:.1%}"),
        ("Missed land drops, turns 1-6", "missed_t1_t6", "{:.2f}")]


if __name__ == "__main__":
    ap = argparse.ArgumentParser(description=__doc__,
                                 formatter_class=argparse.RawDescriptionHelpFormatter)
    sub = ap.add_subparsers(dest="mode", required=True)
    d = sub.add_parser("deck", help="your commander next to one that does nothing")
    d.add_argument("--makes", type=int, default=0, help="extra mana every turn")
    d.add_argument("--draws", type=int, default=0, help="extra cards every turn")
    d.add_argument("--cast-draws", type=int, default=0, help="cards whenever you cast a spell")
    d.add_argument("--removed", type=int, metavar="TURNS",
                   help="someone removes your commander once, this many turns after you cast it")
    d.add_argument("--add", nargs="+", choices=KINDS, default=[], metavar="CARD",
                   help="rituals, Moxes or rocks to add: " + ", ".join(KINDS))
    d.add_argument("--cut-lands", type=int, default=0, help="lands you cut for them")
    d.add_argument("--lands", type=int, default=36, help="lands before any cuts (default 36)")
    d.add_argument("--ramp", type=int, default=8)
    d.add_argument("--draw", type=int, default=10)
    d.add_argument("--avg", type=float, help="average mana value of your nonland cards")
    d.add_argument("--commander", type=int, default=4, help="commander's mana value")
    d.add_argument("--games", type=int, default=20000)
    d.add_argument("--seed", type=int, default=1)
    d.add_argument("--json", action="store_true")
    a = ap.parse_args()
    kw = dict(lands=a.lands, ramp=a.ramp, draw=a.draw, avg=a.avg, commander=a.commander,
              games=a.games, seed=a.seed, cut_lands=a.cut_lands,
              add={k: a.add.count(k) for k in dict.fromkeys(a.add)})
    cols = [("Never cast", deck_test(never=True, **kw)),
            ("Does nothing", deck_test(removed=a.removed, **kw)),
            ("Yours", deck_test(a.makes, a.draws, a.cast_draws, removed=a.removed, **kw))]
    if a.json:
        print(json.dumps(dict(cols), indent=2))
        sys.exit()
    print(f"Deck: {a.lands - a.cut_lands} lands, {a.ramp} ramp, {a.draw} draw, {a.commander}-mana "
          f"commander: +{a.makes} mana and +{a.draws} cards a turn. {a.games:,} games.\n"
          "Mana on spells leaves out your commander's own cost.\n")
    print(f"{'':32}" + "".join(f"{h:>14}" for h, _ in cols))
    for label, key, fmt in ROWS:
        cells = ["never" if key == "cmdr_turn" and r["never"] else fmt.format(r[key]) for _, r in cols]
        print(f"{label:32}" + "".join(f"{c:>14}" for c in cells))
